# SmartFlow: Workflow Automation Platform

**Spreadsheet Processing · Exception Detection · Status Note Generation**

A web application that reads an Excel or CSV spreadsheet, detects exceptions with fixed business rules, summarises the results and writes an editable status note, with human review before export.

Demo Video Link: https://drive.google.com/drive/folders/1DPSJghStMQc-iTXs6taKmEPCIMwiL9fg?usp=sharing

---

## Table of Contents
1. [Problem Statement](#1-problem-statement)
2. [Objectives](#2-objectives)
3. [Key Features](#3-key-features)
4. [Architecture](#4-architecture)
5. [Processing Pipeline in Detail](#5-processing-pipeline-in-detail)
6. [Column Mapping](#6-column-mapping)
7. [Validation and Data Quality](#7-validation-and-data-quality)
8. [Exception Rules](#8-exception-rules)
9. [Status Note Generation](#9-status-note-generation)
10. [Human Review and Approval](#10-human-review-and-approval)
11. [Technology Stack](#11-technology-stack)
12. [Project Structure](#12-project-structure)
13. [Installation and Setup](#13-installation-and-setup)
14. [Environment Variables (.env)](#14-environment-variables-env)
15. [Running the Application](#15-running-the-application)
16. [Using the Web Interface](#16-using-the-web-interface)
17. [API Reference](#17-api-reference)
18. [Exports](#18-exports)
19. [Screenshots](#19-screenshots)
20. [Testing and Evaluation](#20-testing-and-evaluation)
21. [Responsible Use](#21-responsible-use)
22. [Troubleshooting](#22-troubleshooting)
23. [Limitations and Future Improvements](#23-limitations-and-future-improvements)

---

## 1. Problem Statement
Operations teams track invoices, tasks and compliance items in Excel and CSV files. Checking them by hand for overdue items, missing fields, duplicate references, invalid statuses and high-value items, then writing a management update, is slow, repetitive and prone to counting mistakes, especially when every file names its columns differently.

## 2. Objectives
- Read real `.xlsx`, `.xls` and `.csv` files with any column naming
- Detect exceptions with transparent, configurable rules
- Calculate every count and percentage exactly in Python
- Generate a clear status note and let a person edit and approve it
- Export formatted Excel and PDF reports
- Use an AI model only as an optional wording helper, never to compute numbers

## 3. Key Features
| Feature | Description |
|---|---|
| Multi-format upload | `.xlsx`, `.xls`, `.csv` up to 25 MB (configurable) |
| Inspection | Column types, missing values, exact duplicate rows and sample records |
| Sheet selection | Choose which sheet of a multi-sheet workbook to process |
| Flexible column mapping | Auto-suggested mapping for 7 business fields with full manual override and partial mapping |
| Non-destructive cleaning | The original data is preserved; cleaning happens on a copy and is logged |
| Six exception rules | Overdue, Due Shortly, Incomplete, Duplicate, High Value, Invalid Status |
| Configurable rules | Enable or disable rules and set thresholds, windows, status lists and key fields |
| Stacked exceptions | One record can carry several exceptions; no rule short-circuits another |
| Exact summaries | Affected records versus total exception instances, category and severity breakdowns |
| Status note | Deterministic Python note, optional Groq refinement, numeric consistency guardrail |
| Review workflow | Per-record decisions and comments; edit and approve the note |
| Exports | Processed Excel with flags, exception summary, status note, PDF report |
| Pipeline tracker | A 7-stage progress tracker in the interface |

## 4. Architecture

```
+-------------------------------------------------------------------------+
|                        Frontend (HTML / CSS / JS)                       |
|  Upload | Preview | Column Mapper | Rule Configurator | Pipeline Tracker  |
|  KPI Dashboard | Exception Explorer | Status Note Workspace | Exports    |
+------------------------------------+------------------------------------+
                                     | REST (HTTP + JSON / multipart)
                                     v
+-------------------------------------------------------------------------+
|                      FastAPI Backend (backend/main.py)                  |
+------------------------------------+------------------------------------+
                                     v
+-------------------------------------------------------------------------+
|                 Processing Pipeline (backend/services)                  |
|  1 Ingestion and inspection  reader.py                                  |
|  2 Column mapping            mapper.py                                  |
|  3 Validation and cleaning   validator.py                               |
|  4 Exception detection       rules.py                                   |
|  5 Analysis and summary      analyzer.py                                |
|  6 Status note               status_note.py + groq_service.py (optional)|
+------------------------------------+------------------------------------+
                                     v
+-------------------------------------------------------------------------+
|        Exports: excel_exporter.py (OpenPyXL) | pdf_exporter.py (ReportLab)|
+-------------------------------------------------------------------------+
```

**Design principles**
| Principle | Meaning |
|---|---|
| Deterministic core | Validation, rules, counts and percentages are all Python and Pandas. No AI model decides what is flagged. |
| Non-destructive | The raw DataFrame is never modified; every change is logged |
| No short-circuiting | Every enabled rule is evaluated for every record |
| Optional AI | The whole workflow works offline; Groq only polishes wording and is checked against real counts |
| Human in the loop | A person reviews exceptions and approves the final note |

## 5. Processing Pipeline in Detail
| Stage | What happens | Module |
|---|---|---|
| 1. File uploaded | File type and size are checked, the file is stored in the session | `main.py` |
| 2. Spreadsheet inspected | Filename, format, dimensions, sheets, inferred types, missing counts, duplicate rows and sample records | `reader.py` |
| 3. Column mapping completed | Suggested mapping is reviewed and optionally changed | `mapper.py` |
| 4. Data validation completed | Trim whitespace, parse dates, clean amounts, standardise status, log issues and changes | `validator.py` |
| 5. Exception rules applied | All enabled and applicable rules run on every record | `rules.py` |
| 6. Exception summary generated | Totals, percentages, categories, severities, data-quality summary | `analyzer.py` |
| 7. Status note prepared | Python draft, optional Groq refinement | `status_note.py`, `groq_service.py` |

## 6. Column Mapping
SmartFlow does not assume fixed column names. It scores each column against synonyms and suggests a mapping to seven business fields. You can change any suggestion or leave fields unmapped; rules that need an unmapped field are marked unavailable.

| Business field | Meaning |
|---|---|
| `reference_id` | Unique record, invoice, ticket or account identifier |
| `description` | Short summary of the record or task |
| `due_date` | Target completion or payment due date |
| `completion_date` | Actual date the item was closed |
| `status` | Current workflow state (for example Pending, In Progress, Completed) |
| `amount` | Monetary or numerical value |
| `owner` | Assigned person, team or department |

## 7. Validation and Data Quality
The raw data is kept untouched and a cleaned copy is produced. Every transformation is written to an audit trail.

| Cleaning step | Example |
|---|---|
| Trim whitespace | `" 2026-11-28 "` becomes `2026-11-28` |
| Normalise dates to ISO | Excel serial dates and mixed formats become `YYYY-MM-DD` |
| Clean amounts | `"$1,200.00"` becomes `1200.00` |
| Standardise status | `in_progress` becomes `In Progress` |

Problems are logged as **data-quality issues** instead of being fixed by guessing:
| Issue | Handling |
|---|---|
| Unparseable date (for example `2026-13-45`) | Logged, not flagged as an exception |
| Invalid number (for example `TBD`) | Logged |
| Missing mandatory value | Logged |
| Duplicate reference | Logged and flagged; rows are never deleted |
| Status-completion mismatch | Logged |

## 8. Exception Rules
| Rule | Triggers when | Defaults |
|---|---|---|
| Overdue | Status is a pending status and due date is before the processing date. Severity is Critical if more than 30 days late, otherwise High. | Pending statuses: Pending, Open, In Progress, Overdue, On Hold |
| Due Shortly | Pending status and due date within the window from the processing date | Window: 7 days; statuses: Pending, Open, In Progress, On Hold |
| Incomplete | A selected mandatory field is blank | reference_id, description, due_date, status |
| Duplicate | A single or composite key appears more than once (blank keys ignored) | Key: reference_id |
| High Value | Valid numeric amount is strictly greater than the threshold | Threshold: 10,000 |
| Invalid Status | A non-blank status is outside the accepted list | Pending, Open, In Progress, Completed, Closed, Cancelled, On Hold |

The **processing date** is configurable, which makes results reproducible.

## 9. Status Note Generation
1. **Python draft (always available):** composed from the validated summary. It separates *affected records* from *total exception instances*, lists priority records and suggests follow-up actions per category.
2. **Optional Groq refinement:** sends only the validated summary figures and the Python draft to Groq to improve clarity and tone.
3. **Consistency guardrail:** after refinement, `verify_refined_note_consistency()` confirms the record and category counts were not changed. If the check fails, the Python draft is kept.
4. **Human edit and approval:** compare the two drafts, accept or reject the AI wording, edit freely and approve.

## 10. Human Review and Approval
| Review step | Options |
|---|---|
| Per-record decision | Pending Review, Approved, Resolved, Escalated, Dismissed, with a comment |
| Status note drafts | Compare Python draft and Groq draft; accept or reject the Groq wording; reset to the Python draft |
| Final note | Edit and click **Approve Final Status Note** before export |

## 11. Technology Stack
| Layer | Technology |
|---|---|
| Language | Python 3.13 |
| Backend | FastAPI, Uvicorn, python-multipart |
| Data | Pandas, OpenPyXL (`.xlsx`), xlrd (`.xls`) |
| Reports | OpenPyXL (Excel), ReportLab (PDF) |
| AI (optional) | Groq Python SDK |
| Frontend | HTML, CSS, vanilla JavaScript |
| Testing | Pytest, HTTPX |

## 12. Project Structure
```
smartflow/
├── backend/
│   ├── main.py                 FastAPI app and endpoints
│   ├── config.py               Settings and business-field definitions
│   ├── schemas.py              Pydantic models and default rule settings
│   ├── storage.py              Thread-safe in-memory session store
│   └── services/
│       ├── reader.py           Read and inspect spreadsheets
│       ├── mapper.py           Column mapping suggestions
│       ├── validator.py        Cleaning, normalisation, data-quality log
│       ├── rules.py            Exception rule engine
│       ├── analyzer.py         Summaries and breakdowns
│       ├── status_note.py      Deterministic status-note generator
│       ├── groq_service.py     Optional refinement and consistency check
│       ├── excel_exporter.py   Formatted Excel output
│       ├── pdf_exporter.py     PDF report output
│       └── pipeline.py         Orchestration
├── frontend/                   index.html, css/styles.css, js/app.js
├── evaluation/
│   ├── evaluation_dataset.csv  30-case evaluation data
│   ├── sample_operations.xlsx  Sample spreadsheet for demos
│   └── EVALUATION_REPORT.md    Full expected-versus-actual table
├── tests/                      Pytest suites
├── ARCHITECTURE.md
├── PORTFOLIO_REPORT.md
├── DEMO_SCRIPT.md
├── requirements.txt
├── run.py                      Local server entry point
└── .env                        Your local secrets (never committed)
```

## 13. Installation and Setup
**Requirements:** Python 3.13 (3.11 or newer should also work). A Groq API key is optional.

```bash
git clone <your-repo-url>
cd smartflow

python -m venv .venv
# Windows (PowerShell):  .\.venv\Scripts\Activate.ps1
# macOS / Linux:         source .venv/bin/activate

pip install -r requirements.txt
```

## 14. Environment Variables (.env)
All variables are optional. SmartFlow works fully without a Groq key; only the **Refine with Groq** button needs one. **Never commit `.env`.**

| Variable | Required | Default | Description |
|---|---|---|---|
| `GROQ_API_KEY` | No | none | Enables optional status-note wording refinement. The key is never returned by the API. |
| `GROQ_MODEL` | No | `llama-3.3-70b-versatile` | Groq model for refinement. Use any model active on your Groq account. |
| `GROQ_TIMEOUT_SECONDS` | No | `25.0` | How long to wait for Groq before falling back to the Python draft |
| `MAX_UPLOAD_SIZE_MB` | No | `25` | Largest accepted upload |

### Example `.env`
```env
# ---------------------------------------------------------
# SmartFlow - environment configuration
# Copy this block into a file named .env in the project root.
# NEVER commit this file to Git.
# ---------------------------------------------------------

# Optional: enables Groq wording refinement for the status note.
# Leave it empty to run fully offline with the Python-generated note.
GROQ_API_KEY=your_groq_api_key_here

# Optional: choose a model that is active on your Groq account.
GROQ_MODEL=llama-3.3-70b-versatile

# Optional: seconds to wait for Groq before using the Python draft.
GROQ_TIMEOUT_SECONDS=25

# Optional: maximum upload size in megabytes.
MAX_UPLOAD_SIZE_MB=25
```

### Keeping secrets out of Git
```gitignore
.env
.venv/
__pycache__/
.pytest_cache/
```

## 15. Running the Application
```bash
python run.py
```
Open **http://127.0.0.1:8000**. Interactive API docs are at http://127.0.0.1:8000/docs. Use `evaluation/sample_operations.xlsx` for a quick demo.

## 16. Using the Web Interface
1. **Upload** an Excel or CSV file by dragging it in or browsing.
2. **Inspect** column types, missing values, duplicates and sample rows.
3. **Map columns.** Check the suggested mapping and change anything that is wrong.
4. **Configure rules.** Set the processing date, due-shortly window, high-value threshold, mandatory fields, duplicate key and accepted statuses.
5. Click **Run Processing** and watch the 7-stage tracker.
6. **Review the dashboard:** KPIs, category and severity breakdowns, data-quality issues and normalisations.
7. **Open the Exception Explorer.** Search records, open a record to see every exception reason and set a review decision with a comment.
8. **Edit the status note** in the Status-Note Workspace, optionally refine it with Groq, then approve it.
9. **Export** from the Export Centre.

## 17. API Reference
| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | App status and whether Groq is configured |
| POST | `/api/upload` | Upload a file and get its inspection |
| POST | `/api/sessions/{session_id}/sheet` | Switch to another sheet |
| POST | `/api/sessions/{session_id}/process` | Run mapping, validation, rules, summary and note |
| PATCH | `/api/sessions/{session_id}/exceptions/{row_number}` | Save a review decision and comment |
| POST | `/api/sessions/{session_id}/refine-note` | Optional Groq refinement with consistency check |
| POST | `/api/sessions/{session_id}/note` | Save edits or approve the status note |
| GET | `/api/sessions/{session_id}/export/{export_type}` | Download an export |

## 18. Exports
| `export_type` | File |
|---|---|
| `excel` | Processed workbook with exception flags |
| `pdf` | PDF report (summary and status note) |
| `status-note` | Status note as text |
| `summary-csv` | Exception summary as CSV |
| `summary-json` | Exception summary as JSON |

## 19. Screenshots
| | |
|---|---|
| ![Upload](docs/screenshots/upload.png) | ![Inspection](docs/screenshots/inspection.png) |
| Upload and pipeline tracker | Spreadsheet inspection |
| ![Mapping](docs/screenshots/mapping.png) | ![Dashboard](docs/screenshots/dashboard.png) |
| Column mapping and rules | Exception dashboard |
| ![Explorer](docs/screenshots/explorer.png) | ![Note](docs/screenshots/status-note.png) |
| Exception Explorer | Status-note workspace |
| ![Export](docs/screenshots/export.png) | |
| Export Centre | |

## 20. Testing and Evaluation
### Automated tests
```bash
python -m pytest -v
```
13 pytest tests pass, covering reader and mapper, validator, rules and analyzer, status note and Groq guardrail, exports, API end-to-end and the evaluation suite.

### My 30-case evaluation
I wrote 26 spreadsheet records and 4 error-handling cases, with the expected result decided in advance using processing date 2026-12-06 and a 7-day window. I also tested boundaries: amount equal to the threshold, due date equal to today, due in exactly 7 days and due in 8 days.

| Measure | Result |
|---|---|
| Cases passed | **30 / 30 (100%)** |
| Missed exceptions | 0 |
| Incorrectly flagged records | 0 |
| Records processed | 26 |
| Records with exceptions | 18 (69.23%) |
| Clean records | 8 |
| Total exception instances | 21 (2 records carry multiple exceptions) |
| Data-quality issues | 10 (1 invalid date, 1 invalid number, 4 duplicate references, 4 missing mandatory values) |
| Normalisations | 3 |
| End-to-end processing time | about 16.7 ms |

**Test matrix by type**
| Cases | What they test | Result |
|---|---|---|
| TC-01 to TC-05, TC-18 | Clean records that must not be flagged | All correct |
| TC-06 to TC-09 | Overdue, including a padded date, a `$` amount and a status variant | All correct |
| TC-10 to TC-12 | Due Shortly boundaries (today and day 7) | All correct |
| TC-13 to TC-15 | Incomplete records | All correct |
| TC-16, TC-17 | Duplicate references | All correct |
| TC-19, TC-20 | High Value, including the just-above-threshold case | All correct |
| TC-21, TC-22 | Invalid status | All correct |
| TC-23, TC-24 | Corrupted date and `TBD` amount (logged as data-quality issues, not flagged) | All correct |
| TC-25, TC-26 | Multiple exceptions on one record | All correct |
| TC-27 to TC-30 | Empty file, unsupported `.docx`, corrupted `.xlsx`, header-only CSV | Each returns a clear error, no crash |

The full table is in `evaluation/EVALUATION_REPORT.md`.

## 21. Responsible Use
| Area | What the project does |
|---|---|
| Data sent to AI | Only validated summary figures and the draft note go to the optional Groq step, never the spreadsheet rows |
| AI is optional | Everything, including the status note, works offline |
| Numbers | Every count and percentage comes from Pandas; refined text is checked against the real counts |
| Data integrity | The original data is preserved and every change is logged |
| Human approval | A person reviews exceptions and approves the final note before export |
| Test data | Demo and test files contain invented records |
| Secrets | The API key is in `.env`, excluded from Git, and never returned by the API |
| Storage | Uploaded files live in server memory only and are cleared on restart |

## 22. Troubleshooting
| Problem | Likely cause and fix |
|---|---|
| "Unsupported file format" | Only `.xlsx`, `.xls` and `.csv` are accepted |
| "File is empty" or "zero data records" | The file has no rows, or only headers |
| A rule is greyed out | The columns it needs are not mapped; map them first |
| Groq refinement fails or times out | Check `GROQ_API_KEY`, `GROQ_MODEL` and your connection; the Python draft remains available |
| Dates look wrong | Slash dates such as 03/04/2026 are read month-first; use ISO dates or real Excel dates |
| Everything disappeared | Sessions are in memory and clear when the server restarts |

## 23. Limitations and Future Improvements
- Ambiguous slash dates rely on month-first parsing; a per-column DMY/MDY selector would fix this
- Sessions are in memory only; SQLite persistence would allow a multi-day audit history
- One sheet of a multi-sheet workbook is processed at a time
- My evaluation set is small and was written by me, so it shows the rules behave as designed, not that every real file will be handled perfectly
- Future work: scheduled runs, email delivery of the status note and user accounts
