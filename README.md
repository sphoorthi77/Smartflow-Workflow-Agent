# SmartFlow — Spreadsheet Workflow Automation

**SmartFlow** is a deterministic Python and FastAPI web application that reads uploaded Excel or CSV spreadsheets, validates and normalises records without altering source data, flags business-rule exceptions, analyses exception statistics with Pandas, generates an editable status note, and exports formatted Excel, PDF, CSV, JSON, and text deliverables.

---

## 1. Project Overview

Operations, finance, and compliance teams routinely spend hours manually scanning spreadsheet trackers for overdue tasks, missing information, duplicate reference IDs, invalid statuses, and high-value items before drafting management status updates. SmartFlow automates this workflow end-to-end while preserving full transparency, human-in-the-loop review, and auditability.

## 2. Original Assignment Requirement

> **Build a tool that reads a spreadsheet, flags exceptions and writes a status note.**

SmartFlow fulfills this requirement with actual file ingestion, flexible column mapping, non-destructive validation, configurable multi-exception rule evaluation, Pandas analytics, deterministic Python status-note generation, optional Groq wording refinement, human review/approval controls, and multi-format export.

## 3. Problem Statement

Manual spreadsheet exception checks are error-prone, inconsistent across differently structured workbooks, and time-consuming to summarise. Conversely, using an LLM directly to inspect spreadsheets risks hallucinated counts or missed records. SmartFlow separates responsibilities: **deterministic Python and Pandas** handle all validation, rule evaluation, and statistics, while an LLM (Groq API) is strictly optional and restricted to polishing the wording of already-verified status notes.

## 4. Input and Output

### Inputs
- Uploaded spreadsheets: `.xlsx`, `.xls`, and `.csv` (up to 25 MB, configurable via `MAX_UPLOAD_SIZE_MB`).
- Any column naming or ordering (user reviews/edits column mappings after upload).
- Configurable processing date and business-rule parameters.

### Outputs
1. **Processed Excel Workbook (`*_processed.xlsx`):** Original records preserved in full with appended `Exception Flag`, `Exception Count`, `Exception Category`, `Exception Reason`, `Severity`, `Data Quality Issues`, `Review Status`, and `Reviewer Comment` columns, filters, column widths, conditional formatting, plus `Exception Summary` and `Data Quality Log` worksheets.
2. **Executive PDF Report (`*_report.pdf`):** Formatted ReportLab report containing KPI summary, approved/draft status note, category breakdown, data-quality summary, and priority flagged records.
3. **Exception Summary Report (`*_exception_summary.csv` & `.json`):** Exact counts, percentages, and data-quality breakdowns.
4. **Status Note (`*_status_note.txt`):** Reviewed and approved operational status note with approval metadata.

## 5. Architecture and Data Flow

