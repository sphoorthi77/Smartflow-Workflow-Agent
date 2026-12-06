"""Tests for OpenPyXL Excel workbook and ReportLab PDF exports."""

from __future__ import annotations

import io
from datetime import date

import openpyxl

from backend.schemas import ColumnMapping, RuleConfiguration
from backend.services.excel_exporter import generate_processed_excel
from backend.services.pdf_exporter import generate_pdf_report
from backend.services.pipeline import run_processing_pipeline
from backend.services.reader import read_and_inspect_spreadsheet
from backend.storage import SessionData
from tests.conftest import make_xlsx_bytes


def test_excel_and_pdf_exports_contain_actual_results() -> None:
    raw_bytes = make_xlsx_bytes(
        {
            "Sheet1": [
                ["Ref", "Desc", "Due Date", "Completion Date", "Status", "Amount", "Owner"],
                ["INV-1", "Hosting", "2026-11-15", "", "Pending", "12000", "Alice"],
                ["INV-2", "License", "2026-12-20", "2026-12-01", "Completed", "300", "Bob"],
            ]
        }
    )
    df_raw, insp, sheets, sel, fmt, read_ms = read_and_inspect_spreadsheet(
        "exp1", "billing.xlsx", raw_bytes
    )
    session = SessionData(
        session_id="exp1",
        filename="billing.xlsx",
        file_format=fmt,
        file_bytes=raw_bytes,
        sheet_names=sheets,
        selected_sheet=sel,
        df_raw=df_raw,
        inspection=insp,
        file_reading_ms=read_ms,
    )
    mapping = ColumnMapping(
        reference_id="Ref",
        description="Desc",
        due_date="Due Date",
        completion_date="Completion Date",
        status="Status",
        amount="Amount",
        owner="Owner",
    )
    rules = RuleConfiguration(processing_date=date(2026, 12, 6))
    run_processing_pipeline(session, mapping, rules)

    # Simulate human review update before export
    session.review_state[2] = {"review_status": "Escalated", "reviewer_comment": "CFO review"}

    excel_bytes = generate_processed_excel(session)
    wb = openpyxl.load_workbook(io.BytesIO(excel_bytes))
    assert wb.sheetnames == ["Processed Records", "Exception Summary", "Data Quality Log"]

    ws = wb["Processed Records"]
    headers = [c.value for c in ws[1]]
    assert "Exception Flag" in headers
    assert "Exception Category" in headers
    assert "Review Status" in headers

    flag_idx = headers.index("Exception Flag") + 1
    cat_idx = headers.index("Exception Category") + 1
    rev_idx = headers.index("Review Status") + 1
    assert ws.cell(row=2, column=flag_idx).value == "Yes"
    assert "Overdue" in ws.cell(row=2, column=cat_idx).value
    assert "High Value" in ws.cell(row=2, column=cat_idx).value
    assert ws.cell(row=2, column=rev_idx).value == "Escalated"
    assert ws.cell(row=3, column=flag_idx).value == "No"
    assert ws.auto_filter.ref is not None

    pdf_bytes = generate_pdf_report(session)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1500
