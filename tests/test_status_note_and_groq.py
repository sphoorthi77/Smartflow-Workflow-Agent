"""Tests for deterministic status-note generation and optional Groq refinement."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from backend.config import Settings
from backend.schemas import ColumnMapping, RuleConfiguration
from backend.services.analyzer import compute_exception_summary
from backend.services.groq_service import (
    GroqRefinementError,
    refine_status_note_with_groq,
    verify_refined_note_consistency,
)
from backend.services.rules import detect_exceptions
from backend.services.status_note import generate_deterministic_status_note
from backend.services.validator import validate_and_normalise


def _build_sample_summary(has_exceptions: bool = True):
    mapping = ColumnMapping(
        reference_id="Ref",
        description="Desc",
        due_date="Due",
        status="Status",
        amount="Amount",
    )
    rules = RuleConfiguration(processing_date=date(2026, 12, 6))
    if has_exceptions:
        df_raw = pd.DataFrame(
            [
                {"Ref": "R1", "Desc": "Item 1", "Due": "2026-11-01", "Status": "Pending", "Amount": "15000"},
                {"Ref": "R2", "Desc": "Item 2", "Due": "2026-12-20", "Status": "Completed", "Amount": "500"},
            ]
        )
    else:
        df_raw = pd.DataFrame(
            [
                {"Ref": "R1", "Desc": "Item 1", "Due": "2026-12-20", "Status": "Completed", "Amount": "500"},
            ]
        )
    df_clean, dq, row_dq, _ = validate_and_normalise(df_raw, mapping, rules)
    _, inst, flagged, _, _ = detect_exceptions(df_raw, df_clean, mapping, rules, row_dq)
    summary, _ = compute_exception_summary(len(df_raw), inst, flagged)
    return summary, dq


def test_deterministic_status_note_with_and_without_exceptions() -> None:
    summary, dq = _build_sample_summary(has_exceptions=True)
    note, ms = generate_deterministic_status_note("ops.xlsx", "2026-12-06", summary, dq)
    assert ms >= 0
    assert "2 record(s)" in note.original_draft
    assert "1 record(s) (50.0%)" in note.original_draft
    assert "2 total exception instance(s)" in note.original_draft
    assert "Overdue" in note.original_draft
    assert "High Value" in note.original_draft
    assert "R1" in note.original_draft

    summary_clean, dq_clean = _build_sample_summary(has_exceptions=False)
    note_clean, _ = generate_deterministic_status_note("clean.csv", "2026-12-06", summary_clean, dq_clean)
    assert "0 records were flagged" in note_clean.original_draft
    assert "Clear" in note_clean.original_draft


def test_groq_missing_key_raises_safe_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    summary, dq = _build_sample_summary(has_exceptions=True)
    note, _ = generate_deterministic_status_note("ops.xlsx", "2026-12-06", summary, dq)

    with pytest.raises(GroqRefinementError, match="not configured"):
        refine_status_note_with_groq(
            "ops.xlsx", "2026-12-06", summary, dq, note.original_draft
        )


def test_groq_refinement_and_consistency_guardrail(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-dummy-key-never-used-externally")
    summary, dq = _build_sample_summary(has_exceptions=True)
    note, _ = generate_deterministic_status_note("ops.xlsx", "2026-12-06", summary, dq)

    # Case 1: Accurate Groq wording preserves 2 records, 1 affected, 2 instances, 1 overdue, 1 high value
    good_resp = MagicMock()
    good_resp.choices = [
        MagicMock(
            message=MagicMock(
                content=(
                    "During review of ops.xlsx (2 record(s)), 1 record(s) (R1) triggered 2 exception instances: "
                    "1 Overdue and 1 High Value item. Immediate follow-up is recommended."
                )
            )
        )
    ]
    with patch("backend.services.groq_service.Groq") as mock_groq_cls:
        mock_groq_cls.return_value.chat.completions.create.return_value = good_resp
        text, model_used, passed, ver_notes = refine_status_note_with_groq(
            "ops.xlsx", "2026-12-06", summary, dq, note.original_draft
        )
        assert passed is True
        assert model_used == Settings.DEFAULT_GROQ_MODEL
        assert "Verified" in ver_notes

    # Case 2: Altered numbers caught by guardrail
    passed_bad, msg_bad = verify_refined_note_consistency(
        "During review of 99 records, 50 were overdue.", summary
    )
    assert passed_bad is False
    assert "omitted or altered" in msg_bad
