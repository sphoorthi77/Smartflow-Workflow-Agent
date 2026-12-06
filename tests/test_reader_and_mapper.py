"""Tests for spreadsheet ingestion (Excel/CSV) and flexible column mapping."""

from __future__ import annotations

import pytest

from backend.schemas import ColumnMapping
from backend.services.mapper import (
    suggest_column_mappings,
    validate_mapping_against_columns,
)
from backend.services.reader import (
    SpreadsheetReadError,
    read_and_inspect_spreadsheet,
)
from tests.conftest import make_xlsx_bytes


def test_read_xlsx_and_inspect_multi_sheet() -> None:
    xlsx_bytes = make_xlsx_bytes(
        {
            "Operations": [
                ["Invoice No", "Task Summary", "Payment Due", "State", "Total ($)", "Assigned To"],
                ["INV-001", "Server renewal", "2026-12-01", "Pending", "1500.00", "Alice"],
                ["INV-002", "Audit prep", "2026-12-10", "Completed", "250.00", ""],
                ["INV-002", "Audit prep", "2026-12-10", "Completed", "250.00", ""],
            ],
            "Secondary": [
                ["Ref", "Notes"],
                ["X-1", "Backup sheet"],
            ],
        }
    )

    df_raw, insp, sheet_names, selected, fmt, read_ms = read_and_inspect_spreadsheet(
        "s1", "ops.xlsx", xlsx_bytes
    )

    assert fmt == "Excel (.xlsx)"
    assert sheet_names == ["Operations", "Secondary"]
    assert selected == "Operations"
    assert insp.row_count == 3
    assert insp.column_count == 6
    assert insp.exact_duplicate_row_count == 2
    assert read_ms >= 0
    assert len(df_raw) == 3

    # Verify sheet switching works
    df_sec, insp_sec, _, sel_sec, _, _ = read_and_inspect_spreadsheet(
        "s1", "ops.xlsx", xlsx_bytes, sheet_name="Secondary"
    )
    assert sel_sec == "Secondary"
    assert insp_sec.row_count == 1
    assert list(df_sec.columns) == ["Ref", "Notes"]


def test_read_csv_with_semicolon_and_bom() -> None:
    csv_text = "\ufeffRef_No;Details;Deadline;Status;Balance\nR-10;Fix bug;2026-12-01;Open;400\nR-11;Review;;Pending;900\n"
    df_raw, insp, _, _, fmt, _ = read_and_inspect_spreadsheet(
        "s2", "items.csv", csv_text.encode("utf-8")
    )
    assert fmt == "CSV"
    assert insp.row_count == 2
    assert insp.column_count == 5
    assert df_raw.loc[0, "Ref_No"] == "R-10"


def test_error_handling_for_invalid_files() -> None:
    with pytest.raises(SpreadsheetReadError, match="Unsupported file format"):
        read_and_inspect_spreadsheet("s", "bad.txt", b"hello")

    with pytest.raises(SpreadsheetReadError, match="empty"):
        read_and_inspect_spreadsheet("s", "empty.csv", b"")

    with pytest.raises(SpreadsheetReadError, match="zero data records"):
        read_and_inspect_spreadsheet("s", "headers_only.csv", b"A,B,C\n")

    with pytest.raises(SpreadsheetReadError, match="corrupted"):
        read_and_inspect_spreadsheet("s", "broken.xlsx", b"not-a-zip-file")


def test_flexible_column_mapping_and_conflict_detection() -> None:
    cols = [
        "Invoice No",
        "Item Description",
        "Payment Due Date",
        "Closed Date",
        "Workflow Status",
        "Invoice Amount",
        "Responsible Person",
    ]
    suggestions = {s.business_field: s for s in suggest_column_mappings(cols)}
    assert suggestions["reference_id"].suggested_column == "Invoice No"
    assert suggestions["description"].suggested_column == "Item Description"
    assert suggestions["due_date"].suggested_column == "Payment Due Date"
    assert suggestions["completion_date"].suggested_column == "Closed Date"
    assert suggestions["status"].suggested_column == "Workflow Status"
    assert suggestions["amount"].suggested_column == "Invoice Amount"
    assert suggestions["owner"].suggested_column == "Responsible Person"

    # Reject mapping same column twice or non-existent column
    bad_map = ColumnMapping(reference_id="Invoice No", status="Invoice No")
    errs = validate_mapping_against_columns(bad_map, cols)
    assert len(errs) == 1
    assert "cannot be mapped to both" in errs[0]

    missing_col_map = ColumnMapping(reference_id="NoSuchColumn")
    errs2 = validate_mapping_against_columns(missing_col_map, cols)
    assert len(errs2) == 1
    assert "does not exist" in errs2[0]
