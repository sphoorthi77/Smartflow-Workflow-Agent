# SmartFlow — Evaluation Report

**Evaluation Dataset:** `evaluation/evaluation_dataset.csv` (26 record cases + 4 error-handling cases = **30 total test cases**)
**Processing Date Used:** `2026-12-06`
**Pass Rate:** **30 / 30 (100.0%)**

## 1. Summary Metrics (Actual Run Output)

- **Total Records Processed:** 26
- **Records With Exceptions (Affected):** 18 (69.23%)
- **Records Without Exceptions:** 8
- **Total Exception Instances:** 21
- **Multi-Exception Records:** 2
- **Data-Quality Issues Logged:** 10 (Invalid Dates: 1, Invalid Numbers: 1, Duplicate Refs: 4, Missing Mandatory: 4)
- **Field Normalisations Applied:** 3
- **Missed Exceptions:** 0
- **Incorrectly Flagged Records:** 0

## 2. Measured Processing Performance

- **File Reading:** 6.3 ms
- **Data Validation & Cleaning:** 3.29 ms
- **Exception Detection:** 4.23 ms
- **Summary Generation:** 2.78 ms
- **Status-Note Generation:** 0.02 ms
- **Total End-to-End Pipeline:** 16.68 ms

## 3. 30-Case Test Matrix (Expected vs. Actual)

| Test ID | Input / Condition | Expected Result / Category | Actual Result / Category | Status | Notes |
|---|---|---|---|---|---|
| TC-01 | INV-1001; Annual cloud hosting; due=2026-12-20; status=Pending; amt=1500.00 | None | None | PASS | None |
| TC-02 | INV-1002; Office supplies; due=2026-11-10; status=Completed; amt=350.00 | None | None | PASS | None |
| TC-03 | INV-1003; Security audit; due=2026-12-31; status=In Progress; amt=10000.00 | None | None | PASS | None |
| TC-04 | INV-1004; Legal retainer; due=2026-12-14; status=Open; amt=4200.00 | None | None | PASS | None |
| TC-05 | INV-1005; Closed vendor account; due=2026-10-01; status=Closed; amt=9999.99 | None | None | PASS | None |
| TC-06 | INV-1006; Q4 software license; due=2026-12-05; status=Pending; amt=2200.00 | Overdue | Overdue | PASS | None |
| TC-07 | INV-1007; Overdue contractor bill; due=2026-10-15; status=Open; amt=4800.00 | Overdue | Overdue | PASS | None |
| TC-08 | INV-1008; Whitespace normalised date; due= 2026-11-28 ; status=in_progress; amt=$1,200.00 | Overdue | Overdue | PASS | None |
| TC-09 | INV-1009; On hold overdue item; due=2026-11-20; status=On Hold; amt=800.00 | Overdue | Overdue | PASS | None |
| TC-10 | INV-1010; Due today exact boundary; due=2026-12-06; status=Pending; amt=750.00 | Due Shortly | Due Shortly | PASS | None |
| TC-11 | INV-1011; Due in 3 days; due=2026-12-09; status=In Progress; amt=3100.00 | Due Shortly | Due Shortly | PASS | None |
| TC-12 | INV-1012; Due day 7 boundary; due=2026-12-13; status=Open; amt=600.00 | Due Shortly | Due Shortly | PASS | None |
| TC-13 | INV-1013; (blank); due=2026-12-22; status=Pending; amt=500.00 | Incomplete | Incomplete | PASS | None |
| TC-14 | (blank); Missing reference ID; due=2026-12-25; status=Open; amt=900.00 | Incomplete | Incomplete | PASS | None |
| TC-15 | INV-1015; Missing status and due date; due=blank; status=blank; amt=450.00 | Incomplete | Incomplete | PASS | None |
| TC-16 | INV-DUP1; First duplicate entry; due=2026-12-28; status=Pending; amt=1100.00 | Duplicate | Duplicate | PASS | None |
| TC-17 | INV-DUP1; Second duplicate entry; due=2026-12-28; status=Pending; amt=1100.00 | Duplicate | Duplicate | PASS | None |
| TC-18 | INV-1018; Cancelled item clean; due=2026-11-01; status=Cancelled; amt=300.00 | None | None | PASS | None |
| TC-19 | INV-1019; Enterprise server purchase; due=2026-12-29; status=Pending; amt=$10,000.01 | High Value | High Value | PASS | None |
| TC-20 | INV-1020; Data center expansion; due=2026-12-18; status=Completed; amt=55000.00 | High Value | High Value | PASS | None |
| TC-21 | INV-1021; Unknown workflow state; due=2026-12-22; status=Awaiting Signoff; amt=1200.00 | Invalid Status | Invalid Status | PASS | None |
| TC-22 | INV-1022; Unrecognised status tag; due=2026-12-23; status=Escalated_External; amt=850.00 | Invalid Status | Invalid Status | PASS | None |
| TC-23 | INV-1023; Corrupted date string; due=2026-13-45; status=Pending; amt=950.00 | None | None | PASS | None |
| TC-24 | INV-1024; Non-numeric amount string; due=2026-12-27; status=Pending; amt=TBD | None | None | PASS | None |
| TC-25 | INV-DUP2; Overdue + High Value + Duplicate; due=2026-11-18; status=Pending; amt=24500.00 | Duplicate, High Value, Overdue | Duplicate, High Value, Overdue | PASS | None |
| TC-26 | INV-DUP2; Due Shortly + Duplicate + Invalid Status? No, Pending; due=2026-12-08; status=Pending; amt=3500.00 | Due Shortly, Duplicate | Due Shortly, Duplicate | PASS | None |
| TC-27 | Empty CSV file (0 bytes) | SpreadsheetReadError | SpreadsheetReadError (handled cleanly) | PASS | SpreadsheetReadError: The uploaded file is empty (0 bytes). |
| TC-28 | Unsupported format (.docx) | SpreadsheetReadError | SpreadsheetReadError (handled cleanly) | PASS | SpreadsheetReadError: Unsupported file format '.docx'. Please upload a .xlsx, .xls, or .csv file. |
| TC-29 | Corrupted Excel (.xlsx) | SpreadsheetReadError | SpreadsheetReadError (handled cleanly) | PASS | SpreadsheetReadError: Unable to read the .xlsx file. It may be corrupted, password-protected, or not a valid Excel workbook. |
| TC-30 | Header-only CSV (0 records) | SpreadsheetReadError | SpreadsheetReadError (handled cleanly) | PASS | SpreadsheetReadError: The spreadsheet contains column headers but zero data records. |

## 4. Known Limitations

1. **Ambiguous Numeric Date Strings (`DD/MM/YYYY` vs `MM/DD/YYYY`):** Unambiguous ISO dates (`YYYY-MM-DD`) and Excel serial dates are parsed deterministically; slash-delimited dates such as `03/04/2026` rely on Pandas mixed parsing (month-first default) unless formatted as ISO or native Excel date cells.
2. **In-Memory Session Storage:** Uploaded files and review decisions live in server memory (`SessionStore`) to avoid unnecessary database infrastructure; restarting the backend clears active sessions.
3. **Single-Sheet Processing Per Run:** Multi-sheet Excel workbooks let the user switch and process any chosen sheet, one sheet at a time.
4. **Optional Groq Refinement:** Live Groq API refinement requires a valid `GROQ_API_KEY` in `.env` and outbound internet access; deterministic Python status-note generation remains fully operational offline.
