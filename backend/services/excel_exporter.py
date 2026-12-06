"""Formatted OpenPyXL Excel workbook exporter."""

from __future__ import annotations

import io
from datetime import date, datetime
from typing import Any

import openpyxl
import pandas as pd
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from backend.storage import SessionData

NAVY_FILL = PatternFill(start_color="0F294A", end_color="0F294A", fill_type="solid")
SUBHEADER_FILL = PatternFill(start_color="E8EEF5", end_color="E8EEF5", fill_type="solid")
ALT_ROW_FILL = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")

HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
SECTION_FONT = Font(name="Calibri", size=12, bold=True, color="0F294A")
BODY_FONT = Font(name="Calibri", size=10, color="1E293B")
BOLD_FONT = Font(name="Calibri", size=10, bold=True, color="0F294A")

THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)


class ExportGenerationError(Exception):
    """Raised when an export file cannot be generated."""


def _to_excel_cell_value(val: Any) -> Any:
    if val is None:
        return ""
    try:
        if pd.isna(val):
            return ""
    except (TypeError, ValueError):
        pass
    if isinstance(val, (datetime, date)):
        return val
    return val


def generate_processed_excel(session: SessionData) -> bytes:
    """Generate a multi-sheet formatted Excel workbook from actual processed results."""
    if session.df_raw is None or session.summary is None or session.data_quality is None:
        raise ExportGenerationError("Session has not been processed yet.")

    try:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Processed Records"

        df_raw = session.df_raw
        df_clean = session.df_clean
        mapping_dict = session.mapping.as_dict() if session.mapping else {}

        orig_cols = list(df_raw.columns)
        added_cols = [
            "Exception Flag",
            "Exception Count",
            "Exception Category",
            "Exception Reason",
            "Severity",
            "Data Quality Issues",
            "Review Status",
            "Reviewer Comment",
        ]
        all_headers = orig_cols + added_cols

        # Write header row
        ws.append(all_headers)
        for col_idx in range(1, len(all_headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = NAVY_FILL
            cell.font = HEADER_FONT
            cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            cell.border = THIN_BORDER
        ws.row_dimensions[1].height = 26

        # Identify which original columns are mapped date or amount for clean Excel formats
        date_cols = {
            mapping_dict.get("due_date"),
            mapping_dict.get("completion_date"),
        } - {None}
        amount_col = mapping_dict.get("amount")

        # Write data rows preserving original records
        for i in range(len(df_raw)):
            row_num = i + 2
            excs = session.row_exceptions_map.get(row_num, [])
            dq_list = session.row_dq_map.get(row_num, [])
            rev_info = session.review_state.get(row_num, {})

            has_exc = len(excs) > 0
            categories = []
            for e in excs:
                if e["category"] not in categories:
                    categories.append(e["category"])
            reasons = [f"[{e['category']}] {e['reason']}" for e in excs]

            severity_order = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}
            max_sev = (
                max(excs, key=lambda e: severity_order.get(e["severity"], 0))["severity"]
                if has_exc
                else "None"
            )
            review_status = rev_info.get(
                "review_status", "Pending Review" if has_exc else "No Action Needed"
            )
            reviewer_comment = rev_info.get("reviewer_comment", "")

            row_values: list[Any] = []
            for col in orig_cols:
                raw_val = _to_excel_cell_value(df_raw.iloc[i][col])
                # Preserve original invalid strings; format valid mapped dates/numbers cleanly
                if df_clean is not None and col == mapping_dict.get("due_date"):
                    parsed_d = df_clean.at[i, "_due_date"]
                    row_values.append(parsed_d if parsed_d is not None else raw_val)
                elif df_clean is not None and col == mapping_dict.get("completion_date"):
                    parsed_d = df_clean.at[i, "_completion_date"]
                    row_values.append(parsed_d if parsed_d is not None else raw_val)
                elif df_clean is not None and col == amount_col:
                    parsed_a = df_clean.at[i, "_amount"]
                    row_values.append(
                        float(parsed_a)
                        if parsed_a is not None and not pd.isna(parsed_a)
                        else raw_val
                    )
                else:
                    row_values.append(raw_val)

            row_values.extend(
                [
                    "Yes" if has_exc else "No",
                    len(excs),
                    "; ".join(categories) if categories else "None",
                    " | ".join(reasons) if reasons else "None",
                    max_sev,
                    " | ".join(dq_list) if dq_list else "None",
                    review_status,
                    reviewer_comment,
                ]
            )
            ws.append(row_values)

            # Apply row formatting
            excel_row_idx = i + 2
            for col_idx, col_name in enumerate(all_headers, start=1):
                c = ws.cell(row=excel_row_idx, column=col_idx)
                c.font = BODY_FONT
                c.border = THIN_BORDER
                c.alignment = Alignment(
                    vertical="top",
                    wrap_text=(col_name in ("Exception Reason", "Data Quality Issues", "Reviewer Comment")),
                )
                if i % 2 == 1:
                    c.fill = ALT_ROW_FILL
                if col_name in date_cols and isinstance(c.value, (date, datetime)):
                    c.number_format = "yyyy-mm-dd"
                elif col_name == amount_col and isinstance(c.value, (int, float)):
                    c.number_format = "#,##0.00"

        last_row = len(df_raw) + 1
        last_col_letter = get_column_letter(len(all_headers))
        ws.auto_filter.ref = f"A1:{last_col_letter}{last_row}"
        ws.freeze_panes = "A2"

        # Auto-fit column widths safely
        for col_idx, header in enumerate(all_headers, start=1):
            col_letter = get_column_letter(col_idx)
            max_len = len(str(header))
            for r_idx in range(2, min(last_row + 1, 200)):
                val_str = str(ws.cell(row=r_idx, column=col_idx).value or "")
                max_len = max(max_len, min(len(val_str), 50))
            ws.column_dimensions[col_letter].width = max(12, min(max_len + 4, 52))

        # Conditional formatting for Exception Flag & Severity
        flag_col_idx = len(orig_cols) + 1
        sev_col_idx = len(orig_cols) + 5
        flag_col_letter = get_column_letter(flag_col_idx)
        sev_col_letter = get_column_letter(sev_col_idx)

        ws.conditional_formatting.add(
            f"{flag_col_letter}2:{flag_col_letter}{last_row}",
            CellIsRule(
                operator="equal",
                formula=['"Yes"'],
                fill=PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid"),
                font=Font(color="991B1B", bold=True),
            ),
        )
        ws.conditional_formatting.add(
            f"{flag_col_letter}2:{flag_col_letter}{last_row}",
            CellIsRule(
                operator="equal",
                formula=['"No"'],
                fill=PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid"),
                font=Font(color="166534"),
            ),
        )
        for sev_label, bg, fg in (
            ("Critical", "FECACA", "7F1D1D"),
            ("High", "FED7AA", "9A3412"),
            ("Medium", "FEF08A", "854D0E"),
        ):
            ws.conditional_formatting.add(
                f"{sev_col_letter}2:{sev_col_letter}{last_row}",
                CellIsRule(
                    operator="equal",
                    formula=[f'"{sev_label}"'],
                    fill=PatternFill(start_color=bg, end_color=bg, fill_type="solid"),
                    font=Font(color=fg, bold=True),
                ),
            )

        # Worksheet 2: Exception Summary
        ws_sum = wb.create_sheet(title="Exception Summary")
        _populate_summary_sheet(ws_sum, session)

        # Worksheet 3: Data Quality & Normalisation
        ws_dq = wb.create_sheet(title="Data Quality Log")
        _populate_dq_sheet(ws_dq, session)

        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf.read()
    except ExportGenerationError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ExportGenerationError("Failed to generate the processed Excel workbook.") from exc


def _populate_summary_sheet(ws: Any, session: SessionData) -> None:
    summary = session.summary
    dq = session.data_quality
    assert summary is not None and dq is not None

    ws.append(["SmartFlow — Exception Summary Report"])
    ws["A1"].font = Font(name="Calibri", size=15, bold=True, color="0F294A")

    meta_rows = [
        ("Source File", session.filename),
        ("Processing Date", session.rules.processing_date.isoformat() if session.rules else ""),
        ("Overall Status", summary.overall_status),
        ("Status Note Approval", session.status_note.approval_status if session.status_note else "Draft"),
    ]
    ws.append([])
    for k, v in meta_rows:
        ws.append([k, v])
        ws.cell(row=ws.max_row, column=1).font = BOLD_FONT
        ws.cell(row=ws.max_row, column=2).font = BODY_FONT

    ws.append([])
    ws.append(["Key Processing Metrics", "Value"])
    _style_subtable_header(ws, ws.max_row, 2)
    kpi_rows = [
        ("Total Records Processed", summary.total_records),
        ("Records Without Exceptions", summary.records_without_exceptions),
        ("Records With Exceptions (Affected)", summary.records_with_exceptions),
        ("Affected Record Rate (%)", f"{summary.affected_record_rate_pct:.2f}%"),
        ("Total Exception Instances", summary.total_exception_instances),
        ("Records With Multiple Exceptions", summary.multi_exception_records_count),
        ("Data-Quality Issues Logged", dq.total_issues),
        ("Field Normalisations Applied", dq.normalisation_count),
    ]
    for k, v in kpi_rows:
        ws.append([k, v])
        _style_subtable_row(ws, ws.max_row, 2)

    ws.append([])
    ws.append(
        [
            "Exception Category",
            "Affected Records",
            "Exception Instances",
            "% of Total Records",
            "% of Exception Instances",
        ]
    )
    _style_subtable_header(ws, ws.max_row, 5)
    if summary.category_breakdown:
        for cat in summary.category_breakdown:
            ws.append(
                [
                    cat.category,
                    cat.affected_record_count,
                    cat.instance_count,
                    f"{cat.pct_of_total_records:.2f}%",
                    f"{cat.pct_of_exception_instances:.2f}%",
                ]
            )
            _style_subtable_row(ws, ws.max_row, 5)
    else:
        ws.append(["None", 0, 0, "0.00%", "0.00%"])
        _style_subtable_row(ws, ws.max_row, 5)

    ws.append([])
    ws.append(["Status Note", ""])
    _style_subtable_header(ws, ws.max_row, 2)
    note_text = session.status_note.current_text if session.status_note else ""
    ws.append(["Note Content", note_text])
    note_cell = ws.cell(row=ws.max_row, column=2)
    note_cell.alignment = Alignment(wrap_text=True, vertical="top")
    note_cell.font = BODY_FONT
    ws.row_dimensions[ws.max_row].height = max(60, min(220, note_text.count("\n") * 16 + 40))

    widths = [34, 24, 22, 22, 26]
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w


def _populate_dq_sheet(ws: Any, session: SessionData) -> None:
    dq = session.data_quality
    assert dq is not None

    ws.append(["Data-Quality Issues & Normalisation Audit Log"])
    ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="0F294A")
    ws.append([])

    ws.append(["Row #", "Reference ID", "Field", "Issue Type", "Original Value", "Detail"])
    _style_subtable_header(ws, ws.max_row, 6)
    if dq.issues:
        for issue in dq.issues:
            ws.append(
                [
                    issue.row_number,
                    issue.reference_id,
                    issue.field,
                    issue.issue_type,
                    issue.original_value,
                    issue.detail,
                ]
            )
            _style_subtable_row(ws, ws.max_row, 6)
    else:
        ws.append(["-", "-", "-", "None", "-", "No data-quality issues detected."])
        _style_subtable_row(ws, ws.max_row, 6)

    ws.append([])
    ws.append(["Normalisation Audit Sample (First 100 Actions)"])
    ws.cell(row=ws.max_row, column=1).font = SECTION_FONT
    ws.append(["Row #", "Reference ID", "Field", "Original Value", "Normalised Value", "Action"])
    _style_subtable_header(ws, ws.max_row, 6)
    if dq.normalisation_sample:
        for norm in dq.normalisation_sample:
            ws.append(
                [
                    norm.row_number,
                    norm.reference_id,
                    norm.field,
                    norm.original_value,
                    norm.normalised_value,
                    norm.action,
                ]
            )
            _style_subtable_row(ws, ws.max_row, 6)
    else:
        ws.append(["-", "-", "-", "-", "-", "No normalisations needed."])
        _style_subtable_row(ws, ws.max_row, 6)

    widths = [10, 20, 22, 26, 24, 48]
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w


def _style_subtable_header(ws: Any, row_idx: int, num_cols: int) -> None:
    for col_idx in range(1, num_cols + 1):
        c = ws.cell(row=row_idx, column=col_idx)
        c.fill = NAVY_FILL
        c.font = HEADER_FONT
        c.border = THIN_BORDER
        c.alignment = Alignment(horizontal="left", vertical="center")


def _style_subtable_row(ws: Any, row_idx: int, num_cols: int) -> None:
    for col_idx in range(1, num_cols + 1):
        c = ws.cell(row=row_idx, column=col_idx)
        c.font = BODY_FONT
        c.border = THIN_BORDER
        c.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
