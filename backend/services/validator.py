"""Data validation and non-destructive normalisation engine."""

from __future__ import annotations

import re
import time
from datetime import date, datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

from backend.config import BUSINESS_FIELDS
from backend.schemas import (
    ColumnMapping,
    DataQualityIssue,
    DataQualitySummary,
    NormalisationEntry,
    RuleConfiguration,
)

STATUS_CANONICAL_MAP: dict[str, str] = {
    "pending": "Pending",
    "open": "Open",
    "in progress": "In Progress",
    "in-progress": "In Progress",
    "in_progress": "In Progress",
    "inprogress": "In Progress",
    "wip": "In Progress",
    "completed": "Completed",
    "complete": "Completed",
    "done": "Completed",
    "closed": "Closed",
    "cancelled": "Cancelled",
    "canceled": "Cancelled",
    "on hold": "On Hold",
    "on-hold": "On Hold",
    "on_hold": "On Hold",
    "hold": "On Hold",
    "overdue": "Overdue",
}

MISSING_PLACEHOLDERS = {"", "na", "n/a", "null", "none", "nan", "-"}


def _raw_to_str(val: Any) -> str:
    if val is None:
        return ""
    try:
        if pd.isna(val):
            return ""
    except (TypeError, ValueError):
        pass
    if isinstance(val, datetime):
        if val.hour == 0 and val.minute == 0 and val.second == 0:
            return val.strftime("%Y-%m-%d")
        return val.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(val, date):
        return val.isoformat()
    return str(val)


def _is_blank(raw_str: str) -> bool:
    return raw_str.strip().lower() in MISSING_PLACEHOLDERS


def _parse_single_date(val: Any) -> tuple[date | None, str, bool]:
    """Parse a cell into (date | None, raw_str, is_invalid).

    Never invents missing dates; returns is_invalid=True only for non-blank unparseable text.
    """
    raw_str = _raw_to_str(val)
    if _is_blank(raw_str):
        return None, raw_str, False

    if isinstance(val, datetime):
        return val.date(), raw_str, False
    if isinstance(val, date):
        return val, raw_str, False
    if isinstance(val, pd.Timestamp):
        if pd.isna(val):
            return None, raw_str, False
        return val.date(), raw_str, False

    stripped = raw_str.strip()

    # Handle Excel serial dates (typical range 20000..70000 -> ~1954..2091)
    if re.fullmatch(r"\d{5}(\.\d+)?", stripped):
        serial = float(stripped)
        if 20000 <= serial <= 70000:
            parsed_dt = datetime(1899, 12, 30) + timedelta(days=serial)
            return parsed_dt.date(), raw_str, False

    # Reject pure small integers/words with no date separators
    if not any(sep in stripped for sep in ("-", "/", ".", " ")) and not re.fullmatch(
        r"\d{8}", stripped
    ):
        return None, raw_str, True

    # Try ISO format first (unambiguous)
    iso_match = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", stripped)
    if iso_match:
        try:
            y, m, d = map(int, iso_match.groups())
            return date(y, m, d), raw_str, False
        except ValueError:
            return None, raw_str, True

    # Try DD/MM/YYYY or MM/DD/YYYY safely via pandas
    parsed = pd.to_datetime(stripped, errors="coerce", format="mixed")
    if pd.isna(parsed):
        return None, raw_str, True
    return parsed.date(), raw_str, False


def _parse_single_amount(val: Any) -> tuple[float | None, str, bool, str | None]:
    """Parse a numerical/currency cell into (float | None, raw_str, is_invalid, norm_action)."""
    raw_str = _raw_to_str(val)
    if _is_blank(raw_str):
        return None, raw_str, False, None

    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if np.isnan(val) or np.isinf(val):
            return None, raw_str, True, None
        return float(val), raw_str, False, None

    stripped = raw_str.strip()
    # Handle accounting negative parentheses e.g. ($1,200.50)
    is_paren_negative = stripped.startswith("(") and stripped.endswith(")")
    work = stripped[1:-1].strip() if is_paren_negative else stripped

    # Strip currency symbols, spaces, and thousands commas
    cleaned = re.sub(r"[$€£₹,\s]", "", work)
    if is_paren_negative and not cleaned.startswith("-"):
        cleaned = "-" + cleaned

    if not cleaned or not re.fullmatch(r"[+-]?(\d+(\.\d+)?|\.\d+)", cleaned):
        return None, raw_str, True, None

    try:
        num = float(cleaned)
    except ValueError:
        return None, raw_str, True, None

    action = None
    if stripped != raw_str or cleaned != stripped:
        action = "Stripped currency/formatting symbols and converted to numeric"
    return num, raw_str, False, action


