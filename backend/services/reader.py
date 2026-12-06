"""Spreadsheet ingestion, reading, and structural inspection."""

from __future__ import annotations

import csv
import io
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd

from backend.config import Settings
from backend.schemas import ColumnProfile, SpreadsheetInspection
from backend.services.mapper import suggest_column_mappings


class SpreadsheetReadError(Exception):
    """User-facing error raised when an uploaded file cannot be read."""


def _is_missing_cell(val: Any) -> bool:
    if val is None:
        return True
    try:
        if pd.isna(val):
            return True
    except (TypeError, ValueError):
        pass
    if isinstance(val, str) and val.strip() == "":
        return True
    return False


def _cell_to_display(val: Any) -> str:
    if _is_missing_cell(val):
        return ""
    if isinstance(val, datetime):
        if val.hour == 0 and val.minute == 0 and val.second == 0:
            return val.strftime("%Y-%m-%d")
        return val.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(val, date):
        return val.isoformat()
    return str(val)


def _infer_column_dtype(series: pd.Series) -> str:
    """Infer a clear, human-readable data type for a spreadsheet column."""
    non_missing = [v for v in series.tolist() if not _is_missing_cell(v)]
    if not non_missing:
        return "empty"

    sample = non_missing[:200]
    date_hits = 0
    num_hits = 0

    for val in sample:
        if isinstance(val, (datetime, date, pd.Timestamp)):
            date_hits += 1
            continue
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            num_hits += 1
            continue
        text = str(val).strip()
        # Check numeric after stripping common currency/thousands symbols
        cleaned_num = (
            text.replace(",", "")
            .replace("$", "")
            .replace("€", "")
            .replace("£", "")
            .replace("₹", "")
            .strip()
        )
        try:
            float(cleaned_num)
            num_hits += 1
            continue
        except ValueError:
            pass

        # Check date pattern (require at least one separator to avoid treating random words as dates)
        if any(sep in text for sep in ("-", "/", ".")) and len(text) >= 6:
            parsed = pd.to_datetime(text, errors="coerce", format="mixed")
            if not pd.isna(parsed):
                date_hits += 1
                continue

    total = len(sample)
    if date_hits / total >= 0.7:
        return "date"
    if num_hits / total >= 0.7:
        return "numeric"
    if date_hits > 0 and num_hits > 0:
        return "mixed"
    return "text"