```
Upload (.xlsx/.xls/.csv)
  -> reader.py (Inspect structure, dtypes, missing counts, duplicates, samples)
  -> mapper.py (Heuristic column suggestions + user confirmation)
  -> validator.py (Non-destructive normalisation + Data-Quality Issue logging)
  -> rules.py (Configurable rule applicability + multi-exception detection)
  -> analyzer.py (Pandas aggregations: affected records vs. exception instances)
  -> status_note.py (Deterministic Python template status note)
  -> [Optional] groq_service.py (Wording refinement + numeric consistency check)
  -> Human Review (Explorer review status + editable Status Note approval)
  -> Export Centre (excel_exporter.py, pdf_exporter.py, CSV/JSON/TXT)
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full system diagram and design principles.

## 6. Technology Stack and Reasons

| Technology | Purpose |
|---|---|
| **Python 3.13** | Core deterministic automation logic, rules engine, and pipeline orchestration. |
| **Pandas (`>=2.2.3,<3.0.0`)** | Vectorised spreadsheet analysis, column profiling, duplicate detection, and summary aggregations. |
| **OpenPyXL** | Reading `.xlsx` files and generating formatted multi-sheet Excel workbooks with filters and conditional formatting. |
| **xlrd** | Reading legacy `.xls` Excel workbooks where supported. |
| **FastAPI & Uvicorn** | Clean REST API backend with automatic Pydantic validation and static frontend hosting. |
| **HTML / CSS / JavaScript** | Responsive, dependency-free business operations dashboard UI. |
| **ReportLab** | Programmatic generation of structured, multi-section PDF reports. |
| **Groq Python SDK (`groq`)** | Optional natural-language refinement of validated status-note wording. |
| **python-dotenv** | Secure loading of `GROQ_API_KEY` and `GROQ_MODEL` from a local `.env` file. |
| **Pytest & HTTPX** | Automated unit, integration, API end-to-end, and 30-case evaluation testing. |

## 7. Spreadsheet Upload and Column Mapping

- Upload any `.xlsx`, `.xls`, or `.csv` file via drag-and-drop or file browser.
- Multi-sheet `.xlsx`/`.xls` files expose a worksheet selector to inspect and process a chosen sheet.
- `backend/services/mapper.py` matches headers to 7 canonical business fields (`reference_id`, `description`, `due_date`, `completion_date`, `status`, `amount`, `owner`) using non-overlapping bipartite scoring and displays confidence badges (`High`, `Medium`, `Unmapped`).
- Partial mappings are supported: rules whose required fields are unmapped are cleanly marked unavailable with an explanation rather than forcing irrelevant configuration.

## 8. Exception Detection Methodology

1. **Non-Destructive Validation (`backend/services/validator.py`):** Preserves `df_raw` untouched, builds `df_clean`, logs every normalisation (whitespace trimming, ISO date standardisation, currency stripping, status casing), and logs Data-Quality Issues (`Missing Mandatory Value`, `Invalid Date Format`, `Invalid Numerical Value`, `Duplicate Reference Number`, `Potentially Inconsistent Record`) separately from business exceptions.
2. **Multi-Exception Rule Evaluation (`backend/services/rules.py`):** Evaluates every record against all enabled and applicable rules without stopping at the first exception.
3. **Accurate Summary Calculation (`backend/services/analyzer.py`):** Explicitly distinguishes *affected records* (`records_with_exceptions`) from *total exception instances* (`total_exception_instances`) so multi-exception records are never double-counted in record percentages.

## 9. Rule Configuration

Users can configure:
- **Processing Date** (reference date for overdue/due-shortly checks).
- **Overdue Records (`RULE_OVERDUE`):** Pending statuses list; flags pending items with `due_date < processing_date` (`Critical` if >30 days, `High` otherwise).
- **Records Due Shortly (`RULE_DUE_SHORTLY`):** Configurable alert window in days (default `7`) and pending statuses.
- **Incomplete Records (`RULE_INCOMPLETE`):** Selectable subset of mapped mandatory fields.
- **Duplicate Records (`RULE_DUPLICATE`):** Selectable single or composite key fields; flags all occurrences without deleting rows.
- **High-Value Records (`RULE_HIGH_VALUE`):** Configurable numerical threshold (flags `amount > threshold`).
- **Invalid Status (`RULE_INVALID_STATUS`):** Configurable list of accepted workflow statuses.

## 10. Status-Note Generation

`backend/services/status_note.py` builds a structured executive status note strictly from validated summary and data-quality objects—covering total records, overall status, affected records vs. exception instances, category breakdown percentages, data-quality observations, priority records, and category-specific follow-up actions. Users can read the original Python draft alongside an editable working copy, edit wording, and approve the final version.

## 11. Groq API Integration

`backend/services/groq_service.py` uses the official `groq` Python SDK (`client.chat.completions.create`) optionally when requested by the user:
- Receives **only** validated summary JSON and the deterministic draft note.
- Runs `verify_refined_note_consistency()` after receiving the response to confirm core record counts and category counts were not altered or omitted.
- Preserves the original deterministic draft separately so users can Accept, Reject, or Reset at any time.
- If `GROQ_API_KEY` is absent, or if Groq times out, hits rate limits, or fails, the core spreadsheet pipeline and deterministic status note continue unaffected.

## 12. API Key Configuration

1. Create a file named `.env` in the project root (`Smartflow/.env`).
2. Add your Groq API key and optional model override:
   ```ini
   GROQ_API_KEY=your_groq_api_key_here
   GROQ_MODEL=llama-3.3-70b-versatile
   ```
3. `.env` is listed in `.gitignore` and must never be committed to version control or exposed to frontend JavaScript.

## 13. Installation Instructions

```powershell
# From the Smartflow project root:
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 14. How to Run the Application

```powershell
.\.venv\Scripts\python.exe run.py
```

Open your browser at `http://127.0.0.1:8000`. A sample spreadsheet for manual testing is available at `evaluation/sample_operations.xlsx`.

## 15. How to Execute Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

This runs 13 automated test functions across all modules (`reader`, `mapper`, `validator`, `rules`, `analyzer`, `status_note`, mocked `groq_service`, `excel_exporter`, `pdf_exporter`, FastAPI end-to-end API workflow, and the 30-case evaluation suite).

## 16. How to Evaluate Results

Running `tests/test_evaluation_suite.py` processes `evaluation/evaluation_dataset.csv` (26 record test cases + 4 negative file-error cases = 30 cases) and writes a complete expected-vs-actual matrix and timing breakdown to [evaluation/EVALUATION_REPORT.md](evaluation/EVALUATION_REPORT.md).

Observed results from the latest test run:
- **Pytest Suite:** `13 passed` in `0.20s`
- **30-Case Evaluation Matrix:** `30 / 30 (100.0%)` pass rate (`0` missed exceptions, `0` incorrectly flagged records)
- **End-to-End Pipeline Time (26 records):** `16.67 ms`

## 17. Known Limitations and Future Improvements

- **Ambiguous Slash-Delimited Dates:** ISO (`YYYY-MM-DD`) and Excel serial dates are unambiguous; ambiguous numeric strings like `03/04/2026` follow Pandas mixed parsing defaults. Future improvement: user-selectable date order (`DMY` vs `MDY`) per column.
- **In-Memory Session Store:** Sessions reset on server restart (deliberately avoiding heavy database infrastructure). Future improvement: optional SQLite/file-backed session persistence.
- **Groq Live API Verification:** Live Groq API refinement (`POST /api/sessions/{session_id}/refine-note`) was verified end-to-end against `qwen/qwen3.8-27b` configured in `.env`, returning `verification_passed: True` (all core counts and category figures preserved), alongside automated unit tests covering mocked errors and missing-key fallback.
- **Single-Sheet Processing per Run:** Multi-sheet workbooks allow switching sheets, processing one selected worksheet at a time.
