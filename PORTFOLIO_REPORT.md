# SmartFlow — Internship Portfolio Project Report

## 1. Problem Statement
Operational teams regularly track invoices, tasks, and compliance items in Excel and CSV spreadsheets. Reviewing these files manually to spot overdue deliverables, missing fields, duplicate reference numbers, invalid statuses, and high-value items—and then writing a concise management update—is slow, repetitive, and prone to counting mistakes, especially when spreadsheets vary in column naming and structure.

## 2. Objective
Build a production-structured, deterministic Python workflow automation web application (**SmartFlow**) that ingests real `.xlsx`, `.xls`, and `.csv` spreadsheets, validates and cleans records safely, detects multi-rule business exceptions, calculates accurate Pandas summaries, generates an editable executive status note (with optional Groq wording refinement), supports human review, and exports formatted Excel and PDF reports.

## 3. Input Spreadsheet
SmartFlow does not rely on fixed schemas or hardcoded sample records. On upload, `backend/services/reader.py` inspects the uploaded workbook or CSV and reports filename, format, dimensions, sheet names, inferred column data types, missing-value counts, exact duplicate row counts, and sample records. Sample test files (`evaluation/evaluation_dataset.csv` and `evaluation/sample_operations.xlsx`) are stored strictly in `evaluation/` for testing and demonstrations.

## 4. Data-Processing Methodology
1. **Flexible Column Mapping (`mapper.py`):** Auto-suggests mappings for 7 canonical business fields (`reference_id`, `description`, `due_date`, `completion_date`, `status`, `amount`, `owner`) using non-overlapping synonym scoring, with full user override and partial-mapping support.
2. **Non-Destructive Validation & Normalisation (`validator.py`):** Preserves the raw DataFrame untouched while producing a cleaned copy (`df_clean`). Trims whitespace, converts Excel serial dates and mixed calendar formats to ISO `YYYY-MM-DD`, strips currency symbols/commas from numerical values, standardises status casing, and logs every transformation in a `NormalisationEntry` audit trail.
3. **Separation of Concerns:** Unparseable dates, invalid numbers, missing mandatory values, duplicate references, and status-completion mismatches are logged as **Data-Quality Issues** without deleting duplicates or inventing missing values.

## 5. Exception Detection Rules
`backend/services/rules.py` evaluates every record deterministically across all enabled and applicable rules without short-circuiting after the first flag:
- **Overdue (`RULE_OVERDUE`):** Pending status and `due_date < processing_date` (`Critical` if >30 days late, `High` otherwise).
- **Due Shortly (`RULE_DUE_SHORTLY`):** Pending status and `due_date` within `[processing_date, processing_date + window_days]`.
- **Incomplete (`RULE_INCOMPLETE`):** One or more user-selected mandatory fields are blank.
- **Duplicate (`RULE_DUPLICATE`):** Non-blank single or composite key fields appear more than once.
- **High Value (`RULE_HIGH_VALUE`):** Valid numeric amount strictly exceeds user-defined threshold.
- **Invalid Status (`RULE_INVALID_STATUS`):** Non-blank status falls outside the user's accepted status list.

## 6. Application Architecture
- **Backend:** FastAPI (`backend/main.py`) orchestrating modular services under `backend/services/` with Pydantic schemas (`backend/schemas.py`) and thread-safe in-memory session state (`backend/storage.py`).
- **Frontend:** Responsive HTML/CSS/JavaScript dashboard (`frontend/`) featuring a genuine 7-stage pipeline tracker, inspection tables, dynamic rule availability filtering, searchable Exception Explorer with modal detail inspection, Status-Note Workspace, and Export Centre.
- See [ARCHITECTURE.md](ARCHITECTURE.md) for the workflow diagram.

## 7. Technology Stack
Python 3.13, Pandas (`2.3.3`), OpenPyXL (`3.1.5`), xlrd (`2.0.2`), FastAPI (`0.165.2`), Uvicorn (`0.55.0`), ReportLab (`5.1.3`), Groq Python SDK (`1.7.0`), python-dotenv (`1.2.4`), Pytest (`9.2.0`), HTTPX (`0.29.0`), and vanilla HTML/CSS/JS. No vector databases, RAG, or LangChain dependencies were introduced.

## 8. Status-Note Generation Methodology
- **Primary Deterministic Engine (`status_note.py`):** Dynamically composes an executive update from validated `ExceptionSummary` and `DataQualitySummary` metrics, explicitly distinguishing affected records from total exception instances and listing priority records and category-appropriate follow-up actions.
- **Optional Groq Refinement (`groq_service.py`):** Sends only validated summary JSON and the deterministic draft to Groq (`llama-3.3-70b-versatile` by default), followed by `verify_refined_note_consistency()` to verify that core record and category counts were not altered.

## 9. Human Review Process
Reviewers can inspect all stacked exceptions on any record in the Exception Explorer, assign per-record review decisions (`Pending Review`, `Approved`, `Resolved`, `Escalated`, `Dismissed`) with comments, compare the original Python draft against any Groq-refined draft, edit wording directly, accept/reject AI wording, and formally approve the final status note prior to export.

## 10. Testing and Evaluation
Automated verification covers 13 pytest test functions across unit, integration, export, and API layers, plus a 30-case evaluation suite (`tests/test_evaluation_suite.py`) testing clean records, boundary conditions (`amount == threshold`, `due_date == processing_date`, `due_date == processing_date + window_days`, `+8 days`), invalid dates/numbers, multi-exception stacking, and negative file-error cases.

## 11. Actual Results
Observed from running `.\.venv\Scripts\python.exe -m pytest -v`:
- **Test Suite:** `13 passed` in `0.20s`.
- **30-Case Evaluation Dataset (`evaluation/EVALUATION_REPORT.md`):** `30 / 30 (100.0%)` passed (`0` missed exceptions, `0` false positives).
  - 26 data records processed -> 18 affected records (`69.23%`), 8 clean records, 21 total exception instances, 2 multi-exception records, 10 data-quality issues, 3 normalisations.
  - Measured end-to-end processing time: `16.67 ms` (`6.29 ms` reading, `3.47 ms` validation, `4.12 ms` rules, `2.71 ms` summary, `0.02 ms` status note).
- **Live Server Verification:** FastAPI + static UI verified on `http://127.0.0.1:8765` returning HTTP `200` for `/api/health`, `/`, `/static/js/app.js`, and `/static/css/styles.css`.

## 12. Limitations and Future Improvements
- **Groq Live Call Status:** Live Groq API status-note refinement was tested end-to-end (`POST /api/sessions/{session_id}/refine-note`) using `qwen/qwen3.8-27b` configured via `.env`, passing the numeric consistency check (`verification_passed: True`). Missing-key fallback and error handling were additionally verified via automated pytest tests.
- **Date Disambiguation:** Slash-delimited ambiguous dates rely on Pandas mixed parsing defaults; adding a per-column `DMY`/`MDY` selector is a straightforward next enhancement.
- **Session Persistence:** Sessions are stored in memory and clear on restart; optional SQLite persistence could support multi-day audit history if needed later.
