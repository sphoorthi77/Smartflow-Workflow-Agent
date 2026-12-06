"""Deterministic Python template-based status-note generator."""

from __future__ import annotations

import time

from backend.schemas import DataQualitySummary, ExceptionSummary, StatusNoteState

CATEGORY_FOLLOW_UPS: dict[str, str] = {
    "Overdue": "Prioritise overdue records for immediate owner follow-up and updated completion commitments.",
    "Due Shortly": "Send proactive reminders to owners of records due shortly to prevent SLA breaches.",
    "Incomplete": "Request missing mandatory details from record owners before further downstream processing.",
    "Duplicate": "Verify and reconcile duplicate reference entries to prevent double-counting or duplicate action.",
    "High Value": "Route high-value items for secondary managerial verification and sign-off.",
    "Invalid Status": "Standardise unrecognised status labels against approved workflow states.",
}


def generate_deterministic_status_note(
    filename: str,
    processing_date: str,
    summary: ExceptionSummary,
    data_quality: DataQualitySummary,
) -> tuple[StatusNoteState, float]:
    """Generate a concise, professionally worded status note purely from validated metrics."""
    t0 = time.perf_counter()

    total = summary.total_records
    affected = summary.records_with_exceptions
    clean = summary.records_without_exceptions
    instances = summary.total_exception_instances

    lines: list[str] = []

    if affected == 0:
        lines.append(
            f"Status Update — {filename} (Processed on {processing_date})"
        )
        lines.append("")
        lines.append(
            f"Overall Status: {summary.overall_status}. During processing of the uploaded spreadsheet "
            f"containing {total} record(s), 0 records were flagged with business exceptions "
            f"({clean} of {total} records passed all active checks)."
        )
        if data_quality.total_issues > 0:
            lines.append("")
            lines.append(
                f"Data-Quality Observations: {data_quality.total_issues} data-quality issue(s) were "
                f"logged for review ({_format_dq_breakdown(data_quality)}), and {data_quality.normalisation_count} "
                f"field normalisation(s) were applied safely without altering source values."
            )
        else:
            lines.append("")
            lines.append(
                "No data-quality anomalies or business exceptions require follow-up at this time."
            )
    else:
        lines.append(
            f"Status Update — {filename} (Processed on {processing_date})"
        )
        lines.append("")
        if instances > affected:
            lines.append(
                f"Overall Status: {summary.overall_status}. During processing of the uploaded spreadsheet "
                f"containing {total} record(s), {affected} record(s) ({summary.affected_record_rate_pct:.1f}%) "
                f"were identified as requiring attention, while {clean} record(s) passed without exceptions. "
                f"Across these {affected} affected record(s), {instances} total exception instance(s) were detected "
                f"({summary.multi_exception_records_count} record(s) carried multiple exceptions)."
            )
        else:
            lines.append(
                f"Overall Status: {summary.overall_status}. During processing of the uploaded spreadsheet "
                f"containing {total} record(s), {affected} record(s) ({summary.affected_record_rate_pct:.1f}%) "
                f"were identified as requiring attention, while {clean} record(s) passed without exceptions."
            )

        # Major exception categories
        cat_parts = [
            f"{c.affected_record_count} {c.category.lower()} "
            f"({c.pct_of_total_records:.1f}% of records)"
            for c in summary.category_breakdown
        ]
        if cat_parts:
            lines.append("")
            lines.append(
                f"Exception Breakdown: The identified exceptions comprise {_join_english(cat_parts)}."
            )
            top_cat = summary.category_breakdown[0]
            lines.append(
                f"Key Observation: {top_cat.category} represents the largest exception category "
                f"({top_cat.affected_record_count} affected record(s), {top_cat.instance_count} instance(s))."
            )

        # Data-quality summary
        if data_quality.total_issues > 0:
            lines.append("")
            lines.append(
                f"Data-Quality Observations: {data_quality.total_issues} data-quality issue(s) were recorded "
                f"({_format_dq_breakdown(data_quality)}), alongside {data_quality.normalisation_count} "
                f"non-destructive field normalisation(s)."
            )

        # Priority attention records
        if summary.priority_records:
            top_refs = summary.priority_records[:5]
            ref_summaries = [
                f"{r.reference_id} ({', '.join(r.categories)}; {r.max_severity})"
                for r in top_refs
            ]
            lines.append("")
            lines.append(
                f"Priority Attention: Immediate review is recommended for {', '.join(ref_summaries)}."
            )

        # Follow-up actions based strictly on detected categories
        actions = [
            CATEGORY_FOLLOW_UPS[c.category]
            for c in summary.category_breakdown
            if c.category in CATEGORY_FOLLOW_UPS
        ]
        if actions:
            lines.append("")
            lines.append("Recommended Follow-Up Actions:")
            for act in actions:
                lines.append(f"- {act}")

    draft = "\n".join(lines).strip()
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

    state = StatusNoteState(
        original_draft=draft,
        active_draft_source="deterministic",
        current_text=draft,
        approval_status="Draft",
    )
    return state, elapsed_ms


def _join_english(parts: list[str]) -> str:
    if len(parts) == 0:
        return ""
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return f"{parts[0]} and {parts[1]}"
    return ", ".join(parts[:-1]) + f", and {parts[-1]}"


def _format_dq_breakdown(dq: DataQualitySummary) -> str:
    if not dq.issues_by_type:
        return "none"
    parts = [f"{cnt} {k}" for k, cnt in sorted(dq.issues_by_type.items())]
    return ", ".join(parts)