def validate_and_normalise(
    df_raw: pd.DataFrame,
    mapping: ColumnMapping,
    rules: RuleConfiguration,
) -> tuple[pd.DataFrame, DataQualitySummary, dict[int, list[str]], float]:
    """Validate spreadsheet records and build a normalised working dataframe without mutating df_raw."""
    t0 = time.perf_counter()

    n_rows = len(df_raw)
    mapping_dict = mapping.as_dict()

    clean_data: dict[str, list[Any]] = {
        "_record_index": list(range(1, n_rows + 1)),
        "_row_number": [idx + 2 for idx in range(n_rows)],
    }

    normalisation_entries: list[NormalisationEntry] = []
    normalisation_count = 0
    dq_issues: list[DataQualityIssue] = []
    row_dq_map: dict[int, list[str]] = {idx + 2: [] for idx in range(n_rows)}

    # Pre-extract reference strings for clear logging
    ref_col = mapping_dict.get("reference_id")
    raw_refs: list[str] = []
    for i in range(n_rows):
        if ref_col and ref_col in df_raw.columns:
            r_val = _raw_to_str(df_raw.iloc[i][ref_col]).strip()
            raw_refs.append(r_val if not _is_blank(r_val) else f"(Row {i + 2})")
        else:
            raw_refs.append(f"(Row {i + 2})")

    def _log_norm(
        row_num: int, ref: str, field: str, orig: str, norm: str, action: str
    ) -> None:
        nonlocal normalisation_count
        normalisation_count += 1
        if len(normalisation_entries) < 100:
            normalisation_entries.append(
                NormalisationEntry(
                    row_number=row_num,
                    reference_id=ref,
                    field=field,
                    original_value=orig,
                    normalised_value=norm,
                    action=action,
                )
            )

    def _log_dq(
        row_num: int, ref: str, field: str, issue_type: str, orig: str, detail: str
    ) -> None:
        dq_issues.append(
            DataQualityIssue(
                row_number=row_num,
                reference_id=ref,
                field=field,
                issue_type=issue_type,
                original_value=orig,
                detail=detail,
            )
        )
        row_dq_map[row_num].append(f"{issue_type}: {detail}")

    # 1. Text fields (reference_id, description, owner)
    for text_field in ("reference_id", "description", "owner"):
        col = mapping_dict.get(text_field)
        vals: list[str] = []
        raw_vals: list[str] = []
        missing_flags: list[bool] = []
        for i in range(n_rows):
            row_num = i + 2
            if not col or col not in df_raw.columns:
                raw_vals.append("")
                vals.append("")
                missing_flags.append(True)
                continue
            raw_s = _raw_to_str(df_raw.iloc[i][col])
            raw_vals.append(raw_s)
            if _is_blank(raw_s):
                vals.append("")
                missing_flags.append(True)
            else:
                trimmed = re.sub(r"\s+", " ", raw_s.strip())
                vals.append(trimmed)
                missing_flags.append(False)
                if trimmed != raw_s:
                    _log_norm(
                        row_num,
                        raw_refs[i],
                        BUSINESS_FIELDS[text_field]["label"],
                        raw_s,
                        trimmed,
                        "Trimmed/collapsed extra whitespace",
                    )
        clean_data[f"_{text_field}"] = vals
        clean_data[f"_{text_field}_raw"] = raw_vals
        clean_data[f"_{text_field}_missing"] = missing_flags

    # 2. Status field
    status_col = mapping_dict.get("status")
    accepted_lookup = {s.strip().lower(): s.strip() for s in rules.invalid_status.accepted_statuses}
    status_vals: list[str] = []
    status_raw_vals: list[str] = []
    status_missing: list[bool] = []

    for i in range(n_rows):
        row_num = i + 2
        if not status_col or status_col not in df_raw.columns:
            status_raw_vals.append("")
            status_vals.append("")
            status_missing.append(True)
            continue
        raw_s = _raw_to_str(df_raw.iloc[i][status_col])
        status_raw_vals.append(raw_s)
        if _is_blank(raw_s):
            status_vals.append("")
            status_missing.append(True)
            continue

        status_missing.append(False)
        trimmed = re.sub(r"\s+", " ", raw_s.strip())
        key = trimmed.lower()
        # First check user-configured accepted statuses (case-insensitive), then canonical map
        if key in accepted_lookup:
            norm_status = accepted_lookup[key]
        elif key in STATUS_CANONICAL_MAP:
            norm_status = STATUS_CANONICAL_MAP[key]
        else:
            norm_status = trimmed

        status_vals.append(norm_status)
        if norm_status != raw_s:
            _log_norm(
                row_num,
                raw_refs[i],
                BUSINESS_FIELDS["status"]["label"],
                raw_s,
                norm_status,
                "Standardised status casing/label",
            )

    clean_data["_status"] = status_vals
    clean_data["_status_raw"] = status_raw_vals
    clean_data["_status_missing"] = status_missing

    # 3. Date fields (due_date, completion_date)
    for date_field in ("due_date", "completion_date"):
        col = mapping_dict.get(date_field)
        parsed_dates: list[date | None] = []
        raw_dates: list[str] = []
        invalid_dates: list[bool] = []
        missing_dates: list[bool] = []

        for i in range(n_rows):
            row_num = i + 2
            if not col or col not in df_raw.columns:
                parsed_dates.append(None)
                raw_dates.append("")
                invalid_dates.append(False)
                missing_dates.append(True)
                continue
            raw_cell = df_raw.iloc[i][col]
            d_val, raw_s, is_inv = _parse_single_date(raw_cell)
            parsed_dates.append(d_val)
            raw_dates.append(raw_s)
            invalid_dates.append(is_inv)
            missing_dates.append(d_val is None and not is_inv)

            if is_inv:
                _log_dq(
                    row_num,
                    raw_refs[i],
                    BUSINESS_FIELDS[date_field]["label"],
                    "Invalid Date Format",
                    raw_s,
                    f"Value '{raw_s}' could not be parsed as a valid calendar date.",
                )
            elif d_val is not None:
                iso_str = d_val.isoformat()
                if raw_s.strip() != iso_str:
                    _log_norm(
                        row_num,
                        raw_refs[i],
                        BUSINESS_FIELDS[date_field]["label"],
                        raw_s,
                        iso_str,
                        "Standardised date to ISO YYYY-MM-DD",
                    )

        clean_data[f"_{date_field}"] = parsed_dates
        clean_data[f"_{date_field}_raw"] = raw_dates
        clean_data[f"_{date_field}_invalid"] = invalid_dates
        clean_data[f"_{date_field}_missing"] = missing_dates

    # 4. Numerical field (amount)
    amount_col = mapping_dict.get("amount")
    amount_vals: list[float | None] = []
    amount_raw_vals: list[str] = []
    amount_invalid: list[bool] = []
    amount_missing: list[bool] = []

    for i in range(n_rows):
        row_num = i + 2
        if not amount_col or amount_col not in df_raw.columns:
            amount_vals.append(None)
            amount_raw_vals.append("")
            amount_invalid.append(False)
            amount_missing.append(True)
            continue

        raw_cell = df_raw.iloc[i][amount_col]
        num_val, raw_s, is_inv, norm_action = _parse_single_amount(raw_cell)
        amount_vals.append(num_val)
        amount_raw_vals.append(raw_s)
        amount_invalid.append(is_inv)
        amount_missing.append(num_val is None and not is_inv)

        if is_inv:
            _log_dq(
                row_num,
                raw_refs[i],
                BUSINESS_FIELDS["amount"]["label"],
                "Invalid Numerical Value",
                raw_s,
                f"Value '{raw_s}' is not a valid number.",
            )
        elif num_val is not None:
            if norm_action:
                _log_norm(
                    row_num,
                    raw_refs[i],
                    BUSINESS_FIELDS["amount"]["label"],
                    raw_s,
                    f"{num_val:.2f}",
                    norm_action,
                )
            if num_val < 0:
                _log_dq(
                    row_num,
                    raw_refs[i],
                    BUSINESS_FIELDS["amount"]["label"],
                    "Potentially Inconsistent Record",
                    raw_s,
                    f"Negative amount ({num_val:.2f}) detected; verify whether credit/adjustment.",
                )

    clean_data["_amount"] = amount_vals
    clean_data["_amount_raw"] = amount_raw_vals
    clean_data["_amount_invalid"] = amount_invalid
    clean_data["_amount_missing"] = amount_missing

    df_clean = pd.DataFrame(clean_data)

    # 5. Missing mandatory field checks (data-quality perspective)
    for field in rules.incomplete.mandatory_fields:
        col = mapping_dict.get(field)
        if not col or col not in df_raw.columns:
            continue
        missing_col = f"_{field}_missing"
        if missing_col not in df_clean.columns:
            continue
        for i in df_clean.index[df_clean[missing_col]].tolist():
            row_num = int(df_clean.at[i, "_row_number"])
            _log_dq(
                row_num,
                raw_refs[i],
                BUSINESS_FIELDS[field]["label"],
                "Missing Mandatory Value",
                "",
                f"Mandatory field '{BUSINESS_FIELDS[field]['label']}' is blank.",
            )

    # 6. Duplicate reference numbers (data-quality check, never deletes rows)
    duplicate_ref_count = 0
    if ref_col and ref_col in df_raw.columns:
        non_blank_refs = df_clean.loc[~df_clean["_reference_id_missing"], "_reference_id"]
        dup_mask = non_blank_refs.duplicated(keep=False)
        dup_indices = non_blank_refs.index[dup_mask].tolist()
        duplicate_ref_count = len(dup_indices)
        for i in dup_indices:
            row_num = int(df_clean.at[i, "_row_number"])
            ref_val = str(df_clean.at[i, "_reference_id"])
            _log_dq(
                row_num,
                ref_val,
                BUSINESS_FIELDS["reference_id"]["label"],
                "Duplicate Reference Number",
                ref_val,
                f"Reference '{ref_val}' appears multiple times in the spreadsheet.",
            )

    # 7. Logical status / completion date inconsistencies
    if status_col and mapping_dict.get("completion_date"):
        completed_labels = {"completed", "closed"}
        pending_labels = {"pending", "open", "in progress", "on hold", "overdue"}
        for i in range(n_rows):
            row_num = i + 2
            st = str(df_clean.at[i, "_status"]).strip().lower()
            comp_date = df_clean.at[i, "_completion_date"]
            if st in completed_labels and comp_date is None and not df_clean.at[i, "_completion_date_invalid"]:
                _log_dq(
                    row_num,
                    raw_refs[i],
                    "Status / Completion Date",
                    "Potentially Inconsistent Record",
                    str(df_clean.at[i, "_status_raw"]),
                    f"Status is '{df_clean.at[i, '_status']}' but Completion Date is blank.",
                )
            elif st in pending_labels and comp_date is not None:
                _log_dq(
                    row_num,
                    raw_refs[i],
                    "Status / Completion Date",
                    "Potentially Inconsistent Record",
                    f"{df_clean.at[i, '_status_raw']} / {comp_date.isoformat()}",
                    f"Status is '{df_clean.at[i, '_status']}' yet Completion Date ({comp_date.isoformat()}) is populated.",
                )

    # Aggregate DQ counts
    issues_by_type: dict[str, int] = {}
    for issue in dq_issues:
        issues_by_type[issue.issue_type] = issues_by_type.get(issue.issue_type, 0) + 1

    dq_summary = DataQualitySummary(
        total_issues=len(dq_issues),
        missing_mandatory_count=issues_by_type.get("Missing Mandatory Value", 0),
        invalid_date_count=issues_by_type.get("Invalid Date Format", 0),
        invalid_numeric_count=issues_by_type.get("Invalid Numerical Value", 0),
        duplicate_reference_count=duplicate_ref_count,
        inconsistent_record_count=issues_by_type.get("Potentially Inconsistent Record", 0),
        normalisation_count=normalisation_count,
        issues_by_type=issues_by_type,
        normalisation_sample=normalisation_entries,
        issues=dq_issues,
    )

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    return df_clean, dq_summary, row_dq_map, elapsed_ms
