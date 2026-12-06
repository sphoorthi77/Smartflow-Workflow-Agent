"""Deterministic rule-based exception detection engine."""

from __future__ import annotations

import time
from datetime import timedelta
from typing import Any

import pandas as pd

from backend.config import BUSINESS_FIELDS
from backend.schemas import (
    ColumnMapping,
    ExceptionInstance,
    FlaggedRecordView,
    RuleApplicability,
    RuleConfiguration,
)
from backend.services.validator import _raw_to_str

SEVERITY_RANK: dict[str, int] = {
    "Critical": 4,
    "High": 3,
    "Medium": 2,
    "Low": 1,
}


def evaluate_rule_applicability(
    mapping: ColumnMapping, rules: RuleConfiguration
) -> list[RuleApplicability]:
    """Determine which rules can run given the user's column mapping, with clear explanations."""
    m = mapping.as_dict()
    applicability: list[RuleApplicability] = []

    # 1. Overdue
    missing_overdue = [f for f in ("due_date", "status") if not m.get(f)]
    applicability.append(
        RuleApplicability(
            rule_id="RULE_OVERDUE",
            rule_name="Overdue Records",
            enabled=rules.overdue.enabled,
            applicable=len(missing_overdue) == 0,
            reason=(
                f"Cannot apply Overdue rule: missing mapping for {', '.join(BUSINESS_FIELDS[f]['label'] for f in missing_overdue)}."
                if missing_overdue
                else None
            ),
            required_fields=["due_date", "status"],
        )
    )

    # 2. Due Shortly
    missing_due_soon = [f for f in ("due_date", "status") if not m.get(f)]
    applicability.append(
        RuleApplicability(
            rule_id="RULE_DUE_SHORTLY",
            rule_name="Records Due Shortly",
            enabled=rules.due_shortly.enabled,
            applicable=len(missing_due_soon) == 0,
            reason=(
                f"Cannot apply Due Shortly rule: missing mapping for {', '.join(BUSINESS_FIELDS[f]['label'] for f in missing_due_soon)}."
                if missing_due_soon
                else None
            ),
            required_fields=["due_date", "status"],
        )
    )

    # 3. Incomplete
    selected_mandatory = rules.incomplete.mandatory_fields
    mapped_mandatory = [f for f in selected_mandatory if m.get(f)]
    unmapped_mandatory = [f for f in selected_mandatory if not m.get(f)]
    if not selected_mandatory:
        inc_app = False
        inc_reason = "No mandatory fields selected."
    elif not mapped_mandatory:
        inc_app = False
        inc_reason = (
            "Cannot apply Incomplete rule: none of the selected mandatory fields ("
            + ", ".join(BUSINESS_FIELDS[f]["label"] for f in selected_mandatory if f in BUSINESS_FIELDS)
            + ") are mapped."
        )
    elif unmapped_mandatory:
        inc_app = True
        inc_reason = (
            "Partial check: evaluating mapped mandatory fields ("
            + ", ".join(BUSINESS_FIELDS[f]["label"] for f in mapped_mandatory)
            + "); skipped unmapped ("
            + ", ".join(BUSINESS_FIELDS[f]["label"] for f in unmapped_mandatory if f in BUSINESS_FIELDS)
            + ")."
        )
    else:
        inc_app = True
        inc_reason = None

    applicability.append(
        RuleApplicability(
            rule_id="RULE_INCOMPLETE",
            rule_name="Incomplete Records",
            enabled=rules.incomplete.enabled,
            applicable=inc_app,
            reason=inc_reason,
            required_fields=selected_mandatory,
        )
    )

    # 4. Duplicate
    key_fields = rules.duplicate.key_fields
    unmapped_keys = [f for f in key_fields if not m.get(f)]
    if not key_fields:
        dup_app = False
        dup_reason = "No duplicate-identification fields selected."
    elif unmapped_keys:
        dup_app = False
        dup_reason = (
            "Cannot apply Duplicate rule: missing mapping for "
            + ", ".join(BUSINESS_FIELDS[f]["label"] for f in unmapped_keys if f in BUSINESS_FIELDS)
            + "."
        )
    else:
        dup_app = True
        dup_reason = None

    applicability.append(
        RuleApplicability(
            rule_id="RULE_DUPLICATE",
            rule_name="Duplicate Records",
            enabled=rules.duplicate.enabled,
            applicable=dup_app,
            reason=dup_reason,
            required_fields=key_fields,
        )
    )

    # 5. High Value
    has_amount = bool(m.get("amount"))
    applicability.append(
        RuleApplicability(
            rule_id="RULE_HIGH_VALUE",
            rule_name="High-Value Records",
            enabled=rules.high_value.enabled,
            applicable=has_amount,
            reason=(
                None
                if has_amount
                else "Cannot apply High-Value rule: 'Amount / Value' field is not mapped."
            ),
            required_fields=["amount"],
        )
    )

    # 6. Invalid Status
    has_status = bool(m.get("status"))
    applicability.append(
        RuleApplicability(
            rule_id="RULE_INVALID_STATUS",
            rule_name="Invalid Status",
            enabled=rules.invalid_status.enabled,
            applicable=has_status,
            reason=(
                None
                if has_status
                else "Cannot apply Invalid Status rule: 'Status' field is not mapped."
            ),
            required_fields=["status"],
        )
    )

    return applicability


