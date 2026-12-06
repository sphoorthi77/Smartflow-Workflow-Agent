"""Shared pytest fixtures for SmartFlow."""

from __future__ import annotations

import io
from datetime import date

import openpyxl
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.schemas import ColumnMapping, RuleConfiguration


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture()
def standard_mapping() -> ColumnMapping:
    return ColumnMapping(
        reference_id="Reference ID",
        description="Description",
        due_date="Due Date",
        completion_date="Completion Date",
        status="Status",
        amount="Amount",
        owner="Owner",
    )


@pytest.fixture()
def fixed_rules() -> RuleConfiguration:
    return RuleConfiguration(processing_date=date(2026, 12, 6))


def make_xlsx_bytes(sheets: dict[str, list[list[object]]]) -> bytes:
    """Create an in-memory .xlsx workbook from sheet -> rows mapping."""
    wb = openpyxl.Workbook()
    first = True
    for sheet_name, rows in sheets.items():
        if first:
            ws = wb.active
            ws.title = sheet_name
            first = False
        else:
            ws = wb.create_sheet(title=sheet_name)
        for row in rows:
            ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()
