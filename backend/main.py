"""FastAPI backend application for SmartFlow Workflow Automation."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.config import FRONTEND_DIR, Settings
from backend.schemas import (
    ExceptionReviewUpdate,
    GroqRefineRequest,
    GroqRefineResponse,
    ProcessRequest,
    ProcessResponse,
    SpreadsheetInspection,
    StatusNoteState,
    StatusNoteUpdate,
)
from backend.services.excel_exporter import (
    ExportGenerationError,
    generate_processed_excel,
)
from backend.services.groq_service import (
    GroqRefinementError,
    refine_status_note_with_groq,
)
from backend.services.pdf_exporter import generate_pdf_report
from backend.services.pipeline import PipelineValidationError, run_processing_pipeline
from backend.services.reader import SpreadsheetReadError, read_and_inspect_spreadsheet
from backend.storage import SessionData, session_store

app = FastAPI(
    title=Settings.APP_NAME,
    version=Settings.APP_VERSION,
    description="Deterministic spreadsheet workflow automation, exception detection, and status-note generation.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _get_session_or_404(session_id: str) -> SessionData:
    session = session_store.get(session_id)
    if session is None:
        raise HTTPException(
            status_code=404,
            detail="Session not found or expired. Please re-upload your spreadsheet.",
        )
    return session


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "app": Settings.APP_NAME,
        "version": Settings.APP_VERSION,
        "groq_configured": Settings.is_groq_configured(),
        "groq_model": Settings.DEFAULT_GROQ_MODEL,
        "max_upload_mb": Settings.MAX_UPLOAD_SIZE_MB,
    }


@app.post("/api/upload", response_model=SpreadsheetInspection)
async def upload_spreadsheet(
    file: UploadFile = File(...),
    sheet_name: str | None = Query(default=None),
) -> SpreadsheetInspection:
    filename = file.filename or ""
    try:
        file_bytes = await file.read()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=400, detail="Unable to read the uploaded file stream."
        ) from exc

    session_id = session_store.new_id()
    try:
        df_raw, inspection, sheet_names, selected_sheet, file_format, elapsed_ms = (
            read_and_inspect_spreadsheet(
                session_id=session_id,
                filename=filename,
                file_bytes=file_bytes,
                sheet_name=sheet_name,
            )
        )
    except SpreadsheetReadError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    session = SessionData(
        session_id=session_id,
        filename=filename,
        file_format=file_format,
        file_bytes=file_bytes,
        sheet_names=sheet_names,
        selected_sheet=selected_sheet,
        df_raw=df_raw,
        inspection=inspection,
        file_reading_ms=elapsed_ms,
    )
    session_store.create(session)
    return inspection


@app.post("/api/sessions/{session_id}/sheet", response_model=SpreadsheetInspection)
def switch_excel_sheet(
    session_id: str,
    sheet_name: str = Query(..., min_length=1),
) -> SpreadsheetInspection:
    session = _get_session_or_404(session_id)
    if sheet_name not in session.sheet_names:
        raise HTTPException(
            status_code=400,
            detail=f"Worksheet '{sheet_name}' does not exist in '{session.filename}'.",
        )
    try:
        df_raw, inspection, sheet_names, selected_sheet, file_format, elapsed_ms = (
            read_and_inspect_spreadsheet(
                session_id=session.session_id,
                filename=session.filename,
                file_bytes=session.file_bytes,
                sheet_name=sheet_name,
            )
        )
    except SpreadsheetReadError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    session.df_raw = df_raw
    session.inspection = inspection
    session.sheet_names = sheet_names
    session.selected_sheet = selected_sheet
    session.file_format = file_format
    session.file_reading_ms = elapsed_ms
    # Reset downstream processed state since sheet changed
    session.summary = None
    session.flagged_records = []
    session.status_note = None
    return inspection


@app.post("/api/sessions/{session_id}/process", response_model=ProcessResponse)
def process_spreadsheet(session_id: str, req: ProcessRequest) -> ProcessResponse:
    session = _get_session_or_404(session_id)
    try:
        return run_processing_pipeline(session, req.mapping, req.rules)
    except PipelineValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/sessions/{session_id}/exceptions/{row_number}")
def update_exception_review(
    session_id: str,
    row_number: int,
    update: ExceptionReviewUpdate,
) -> dict[str, Any]:
    session = _get_session_or_404(session_id)
    if session.summary is None:
        raise HTTPException(status_code=400, detail="Session has not been processed yet.")

    target = next(
        (r for r in session.flagged_records if r.row_number == row_number), None
    )
    if target is None:
        raise HTTPException(
            status_code=404,
            detail=f"No flagged record found at spreadsheet row {row_number}.",
        )

    target.review_status = update.review_status
    target.reviewer_comment = update.reviewer_comment.strip()
    for exc_item in target.exceptions:
        exc_item.review_status = update.review_status
    session.review_state[row_number] = {
        "review_status": target.review_status,
        "reviewer_comment": target.reviewer_comment,
    }
    return {
        "row_number": row_number,
        "review_status": target.review_status,
        "reviewer_comment": target.reviewer_comment,
    }


@app.post("/api/sessions/{session_id}/refine-note", response_model=GroqRefineResponse)
def refine_status_note(
    session_id: str,
    req: GroqRefineRequest | None = None,
) -> GroqRefineResponse:
    session = _get_session_or_404(session_id)
    if session.summary is None or session.data_quality is None or session.status_note is None:
        raise HTTPException(
            status_code=400,
            detail="Process the spreadsheet before refining the status note.",
        )

    proc_date = session.rules.processing_date.isoformat() if session.rules else ""
    model_arg = req.model if req else None
    try:
        refined_text, model_used, passed, notes = refine_status_note_with_groq(
            filename=session.filename,
            processing_date=proc_date,
            summary=session.summary,
            data_quality=session.data_quality,
            deterministic_draft=session.status_note.original_draft,
            model=model_arg,
        )
    except GroqRefinementError as exc:
        return GroqRefineResponse(
            success=False,
            status_note=session.status_note,
            message=str(exc),
        )

    session.status_note.groq_refined_draft = refined_text
    session.status_note.groq_model_used = model_used
    session.status_note.groq_verification_passed = passed
    session.status_note.groq_verification_notes = notes
    if passed:
        session.status_note.active_draft_source = "groq"
        session.status_note.current_text = refined_text
        session.status_note.approval_status = "Draft"
        session.status_note.approved_at = None

    return GroqRefineResponse(
        success=True,
        status_note=session.status_note,
        message=(
            "Groq-refined draft generated and verified against summary figures."
            if passed
            else f"Groq-refined draft generated with verification warning: {notes} Deterministic draft remains active until you review."
        ),
    )


@app.post("/api/sessions/{session_id}/note", response_model=StatusNoteState)
def update_status_note(session_id: str, update: StatusNoteUpdate) -> StatusNoteState:
    session = _get_session_or_404(session_id)
    if session.status_note is None:
        raise HTTPException(
            status_code=400, detail="No status note exists for this session yet."
        )

    note = session.status_note
    if update.action == "save_edit":
        if update.content is None or not update.content.strip():
            raise HTTPException(
                status_code=400, detail="Status note content cannot be empty."
            )
        note.current_text = update.content.strip()
        note.active_draft_source = "manual"
        note.approval_status = "Draft"
        note.approved_at = None
    elif update.action == "accept_groq":
        if not note.groq_refined_draft:
            raise HTTPException(
                status_code=400, detail="No Groq-refined draft is available to accept."
            )
        note.current_text = note.groq_refined_draft
        note.active_draft_source = "groq"
        note.approval_status = "Accepted"
        note.approved_at = None
    elif update.action == "reject_groq":
        note.current_text = note.original_draft
        note.active_draft_source = "deterministic"
        note.approval_status = "Rejected"
        note.approved_at = None
    elif update.action == "reset_to_original":
        note.current_text = note.original_draft
        note.active_draft_source = "deterministic"
        note.approval_status = "Draft"
        note.approved_at = None
    elif update.action == "approve":
        if update.content is not None and update.content.strip():
            if update.content.strip() != note.current_text:
                note.active_draft_source = "manual"
            note.current_text = update.content.strip()
        if not note.current_text.strip():
            raise HTTPException(
                status_code=400, detail="Cannot approve an empty status note."
            )
        note.approval_status = "Approved"
        note.approved_at = datetime.now(timezone.utc).isoformat()

    return note


@app.get("/api/sessions/{session_id}/export/{export_type}")
def export_artifact(session_id: str, export_type: str) -> Response:
    session = _get_session_or_404(session_id)
    if session.summary is None or session.data_quality is None or session.status_note is None:
        raise HTTPException(
            status_code=400,
            detail="Please process the spreadsheet before exporting results.",
        )

    stem = Path(session.filename).stem or "smartflow_output"
    safe_stem = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in stem)

    if export_type == "excel":
        try:
            content = generate_processed_excel(session)
        except ExportGenerationError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="{safe_stem}_processed.xlsx"'
            },
        )

    if export_type == "pdf":
        try:
            content = generate_pdf_report(session)
        except ExportGenerationError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return Response(
            content=content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{safe_stem}_report.pdf"'
            },
        )

    if export_type == "status-note":
        note = session.status_note
        header = (
            f"File: {session.filename}\n"
            f"Processing Date: {session.rules.processing_date.isoformat() if session.rules else ''}\n"
            f"Approval Status: {note.approval_status}\n"
            f"Source: {note.active_draft_source}\n"
            + ("Approved At (UTC): " + note.approved_at + "\n" if note.approved_at else "")
            + "-" * 60
            + "\n\n"
        )
        return Response(
            content=(header + note.current_text + "\n").encode("utf-8"),
            media_type="text/plain; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{safe_stem}_status_note.txt"'
            },
        )

    if export_type == "summary-csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        s = session.summary
        dq = session.data_quality
        writer.writerow(["Section", "Metric", "Value"])
        writer.writerow(["Summary", "Filename", session.filename])
        writer.writerow(
            [
                "Summary",
                "Processing Date",
                session.rules.processing_date.isoformat() if session.rules else "",
            ]
        )
        writer.writerow(["Summary", "Overall Status", s.overall_status])
        writer.writerow(["Summary", "Total Records Processed", s.total_records])
        writer.writerow(["Summary", "Records Without Exceptions", s.records_without_exceptions])
        writer.writerow(["Summary", "Records With Exceptions (Affected)", s.records_with_exceptions])
        writer.writerow(["Summary", "Affected Record Rate (%)", s.affected_record_rate_pct])
        writer.writerow(["Summary", "Total Exception Instances", s.total_exception_instances])
        writer.writerow(["Summary", "Multi-Exception Records", s.multi_exception_records_count])
        for cat in s.category_breakdown:
            writer.writerow(
                [
                    "Category Breakdown",
                    cat.category,
                    f"Affected={cat.affected_record_count}; Instances={cat.instance_count}; %Records={cat.pct_of_total_records}%",
                ]
            )
        writer.writerow(["Data Quality", "Total Issues", dq.total_issues])
        writer.writerow(["Data Quality", "Normalisations Applied", dq.normalisation_count])
        for k, v in dq.issues_by_type.items():
            writer.writerow(["Data Quality Breakdown", k, v])

        return Response(
            content=buf.getvalue().encode("utf-8-sig"),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{safe_stem}_exception_summary.csv"'
            },
        )

    if export_type == "summary-json":
        payload = {
            "filename": session.filename,
            "processing_date": session.rules.processing_date.isoformat() if session.rules else "",
            "summary": session.summary.model_dump(),
            "data_quality": session.data_quality.model_dump(),
            "status_note": session.status_note.model_dump(),
            "timings": session.timings.model_dump() if session.timings else None,
        }
        return Response(
            content=json.dumps(payload, indent=2).encode("utf-8"),
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="{safe_stem}_exception_summary.json"'
            },
        )

    raise HTTPException(
        status_code=400,
        detail=f"Unsupported export type '{export_type}'. Use excel, pdf, status-note, summary-csv, or summary-json.",
    )


# Serve frontend static assets cleanly
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Frontend index.html not found.")
    return FileResponse(str(index_path))