def detect_exceptions(
    df_raw: pd.DataFrame,
    df_clean: pd.DataFrame,
    mapping: ColumnMapping,
    rules: RuleConfiguration,
    row_dq_map: dict[int, list[str]],
) -> tuple[
    list[RuleApplicability],
    list[ExceptionInstance],
    list[FlaggedRecordView],
    dict[int, list[dict[str, Any]]],
    float,
]:
    """Run all enabled & applicable business rules deterministically across every record.

    A single record is evaluated against every applicable rule and retains all exceptions found.
    """
    t0 = time.perf_counter()

    applicability = evaluate_rule_applicability(mapping, rules)
    app_map = {item.rule_id: item for item in applicability}

    n_rows = len(df_clean)
    proc_date = rules.processing_date
    proc_date_str = proc_date.isoformat()
    mapping_dict = mapping.as_dict()

    row_exceptions: dict[int, list[ExceptionInstance]] = {
        int(df_clean.at[i, "_row_number"]): [] for i in range(n_rows)
    }

    def _ref_label(i: int) -> str:
        val = str(df_clean.at[i, "_reference_id"])
        return val if val else f"(Missing Ref #Row {df_clean.at[i, '_row_number']})"

    # Vectorized masks for fast deterministic evaluation
    # Rule 1: Overdue
    if app_map["RULE_OVERDUE"].enabled and app_map["RULE_OVERDUE"].applicable:
        pending_set = {s.strip().lower() for s in rules.overdue.pending_statuses}
        status_is_pending = df_clean["_status"].str.strip().str.lower().isin(pending_set)
        valid_due = df_clean["_due_date"].notna()
        overdue_mask = status_is_pending & valid_due & (df_clean["_due_date"] < proc_date)

        for i in df_clean.index[overdue_mask].tolist():
            row_num = int(df_clean.at[i, "_row_number"])
            due_d = df_clean.at[i, "_due_date"]
            days_late = (proc_date - due_d).days
            severity = "Critical" if days_late > 30 else "High"
            row_exceptions[row_num].append(
                ExceptionInstance(
                    row_number=row_num,
                    record_index=int(df_clean.at[i, "_record_index"]),
                    reference_id=_ref_label(i),
                    category="Overdue",
                    rule_id="RULE_OVERDUE",
                    reason=(
                        f"Status is '{df_clean.at[i, '_status']}' and due date {due_d.isoformat()} "
                        f"is {days_late} day(s) past processing date {proc_date_str}."
                    ),
                    severity=severity,
                    relevant_fields={
                        "due_date": due_d.isoformat(),
                        "status": df_clean.at[i, "_status"],
                        "days_overdue": days_late,
                    },
                    processing_date=proc_date_str,
                )
            )

    # Rule 2: Due Shortly
    if app_map["RULE_DUE_SHORTLY"].enabled and app_map["RULE_DUE_SHORTLY"].applicable:
        pending_set = {s.strip().lower() for s in rules.due_shortly.pending_statuses}
        status_is_pending = df_clean["_status"].str.strip().str.lower().isin(pending_set)
        valid_due = df_clean["_due_date"].notna()
        window_end = proc_date + timedelta(days=rules.due_shortly.window_days)
        due_soon_mask = (
            status_is_pending
            & valid_due
            & (df_clean["_due_date"] >= proc_date)
            & (df_clean["_due_date"] <= window_end)
        )

        for i in df_clean.index[due_soon_mask].tolist():
            row_num = int(df_clean.at[i, "_row_number"])
            due_d = df_clean.at[i, "_due_date"]
            days_left = (due_d - proc_date).days
            row_exceptions[row_num].append(
                ExceptionInstance(
                    row_number=row_num,
                    record_index=int(df_clean.at[i, "_record_index"]),
                    reference_id=_ref_label(i),
                    category="Due Shortly",
                    rule_id="RULE_DUE_SHORTLY",
                    reason=(
                        f"Status is '{df_clean.at[i, '_status']}' and due date {due_d.isoformat()} "
                        f"falls within {rules.due_shortly.window_days} day(s) ({days_left} day(s) remaining)."
                    ),
                    severity="Medium",
                    relevant_fields={
                        "due_date": due_d.isoformat(),
                        "status": df_clean.at[i, "_status"],
                        "days_remaining": days_left,
                    },
                    processing_date=proc_date_str,
                )
            )

    # Rule 3: Incomplete Records
    if app_map["RULE_INCOMPLETE"].enabled and app_map["RULE_INCOMPLETE"].applicable:
        mapped_mandatory = [
            f for f in rules.incomplete.mandatory_fields if mapping_dict.get(f)
        ]
        # Track missing mapped fields per row (note: invalid date/number is not counted as blank if raw text exists;
        # we specifically check _<field>_missing which is True only when blank/placeholder)
        for i in range(n_rows):
            missing_labels: list[str] = []
            for f in mapped_mandatory:
                col_flag = f"_{f}_missing"
                if col_flag in df_clean.columns and bool(df_clean.at[i, col_flag]):
                    missing_labels.append(BUSINESS_FIELDS[f]["label"])
            if missing_labels:
                row_num = int(df_clean.at[i, "_row_number"])
                severity = (
                    "High"
                    if BUSINESS_FIELDS["reference_id"]["label"] in missing_labels
                    or len(missing_labels) >= 2
                    else "Medium"
                )
                row_exceptions[row_num].append(
                    ExceptionInstance(
                        row_number=row_num,
                        record_index=int(df_clean.at[i, "_record_index"]),
                        reference_id=_ref_label(i),
                        category="Incomplete",
                        rule_id="RULE_INCOMPLETE",
                        reason=(
                            f"Missing mandatory field(s): {', '.join(missing_labels)}."
                        ),
                        severity=severity,
                        relevant_fields={"missing_fields": missing_labels},
                        processing_date=proc_date_str,
                    )
                )

    # Rule 4: Duplicate Records
    if app_map["RULE_DUPLICATE"].enabled and app_map["RULE_DUPLICATE"].applicable:
        key_cols = [f"_{f}" for f in rules.duplicate.key_fields]
        # Build normalized composite key; skip rows where ALL key fields are blank
        key_df = df_clean[key_cols].astype(str).apply(lambda col: col.str.strip().str.lower())
        non_empty_key_mask = key_df.apply(lambda r: any(val != "" for val in r), axis=1)
        valid_keys = key_df.loc[non_empty_key_mask]
        dup_mask = valid_keys.duplicated(keep=False)
        dup_indices = valid_keys.index[dup_mask].tolist()

        # Count occurrences for informative reason message
        composite_series = valid_keys.apply(lambda r: " | ".join(r.values), axis=1)
        counts = composite_series.value_counts().to_dict()
        key_labels = [BUSINESS_FIELDS[f]["label"] for f in rules.duplicate.key_fields]

        for i in dup_indices:
            row_num = int(df_clean.at[i, "_row_number"])
            comp_key = composite_series.loc[i]
            occ_count = int(counts.get(comp_key, 2))
            display_vals = {
                BUSINESS_FIELDS[f]["label"]: str(df_clean.at[i, f"_{f}"])
                for f in rules.duplicate.key_fields
            }
            row_exceptions[row_num].append(
                ExceptionInstance(
                    row_number=row_num,
                    record_index=int(df_clean.at[i, "_record_index"]),
                    reference_id=_ref_label(i),
                    category="Duplicate",
                    rule_id="RULE_DUPLICATE",
                    reason=(
                        f"Duplicate match on {', '.join(key_labels)} ({comp_key}): "
                        f"appears {occ_count} times in the spreadsheet."
                    ),
                    severity="High",
                    relevant_fields=display_vals,
                    processing_date=proc_date_str,
                )
            )

    # Rule 5: High-Value Records
    if app_map["RULE_HIGH_VALUE"].enabled and app_map["RULE_HIGH_VALUE"].applicable:
        threshold = float(rules.high_value.threshold)
        valid_amt = df_clean["_amount"].notna()
        high_val_mask = valid_amt & (df_clean["_amount"] > threshold)

        for i in df_clean.index[high_val_mask].tolist():
            row_num = int(df_clean.at[i, "_row_number"])
            amt = float(df_clean.at[i, "_amount"])
            severity = "Critical" if amt >= threshold * 5 and threshold > 0 else "High"
            row_exceptions[row_num].append(
                ExceptionInstance(
                    row_number=row_num,
                    record_index=int(df_clean.at[i, "_record_index"]),
                    reference_id=_ref_label(i),
                    category="High Value",
                    rule_id="RULE_HIGH_VALUE",
                    reason=(
                        f"Amount {amt:,.2f} exceeds configured threshold of {threshold:,.2f}."
                    ),
                    severity=severity,
                    relevant_fields={
                        "amount": amt,
                        "threshold": threshold,
                    },
                    processing_date=proc_date_str,
                )
            )

    # Rule 6: Invalid Status
    if app_map["RULE_INVALID_STATUS"].enabled and app_map["RULE_INVALID_STATUS"].applicable:
        accepted_set = {s.strip().lower() for s in rules.invalid_status.accepted_statuses}
        non_missing_status = ~df_clean["_status_missing"]
        invalid_status_mask = non_missing_status & (
            ~df_clean["_status"].str.strip().str.lower().isin(accepted_set)
        )

        for i in df_clean.index[invalid_status_mask].tolist():
            row_num = int(df_clean.at[i, "_row_number"])
            bad_status = str(df_clean.at[i, "_status"])
            row_exceptions[row_num].append(
                ExceptionInstance(
                    row_number=row_num,
                    record_index=int(df_clean.at[i, "_record_index"]),
                    reference_id=_ref_label(i),
                    category="Invalid Status",
                    rule_id="RULE_INVALID_STATUS",
                    reason=(
                        f"Status '{bad_status}' is not in the accepted status list "
                        f"({', '.join(rules.invalid_status.accepted_statuses)})."
                    ),
                    severity="Medium",
                    relevant_fields={
                        "status": bad_status,
                        "accepted_statuses": rules.invalid_status.accepted_statuses,
                    },
                    processing_date=proc_date_str,
                )
            )

    # Build FlaggedRecordView list and flat ExceptionInstance list deterministically
    all_instances: list[ExceptionInstance] = []
    flagged_records: list[FlaggedRecordView] = []
    row_exceptions_serializable: dict[int, list[dict[str, Any]]] = {}

    for i in range(n_rows):
        row_num = int(df_clean.at[i, "_row_number"])
        excs = row_exceptions[row_num]
        row_exceptions_serializable[row_num] = [e.model_dump() for e in excs]
        if not excs:
            continue

        all_instances.extend(excs)
        categories: list[str] = []
        for e in excs:
            if e.category not in categories:
                categories.append(e.category)

        max_sev = max(excs, key=lambda e: SEVERITY_RANK.get(e.severity, 0)).severity
        raw_rec = {
            col: _raw_to_str(df_raw.iloc[i][col]) for col in df_raw.columns
        }

        due_d_val = df_clean.at[i, "_due_date"]
        due_display = (
            due_d_val.isoformat()
            if due_d_val is not None
            else str(df_clean.at[i, "_due_date_raw"])
        )
        amt_val = df_clean.at[i, "_amount"]
        amt_display = (
            f"{amt_val:,.2f}"
            if amt_val is not None and not pd.isna(amt_val)
            else str(df_clean.at[i, "_amount_raw"])
        )

        flagged_records.append(
            FlaggedRecordView(
                row_number=row_num,
                record_index=int(df_clean.at[i, "_record_index"]),
                reference_id=_ref_label(i),
                status=str(df_clean.at[i, "_status"]) or None,
                owner=str(df_clean.at[i, "_owner"]) or None,
                due_date=due_display or None,
                amount=amt_display or None,
                exception_count=len(excs),
                categories=categories,
                max_severity=max_sev,
                reasons=[e.reason for e in excs],
                exceptions=excs,
                data_quality_issues=row_dq_map.get(row_num, []),
                review_status="Pending Review",
                reviewer_comment="",
                raw_record=raw_rec,
            )
        )

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    return (
        applicability,
        all_instances,
        flagged_records,
        row_exceptions_serializable,
        elapsed_ms,
    )
