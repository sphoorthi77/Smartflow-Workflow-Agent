"""End-to-end deterministic workflow processing pipeline."""

from __future__ import annotations

import time

from backend.config import Settings
from backend.schemas import (
    ColumnMapping,
    ProcessResponse,
    ProcessingStageStatus,
    ProcessingTimings,
    RuleConfiguration,
)
from backend.services.analyzer import compute_exception_summary
from backend.services.mapper import validate_mapping_against_columns
from backend.services.rules import detect_exceptions
from backend.services.status_note import generate_deterministic_status_note
from backend.services.validator import validate_and_normalise
from backend.storage import SessionData


class PipelineValidationError(Exception):
    """Raised when mapping or configuration cannot be processed."""


def run_processing_pipeline(
    session: SessionData,
    mapping: ColumnMapping,
    rules: RuleConfiguration,
) -> ProcessResponse:
    """Execute validation -> exception detection -> analysis -> deterministic status note."""
    t_pipeline_start = time.perf_counter()

    mapping_errors = validate_mapping_against_columns(
        mapping, list(session.df_raw.columns)
    )
    if mapping_errors:
        raise PipelineValidationError(" ".join(mapping_errors))

    # Stage: Validation & Cleaning
    df_clean, dq_summary, row_dq_map, validation_ms = validate_and_normalise(
        session.df_raw, mapping, rules
    )

    # Stage: Exception Detection
    (
        applicability,
        all_instances,
        flagged_records,
        row_exceptions_map,
        detection_ms,
    ) = detect_exceptions(
        df_raw=session.df_raw,
        df_clean=df_clean,
        mapping=mapping,
        rules=rules,
        row_dq_map=row_dq_map,
    )

    # Stage: Summary & Analytics
    summary, summary_ms = compute_exception_summary(
        total_records=len(session.df_raw),
        all_instances=all_instances,
        flagged_records=flagged_records,
    )

    # Stage: Status Note Generation
    status_note, note_ms = generate_deterministic_status_note(
        filename=session.filename,
        processing_date=rules.processing_date.isoformat(),
        summary=summary,
        data_quality=dq_summary,
    )

    total_ms = round(
        session.file_reading_ms + (time.perf_counter() - t_pipeline_start) * 1000, 2
    )

    timings = ProcessingTimings(
        file_reading_ms=session.file_reading_ms,
        data_validation_ms=validation_ms,
        exception_detection_ms=detection_ms,
        summary_generation_ms=summary_ms,
        status_note_generation_ms=note_ms,
        total_processing_ms=total_ms,
    )

    stages = [
        ProcessingStageStatus(
            stage="uploaded",
            label="File uploaded",
            completed=True,
            detail=f"{session.filename} ({session.file_format})",
        ),
        ProcessingStageStatus(
            stage="inspected",
            label="Spreadsheet inspected",
            completed=True,
            duration_ms=session.file_reading_ms,
            detail=f"{len(session.df_raw)} records, {len(session.df_raw.columns)} columns",
        ),
        ProcessingStageStatus(
            stage="mapped",
            label="Column mapping completed",
            completed=True,
            detail=f"{sum(1 for v in mapping.as_dict().values() if v)} business fields mapped",
        ),
        ProcessingStageStatus(
            stage="validated",
            label="Data validation completed",
            completed=True,
            duration_ms=validation_ms,
            detail=f"{dq_summary.total_issues} DQ issues, {dq_summary.normalisation_count} normalisations",
        ),
        ProcessingStageStatus(
            stage="rules_applied",
            label="Exception rules applied",
            completed=True,
            duration_ms=detection_ms,
            detail=f"{summary.total_exception_instances} exception instances across {summary.records_with_exceptions} records",
        ),
        ProcessingStageStatus(
            stage="summary_generated",
            label="Exception summary generated",
            completed=True,
            duration_ms=summary_ms,
            detail=f"Overall status: {summary.overall_status}",
        ),
        ProcessingStageStatus(
            stage="note_prepared",
            label="Status note prepared",
            completed=True,
            duration_ms=note_ms,
            detail="Deterministic Python draft ready for review",
        ),
    ]

    # Persist into session
    session.mapping = mapping
    session.rules = rules
    session.rule_applicability = applicability
    session.df_clean = df_clean
    session.data_quality = dq_summary
    session.summary = summary
    session.flagged_records = flagged_records
    session.row_exceptions_map = row_exceptions_map
    session.row_dq_map = row_dq_map
    session.review_state = {
        rec.row_number: {
            "review_status": rec.review_status,
            "reviewer_comment": rec.reviewer_comment,
        }
        for rec in flagged_records
    }
    session.stages = stages
    session.timings = timings
    session.status_note = status_note

    return ProcessResponse(
        session_id=session.session_id,
        filename=session.filename,
        processing_date=rules.processing_date.isoformat(),
        mapping=mapping,
        rule_applicability=applicability,
        stages=stages,
        timings=timings,
        data_quality=dq_summary,
        summary=summary,
        flagged_records=flagged_records,
        status_note=status_note,
        groq_configured=Settings.is_groq_configured(),
        groq_model=Settings.DEFAULT_GROQ_MODEL,
    )