def _clean_dataframe_columns(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Ensure unique string column names and drop completely unnamed empty columns."""
    raw_cols = [str(c).strip() if c is not None else "" for c in df.columns]
    # Drop trailing completely empty unnamed columns
    keep_indices = []
    for idx, col_name in enumerate(raw_cols):
        series = df.iloc[:, idx]
        all_empty = all(_is_missing_cell(v) for v in series.tolist())
        if (col_name == "" or col_name.startswith("Unnamed:")) and all_empty:
            continue
        keep_indices.append(idx)

    if not keep_indices:
        raise SpreadsheetReadError(
            "The uploaded spreadsheet does not contain any populated columns."
        )

    df = df.iloc[:, keep_indices].copy()
    cleaned_names: list[str] = []
    seen: dict[str, int] = {}
    duplicate_cols: list[str] = []

    for idx, col in enumerate(df.columns):
        name = str(col).strip() if col is not None else ""
        if not name or name.startswith("Unnamed:"):
            name = f"Column_{idx + 1}"
        base = name
        if base in seen:
            seen[base] += 1
            duplicate_cols.append(base)
            name = f"{base} ({seen[base]})"
        else:
            seen[base] = 1
        cleaned_names.append(name)

    df.columns = cleaned_names
    # Drop rows where every cell is missing
    non_empty_mask = df.apply(
        lambda row: any(not _is_missing_cell(v) for v in row), axis=1
    )
    df = df.loc[non_empty_mask].reset_index(drop=True)
    return df, sorted(set(duplicate_cols))


def _read_csv_bytes(file_bytes: bytes) -> pd.DataFrame:
    if not file_bytes.strip():
        raise SpreadsheetReadError("The uploaded CSV file is empty.")

    last_error: Exception | None = None
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = file_bytes.decode(encoding)
        except UnicodeDecodeError as exc:
            last_error = exc
            continue

        # Detect delimiter cleanly
        sample = text[:4096]
        delimiter = ","
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            delimiter = dialect.delimiter
        except csv.Error:
            delimiter = ","

        try:
            df = pd.read_csv(
                io.StringIO(text),
                sep=delimiter,
                dtype=str,
                keep_default_na=False,
            )
            if len(df.columns) == 0:
                raise SpreadsheetReadError("The CSV file has no header columns.")
            return df
        except pd.errors.EmptyDataError as exc:
            raise SpreadsheetReadError("The uploaded CSV file contains no data.") from exc
        except Exception as exc:  # noqa: BLE001
            last_error = exc

    raise SpreadsheetReadError(
        "Unable to parse the CSV file. Please verify it is a valid text-delimited CSV."
    ) from last_error


def _read_excel_bytes(
    file_bytes: bytes, ext: str, sheet_name: str | None = None
) -> tuple[pd.DataFrame, list[str], str]:
    if ext == ".xlsx":
        try:
            wb = openpyxl.load_workbook(
                io.BytesIO(file_bytes), read_only=True, data_only=True
            )
            sheet_names = list(wb.sheetnames)
            if not sheet_names:
                wb.close()
                raise SpreadsheetReadError("The Excel workbook contains no worksheets.")
            target_sheet = sheet_name if sheet_name in sheet_names else sheet_names[0]
            ws = wb[target_sheet]
            rows = list(ws.iter_rows(values_only=True))
            wb.close()
        except SpreadsheetReadError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise SpreadsheetReadError(
                "Unable to read the .xlsx file. It may be corrupted, password-protected, or not a valid Excel workbook."
            ) from exc

        # Find first non-empty header row
        header_idx = None
        for i, r in enumerate(rows):
            if r and any(not _is_missing_cell(c) for c in r):
                header_idx = i
                break
        if header_idx is None:
            raise SpreadsheetReadError(
                f"Worksheet '{target_sheet}' is empty and contains no records."
            )

        headers = list(rows[header_idx])
        data_rows = rows[header_idx + 1 :]
        # Pad or trim rows to match header length
        width = len(headers)
        normalized_rows = []
        for r in data_rows:
            r_list = list(r) if r is not None else []
            if len(r_list) < width:
                r_list.extend([None] * (width - len(r_list)))
            elif len(r_list) > width:
                r_list = r_list[:width]
            normalized_rows.append(r_list)

        df = pd.DataFrame(normalized_rows, columns=headers)
        return df, sheet_names, target_sheet

    # Legacy .xls support via xlrd
    try:
        excel_file = pd.ExcelFile(io.BytesIO(file_bytes), engine="xlrd")
        sheet_names = list(excel_file.sheet_names)
        if not sheet_names:
            raise SpreadsheetReadError("The .xls workbook contains no worksheets.")
        target_sheet = sheet_name if sheet_name in sheet_names else sheet_names[0]
        df = pd.read_excel(
            excel_file,
            sheet_name=target_sheet,
            dtype=object,
        )
        return df, sheet_names, target_sheet
    except SpreadsheetReadError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise SpreadsheetReadError(
            "Unable to read the .xls file. Please ensure it is a valid, unencrypted Excel file or convert it to .xlsx."
        ) from exc


def read_and_inspect_spreadsheet(
    session_id: str,
    filename: str,
    file_bytes: bytes,
    sheet_name: str | None = None,
) -> tuple[pd.DataFrame, SpreadsheetInspection, list[str], str | None, str, float]:
    """Read an uploaded .xlsx, .xls, or .csv file and build its inspection report."""
    t0 = time.perf_counter()

    if not filename:
        raise SpreadsheetReadError("No filename was provided.")

    ext = Path(filename).suffix.lower()
    if ext not in Settings.ALLOWED_EXTENSIONS:
        raise SpreadsheetReadError(
            f"Unsupported file format '{ext or 'unknown'}'. Please upload a .xlsx, .xls, or .csv file."
        )

    if len(file_bytes) == 0:
        raise SpreadsheetReadError("The uploaded file is empty (0 bytes).")

    if len(file_bytes) > Settings.MAX_UPLOAD_BYTES:
        raise SpreadsheetReadError(
            f"File exceeds the maximum allowed size of {Settings.MAX_UPLOAD_SIZE_MB} MB."
        )

    sheet_names: list[str] = []
    selected_sheet: str | None = None
    if ext == ".csv":
        df_raw = _read_csv_bytes(file_bytes)
        file_format = "CSV"
    else:
        df_raw, sheet_names, selected_sheet = _read_excel_bytes(
            file_bytes, ext, sheet_name=sheet_name
        )
        file_format = f"Excel ({ext})"

    df_raw, duplicate_cols = _clean_dataframe_columns(df_raw)

    if len(df_raw) == 0:
        raise SpreadsheetReadError(
            "The spreadsheet contains column headers but zero data records."
        )

    row_count, col_count = df_raw.shape
    columns = list(df_raw.columns)

    # Profile each column
    column_profiles: list[ColumnProfile] = []
    for col in columns:
        series = df_raw[col]
        missing_mask = series.apply(_is_missing_cell)
        missing_count = int(missing_mask.sum())
        non_null_count = int(row_count - missing_count)
        missing_pct = round((missing_count / row_count) * 100, 2) if row_count else 0.0

        non_null_vals = [
            _cell_to_display(v) for v, m in zip(series.tolist(), missing_mask) if not m
        ]
        unique_count = len(set(non_null_vals))
        sample_values = []
        for v in non_null_vals:
            if v not in sample_values:
                sample_values.append(v)
            if len(sample_values) >= 4:
                break

        column_profiles.append(
            ColumnProfile(
                name=col,
                dtype=_infer_column_dtype(series),
                missing_count=missing_count,
                missing_pct=missing_pct,
                non_null_count=non_null_count,
                unique_count=unique_count,
                sample_values=sample_values,
            )
        )

    # Exact duplicate rows preview (without modifying or dropping rows)
    normalized_for_dup = df_raw.apply(
        lambda col: col.map(lambda v: _cell_to_display(v).strip())
    )
    exact_dup_count = int(normalized_for_dup.duplicated(keep=False).sum())

    # Sample records (first 10 rows, JSON-safe string display)
    sample_records: list[dict[str, Any]] = []
    for idx, row in df_raw.head(10).iterrows():
        rec: dict[str, Any] = {"_row": int(idx) + 2}
        for col in columns:
            rec[col] = _cell_to_display(row[col])
        sample_records.append(rec)

    mapping_suggestions = suggest_column_mappings(columns)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

    inspection = SpreadsheetInspection(
        session_id=session_id,
        filename=filename,
        file_format=file_format,
        file_size_bytes=len(file_bytes),
        sheet_names=sheet_names,
        selected_sheet=selected_sheet,
        row_count=row_count,
        column_count=col_count,
        columns=columns,
        column_profiles=column_profiles,
        sample_records=sample_records,
        exact_duplicate_row_count=exact_dup_count,
        potential_duplicate_columns=duplicate_cols,
        mapping_suggestions=mapping_suggestions,
        file_reading_ms=elapsed_ms,
    )

    return df_raw, inspection, sheet_names, selected_sheet, file_format, elapsed_ms
