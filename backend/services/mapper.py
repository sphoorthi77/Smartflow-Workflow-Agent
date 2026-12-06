"""Heuristic column auto-detection and mapping validation."""

from __future__ import annotations

import re

from backend.config import BUSINESS_FIELDS
from backend.schemas import ColumnMapping, MappingSuggestion

FIELD_SYNONYMS: dict[str, list[str]] = {
    "reference_id": [
        "reference_id",
        "reference_number",
        "reference_no",
        "ref_id",
        "ref_no",
        "ref_number",
        "reference",
        "ref",
        "account_number",
        "account_no",
        "account_id",
        "account",
        "invoice_id",
        "invoice_number",
        "invoice_no",
        "invoice",
        "ticket_id",
        "ticket_no",
        "record_id",
        "order_id",
        "case_id",
        "id",
    ],
    "description": [
        "description",
        "desc",
        "item_description",
        "task_description",
        "summary",
        "title",
        "details",
        "notes",
        "particulars",
        "item",
        "subject",
        "task",
    ],
    "due_date": [
        "due_date",
        "duedate",
        "due",
        "deadline",
        "target_date",
        "expected_date",
        "payment_due",
        "payment_due_date",
        "due_on",
        "scheduled_date",
    ],
    "completion_date": [
        "completion_date",
        "completed_date",
        "date_completed",
        "closed_date",
        "resolved_date",
        "finish_date",
        "actual_date",
        "actual_completion",
        "paid_date",
    ],
    "status": [
        "status",
        "state",
        "stage",
        "workflow_status",
        "current_status",
        "record_status",
        "approval_status",
    ],
    "amount": [
        "amount",
        "total_amount",
        "invoice_amount",
        "value",
        "total",
        "cost",
        "price",
        "balance",
        "net_amount",
        "gross_amount",
        "budget",
        "fee",
    ],
    "owner": [
        "owner",
        "assigned_to",
        "assignee",
        "responsible",
        "responsible_person",
        "owner_name",
        "department",
        "team",
        "handler",
        "lead",
        "contact",
    ],
}


def _normalize_header(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return cleaned


def _score_match(header: str, business_field: str) -> tuple[int, str]:
    """Return (score, confidence) for matching a spreadsheet header to a business field."""
    norm = _normalize_header(header)
    if not norm:
        return 0, "none"

    synonyms = FIELD_SYNONYMS.get(business_field, [])
    for idx, syn in enumerate(synonyms):
        if norm == syn:
            # Earlier synonyms are stronger exact matches
            return 100 - min(idx, 20), "high"

    norm_tokens = set(norm.split("_"))
    for idx, syn in enumerate(synonyms):
        syn_tokens = set(syn.split("_"))
        if syn_tokens.issubset(norm_tokens) and len(syn_tokens) >= 2:
            return 75 - min(idx, 15), "high"
        if syn in norm and len(syn) >= 4:
            # Avoid matching "date" alone to "due_date" or "completion_date"
            return 60 - min(idx, 15), "medium"

    return 0, "none"


def suggest_column_mappings(columns: list[str]) -> list[MappingSuggestion]:
    """Automatically suggest non-overlapping column mappings without guessing wildly."""
    candidates: list[tuple[int, str, str, str]] = []
    for field in BUSINESS_FIELDS:
        for col in columns:
            score, conf = _score_match(col, field)
            if score >= 50:
                candidates.append((score, conf, field, col))

    # Highest score first; each column and each business field assigned at most once
    candidates.sort(key=lambda item: item[0], reverse=True)
    assigned_fields: dict[str, tuple[str, str]] = {}
    used_columns: set[str] = set()

    for _score, conf, field, col in candidates:
        if field in assigned_fields or col in used_columns:
            continue
        assigned_fields[field] = (col, conf)
        used_columns.add(col)

    suggestions: list[MappingSuggestion] = []
    for field, meta in BUSINESS_FIELDS.items():
        col, conf = assigned_fields.get(field, (None, "none"))
        suggestions.append(
            MappingSuggestion(
                business_field=field,
                label=meta["label"],
                description=meta["description"],
                suggested_column=col,
                confidence=conf,  # type: ignore[arg-type]
            )
        )
    return suggestions


def validate_mapping_against_columns(
    mapping: ColumnMapping, available_columns: list[str]
) -> list[str]:
    """Return error messages if any mapped column does not exist or is duplicated."""
    errors: list[str] = []
    available_set = set(available_columns)
    seen_cols: dict[str, str] = {}

    for field, col in mapping.as_dict().items():
        if col is None or col == "":
            continue
        if col not in available_set:
            errors.append(
                f"Mapped column '{col}' for '{BUSINESS_FIELDS[field]['label']}' does not exist in the uploaded spreadsheet."
            )
        elif col in seen_cols:
            errors.append(
                f"Column '{col}' cannot be mapped to both '{BUSINESS_FIELDS[seen_cols[col]]['label']}' and '{BUSINESS_FIELDS[field]['label']}'."
            )
        else:
            seen_cols[col] = field

    return errors
