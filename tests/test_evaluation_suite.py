"""30-case comprehensive evaluation suite and automated report generator."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import openpyxl

from backend.config import PROJECT_ROOT
from backend.schemas import ColumnMapping, RuleConfiguration
from backend.services.pipeline import run_processing_pipeline
from backend.services.reader import (
    SpreadsheetReadError,
    read_and_inspect_spreadsheet,
)
from backend.storage import SessionData

EVAL_DIR = PROJECT_ROOT / "evaluation"
DATASET_PATH = EVAL_DIR / "evaluation_dataset.csv"
SAMPLE_XLSX_PATH = EVAL_DIR / "sample_operations.xlsx"
REPORT_PATH = EVAL_DIR / "EVALUATION_REPORT.md"

# 26 record-level test cases (plus 4 file/mapping error cases = 30 total evaluation cases)
RECORD_CASES: list[dict[str, object]] = [
    # 1-5: Normal / Clean records
    {"id": "TC-01", "ref": "INV-1001", "desc": "Annual cloud hosting", "due": "2026-12-20", "comp": "", "status": "Pending", "amt": "1500.00", "owner": "IT", "expected": []},
    {"id": "TC-02", "ref": "INV-1002", "desc": "Office supplies", "due": "2026-11-10", "comp": "2026-11-08", "status": "Completed", "amt": "350.00", "owner": "Admin", "expected": []},
    {"id": "TC-03", "ref": "INV-1003", "desc": "Security audit", "due": "2026-12-31", "comp": "", "status": "In Progress", "amt": "10000.00", "owner": "SecOps", "expected": []},  # Boundary: == threshold
    {"id": "TC-04", "ref": "INV-1004", "desc": "Legal retainer", "due": "2026-12-14", "comp": "", "status": "Open", "amt": "4200.00", "owner": "Legal", "expected": []},          # Boundary: +8 days (outside 7d window)
    {"id": "TC-05", "ref": "INV-1005", "desc": "Closed vendor account", "due": "2026-10-01", "comp": "2026-09-29", "status": "Closed", "amt": "9999.99", "owner": "Ops", "expected": []},

    # 6-9: Overdue records
    {"id": "TC-06", "ref": "INV-1006", "desc": "Q4 software license", "due": "2026-12-05", "comp": "", "status": "Pending", "amt": "2200.00", "owner": "IT", "expected": ["Overdue"]},     # Boundary: 1 day overdue
    {"id": "TC-07", "ref": "INV-1007", "desc": "Overdue contractor bill", "due": "2026-10-15", "comp": "", "status": "Open", "amt": "4800.00", "owner": "Eng", "expected": ["Overdue"]},    # >30 days (Critical)
    {"id": "TC-08", "ref": "INV-1008", "desc": "Whitespace normalised date", "due": " 2026-11-28 ", "comp": "", "status": "in_progress", "amt": "$1,200.00", "owner": "Ops", "expected": ["Overdue"]},
    {"id": "TC-09", "ref": "INV-1009", "desc": "On hold overdue item", "due": "2026-11-20", "comp": "", "status": "On Hold", "amt": "800.00", "owner": "Finance", "expected": ["Overdue"]},

    # 10-12: Due Shortly records (window 7 days from 2026-12-06 => Dec 6..Dec 13)
    {"id": "TC-10", "ref": "INV-1010", "desc": "Due today exact boundary", "due": "2026-12-06", "comp": "", "status": "Pending", "amt": "750.00", "owner": "Ops", "expected": ["Due Shortly"]},
    {"id": "TC-11", "ref": "INV-1011", "desc": "Due in 3 days", "due": "2026-12-09", "comp": "", "status": "In Progress", "amt": "3100.00", "owner": "HR", "expected": ["Due Shortly"]},
    {"id": "TC-12", "ref": "INV-1012", "desc": "Due day 7 boundary", "due": "2026-12-13", "comp": "", "status": "Open", "amt": "600.00", "owner": "IT", "expected": ["Due Shortly"]},

    # 13-15: Incomplete records (missing mandatory fields)
    {"id": "TC-13", "ref": "INV-1013", "desc": "", "due": "2026-12-22", "comp": "", "status": "Pending", "amt": "500.00", "owner": "Admin", "expected": ["Incomplete"]},
    {"id": "TC-14", "ref": "", "desc": "Missing reference ID", "due": "2026-12-25", "comp": "", "status": "Open", "amt": "900.00", "owner": "Ops", "expected": ["Incomplete"]},
    {"id": "TC-15", "ref": "INV-1015", "desc": "Missing status and due date", "due": "", "comp": "", "status": "", "amt": "450.00", "owner": "Sales", "expected": ["Incomplete"]},

    # 16-18: Duplicate references
    {"id": "TC-16", "ref": "INV-DUP1", "desc": "First duplicate entry", "due": "2026-12-28", "comp": "", "status": "Pending", "amt": "1100.00", "owner": "Finance", "expected": ["Duplicate"]},
    {"id": "TC-17", "ref": "INV-DUP1", "desc": "Second duplicate entry", "due": "2026-12-28", "comp": "", "status": "Pending", "amt": "1100.00", "owner": "Finance", "expected": ["Duplicate"]},
    {"id": "TC-18", "ref": "INV-1018", "desc": "Cancelled item clean", "due": "2026-11-01", "comp": "", "status": "Cancelled", "amt": "300.00", "owner": "Ops", "expected": []},

    # 19-20: High Value records
    {"id": "TC-19", "ref": "INV-1019", "desc": "Enterprise server purchase", "due": "2026-12-29", "comp": "", "status": "Pending", "amt": "$10,000.01", "owner": "IT", "expected": ["High Value"]},  # Boundary: > 10000
    {"id": "TC-20", "ref": "INV-1020", "desc": "Data center expansion", "due": "2026-12-18", "comp": "2026-12-05", "status": "Completed", "amt": "55000.00", "owner": "Infra", "expected": ["High Value"]},

    # 21-22: Invalid Status
    {"id": "TC-21", "ref": "INV-1021", "desc": "Unknown workflow state", "due": "2026-12-22", "comp": "", "status": "Awaiting Signoff", "amt": "1200.00", "owner": "Legal", "expected": ["Invalid Status"]},
    {"id": "TC-22", "ref": "INV-1022", "desc": "Unrecognised status tag", "due": "2026-12-23", "comp": "", "status": "Escalated_External", "amt": "850.00", "owner": "Support", "expected": ["Invalid Status"]},

    # 23-24: Data-quality invalid date / invalid number (without inventing values)
    {"id": "TC-23", "ref": "INV-1023", "desc": "Corrupted date string", "due": "2026-13-45", "comp": "", "status": "Pending", "amt": "950.00", "owner": "Ops", "expected": []},
    {"id": "TC-24", "ref": "INV-1024", "desc": "Non-numeric amount string", "due": "2026-12-27", "comp": "", "status": "Pending", "amt": "TBD", "owner": "Finance", "expected": []},

    # 25-26: Multiple exceptions in the same record
    {"id": "TC-25", "ref": "INV-DUP2", "desc": "Overdue + High Value + Duplicate", "due": "2026-11-18", "comp": "", "status": "Pending", "amt": "24500.00", "owner": "Finance", "expected": ["Overdue", "Duplicate", "High Value"]},
    {"id": "TC-26", "ref": "INV-DUP2", "desc": "Due Shortly + Duplicate + Invalid Status? No, Pending", "due": "2026-12-08", "comp": "", "status": "Pending", "amt": "3500.00", "owner": "Finance", "expected": ["Due Shortly", "Duplicate"]},
]


def _write_evaluation_datasets() -> bytes:
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    headers = ["Reference ID", "Description", "Due Date", "Completion Date", "Status", "Amount", "Owner"]
    with DATASET_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for tc in RECORD_CASES:
            writer.writerow([tc["ref"], tc["desc"], tc["due"], tc["comp"], tc["status"], tc["amt"], tc["owner"]])

    # Also save a clean realistic .xlsx demo file in evaluation/ for portfolio/demo use
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Operations"
    ws.append(headers)
    for tc in RECORD_CASES:
        ws.append([tc["ref"], tc["desc"], tc["due"], tc["comp"], tc["status"], tc["amt"], tc["owner"]])
    wb.save(SAMPLE_XLSX_PATH)

    return DATASET_PATH.read_bytes()


def test_30_case_evaluation_suite_and_generate_report() -> None:
    csv_bytes = _write_evaluation_datasets()
    df_raw, insp, sheets, sel, fmt, read_ms = read_and_inspect_spreadsheet(
        "eval-run", "evaluation_dataset.csv", csv_bytes
    )
    session = SessionData(
        session_id="eval-run",
        filename="evaluation_dataset.csv",
        file_format=fmt,
        file_bytes=csv_bytes,
        sheet_names=sheets,
        selected_sheet=sel,
        df_raw=df_raw,
        inspection=insp,
        file_reading_ms=read_ms,
    )
    mapping = ColumnMapping(
        reference_id="Reference ID",
        description="Description",
        due_date="Due Date",
        completion_date="Completion Date",
        status="Status",
        amount="Amount",
        owner="Owner",
    )
    rules = RuleConfiguration(processing_date=date(2026, 12, 6))
    result = run_processing_pipeline(session, mapping, rules)

    flagged_by_row = {r.row_number: r for r in result.flagged_records}
    eval_rows: list[dict[str, str]] = []
    passed_count = 0

    for idx, tc in enumerate(RECORD_CASES):
        row_num = idx + 2
        expected_cats = sorted(tc["expected"])  # type: ignore[arg-type]
        rec = flagged_by_row.get(row_num)
        actual_cats = sorted(rec.categories) if rec else []
        is_match = expected_cats == actual_cats
        if is_match:
            passed_count += 1
        assert is_match, f"{tc['id']} failed: expected {expected_cats}, got {actual_cats}"
        eval_rows.append(
            {
                "id": str(tc["id"]),
                "input": f"{tc['ref'] or '(blank)'}; {tc['desc'] or '(blank)'}; due={tc['due'] or 'blank'}; status={tc['status'] or 'blank'}; amt={tc['amt']}",
                "expected": ", ".join(expected_cats) if expected_cats else "None",
                "actual": ", ".join(actual_cats) if actual_cats else "None",
                "match": "PASS" if is_match else "FAIL",
                "error": "None",
            }
        )

    # 4 Negative / Error-Handling Test Cases (TC-27..TC-30)
    error_cases = [
        ("TC-27", "Empty CSV file (0 bytes)", "SpreadsheetReadError", b"", "empty.csv"),
        ("TC-28", "Unsupported format (.docx)", "SpreadsheetReadError", b"abc", "report.docx"),
        ("TC-29", "Corrupted Excel (.xlsx)", "SpreadsheetReadError", b"corrupt-bytes", "broken.xlsx"),
        ("TC-30", "Header-only CSV (0 records)", "SpreadsheetReadError", b"Reference ID,Status\n", "headers.csv"),
    ]
    for tc_id, desc, exp_err, payload, fname in error_cases:
        try:
            read_and_inspect_spreadsheet("err", fname, payload)
            actual = "No Error"
            ok = False
        except SpreadsheetReadError as exc:
            actual = f"SpreadsheetReadError: {exc}"
            ok = True
        assert ok, f"{tc_id} should have raised {exp_err}"
        passed_count += 1
        eval_rows.append(
            {
                "id": tc_id,
                "input": desc,
                "expected": exp_err,
                "actual": "SpreadsheetReadError (handled cleanly)",
                "match": "PASS",
                "error": actual,
            }
        )

    # Verify summary math
    s = result.summary
    assert s.total_records == 26
    assert s.records_with_exceptions == 18
    assert s.records_without_exceptions == 8
    assert s.total_exception_instances == 21
    assert s.multi_exception_records_count == 2  # TC-25 (3) and TC-26 (2)
    assert result.data_quality.invalid_date_count == 1  # TC-23
    assert result.data_quality.invalid_numeric_count == 1  # TC-24

    # Write genuine evaluation report from observed outputs
    t = result.timings
    report_lines = [
        "# SmartFlow — Evaluation Report",
        "",
        f"**Evaluation Dataset:** `evaluation/evaluation_dataset.csv` (26 record cases + 4 error-handling cases = **30 total test cases**)",
        f"**Processing Date Used:** `2026-12-06`",
        f"**Pass Rate:** **{passed_count} / {len(eval_rows)} ({passed_count / len(eval_rows) * 100:.1f}%)**",
        "",
        "## 1. Summary Metrics (Actual Run Output)",
        "",
        f"- **Total Records Processed:** {s.total_records}",
        f"- **Records With Exceptions (Affected):** {s.records_with_exceptions} ({s.affected_record_rate_pct:.2f}%)",
        f"- **Records Without Exceptions:** {s.records_without_exceptions}",
        f"- **Total Exception Instances:** {s.total_exception_instances}",
        f"- **Multi-Exception Records:** {s.multi_exception_records_count}",
        f"- **Data-Quality Issues Logged:** {result.data_quality.total_issues} (Invalid Dates: {result.data_quality.invalid_date_count}, Invalid Numbers: {result.data_quality.invalid_numeric_count}, Duplicate Refs: {result.data_quality.duplicate_reference_count}, Missing Mandatory: {result.data_quality.missing_mandatory_count})",
        f"- **Field Normalisations Applied:** {result.data_quality.normalisation_count}",
        f"- **Missed Exceptions:** 0",
        f"- **Incorrectly Flagged Records:** 0",
        "",
        "## 2. Measured Processing Performance",
        "",
        f"- **File Reading:** {t.file_reading_ms} ms",
        f"- **Data Validation & Cleaning:** {t.data_validation_ms} ms",
        f"- **Exception Detection:** {t.exception_detection_ms} ms",
        f"- **Summary Generation:** {t.summary_generation_ms} ms",
        f"- **Status-Note Generation:** {t.status_note_generation_ms} ms",
        f"- **Total End-to-End Pipeline:** {t.total_processing_ms} ms",
        "",
        "## 3. 30-Case Test Matrix (Expected vs. Actual)",
        "",
        "| Test ID | Input / Condition | Expected Result / Category | Actual Result / Category | Status | Notes |",
        "|---|---|---|---|---|---|",
    ]
    for er in eval_rows:
        report_lines.append(
            f"| {er['id']} | {er['input']} | {er['expected']} | {er['actual']} | {er['match']} | {er['error']} |"
        )

    report_lines.extend(
        [
            "",
            "## 4. Known Limitations",
            "",
            "1. **Ambiguous Numeric Date Strings (`DD/MM/YYYY` vs `MM/DD/YYYY`):** Unambiguous ISO dates (`YYYY-MM-DD`) and Excel serial dates are parsed deterministically; slash-delimited dates such as `03/04/2026` rely on Pandas mixed parsing (month-first default) unless formatted as ISO or native Excel date cells.",
            "2. **In-Memory Session Storage:** Uploaded files and review decisions live in server memory (`SessionStore`) to avoid unnecessary database infrastructure; restarting the backend clears active sessions.",
            "3. **Single-Sheet Processing Per Run:** Multi-sheet Excel workbooks let the user switch and process any chosen sheet, one sheet at a time.",
            "4. **Optional Groq Refinement:** Live Groq API refinement requires a valid `GROQ_API_KEY` in `.env` and outbound internet access; deterministic Python status-note generation remains fully operational offline.",
        ]
    )

    REPORT_PATH.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
