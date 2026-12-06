# SmartFlow — System Architecture

## 1. Architectural Overview

SmartFlow is a deterministic, modular Python + FastAPI workflow automation platform designed for operational spreadsheet auditing, business-rule exception detection, and business status-note generation.

```
+-------------------------------------------------------------------------+
|                        Frontend (HTML / CSS / JS)                       |
|  Upload & Sheet Select | Preview | Column Mapper | Rule Configurator    |
|  Pipeline Tracker | KPI Dashboard | Exception Explorer | Note Workspace |
+------------------------------------+------------------------------------+
                                     | REST (HTTP + JSON / Multipart)
                                     v
+-------------------------------------------------------------------------+
|                       FastAPI Backend (backend/main.py)                 |
|  /api/upload   /api/sessions/{id}/process   /api/sessions/{id}/note     |
|  /api/sessions/{id}/refine-note   /api/sessions/{id}/export/{type}      |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|                 Processing Pipeline (backend/services/pipeline.py)      |
|                                                                         |
|  1. Ingestion & Inspection (reader.py)                                  |
|     - Reads .xlsx (OpenPyXL), .xls (xlrd), .csv (UTF-8/CP1252/Sniffer)  |
|     - Profiles dtypes, missing counts, exact duplicate rows, samples    |
|                                                                         |
|  2. Column Mapping (mapper.py)                                          |
|     - Heuristic bipartite synonym matching -> user review & override    |
|                                                                         |
|  3. Validation & Cleaning (validator.py)                                |
|     - Preserves df_raw untouched                                        |
|     - Normalises whitespace, dates (ISO), currency, status casing       |
|     - Logs Data-Quality Issues separately from Business Exceptions      |
|                                                                         |
|  4. Exception Detection Engine (rules.py)                               |
|     - Checks rule applicability against mapped fields                   |
|     - Evaluates all enabled rules per record (multi-exception support)  |
|     - Deterministic, vectorised Pandas masks                            |
|                                                                         |
|  5. Exception Analysis (analyzer.py)                                    |
|     - Distinct affected records vs. total exception instances           |
|     - Exact denominators for category & severity breakdowns             |
|                                                                         |
|  6. Status-Note Generation (status_note.py + groq_service.py)           |
|     - Deterministic Python template generator (primary, always works)   |
|     - Optional Groq SDK refinement + numeric consistency guardrail      |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|                 Export & Reporting Services                             |
|  excel_exporter.py (OpenPyXL)  |  pdf_exporter.py (ReportLab)  | .csv/.txt |
+-------------------------------------------------------------------------+
```

## 2. Design Principles

1. **Deterministic Core:** All data validation, rule evaluation, counts, and percentages are executed strictly in Python and Pandas. No LLM is ever used to compute metrics or flag records.
2. **Non-Destructive Processing:** Uploaded spreadsheets (`df_raw`) are preserved verbatim. Normalised columns live in `df_clean`, and every transformation is recorded in a `NormalisationEntry` audit trail.
3. **Data Quality vs. Business Exceptions:** Unparseable dates (`2026-13-45`) or text in numeric fields (`TBD`) are flagged as Data-Quality Issues without fabricating values or silently dropping rows, while rule violations (Overdue, High Value, Duplicate, etc.) are flagged as Business Exceptions.
4. **Multi-Exception Retention:** Rule evaluation does not short-circuit on the first match; a single record can accumulate multiple independent `ExceptionInstance` flags.
5. **Safe Optional AI:** Groq refinement operates solely on validated summary JSON and the deterministic draft, followed by a programmatic consistency check verifying that core counts and category figures remain unchanged.
