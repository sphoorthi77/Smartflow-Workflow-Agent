"""Optional Groq API integration for status-note language refinement."""

from __future__ import annotations

import json
import re
from typing import Any

from groq import APIConnectionError, APIError, APITimeoutError, Groq, RateLimitError

from backend.config import Settings
from backend.schemas import DataQualitySummary, ExceptionSummary


class GroqRefinementError(Exception):
    """Safe, user-facing error raised when Groq refinement cannot be completed."""


def _build_validated_payload(
    filename: str,
    processing_date: str,
    summary: ExceptionSummary,
    data_quality: DataQualitySummary,
    deterministic_draft: str,
) -> dict[str, Any]:
    """Build strictly validated summary payload (no raw spreadsheet dump)."""
    return {
        "filename": filename,
        "processing_date": processing_date,
        "overall_status": summary.overall_status,
        "metrics": {
            "total_records": summary.total_records,
            "records_without_exceptions": summary.records_without_exceptions,
            "records_with_exceptions": summary.records_with_exceptions,
            "affected_record_rate_pct": summary.affected_record_rate_pct,
            "total_exception_instances": summary.total_exception_instances,
            "multi_exception_records_count": summary.multi_exception_records_count,
        },
        "category_breakdown": [
            {
                "category": c.category,
                "affected_record_count": c.affected_record_count,
                "instance_count": c.instance_count,
                "pct_of_total_records": c.pct_of_total_records,
            }
            for c in summary.category_breakdown
        ],
        "data_quality": {
            "total_issues": data_quality.total_issues,
            "issues_by_type": data_quality.issues_by_type,
            "normalisation_count": data_quality.normalisation_count,
        },
        "priority_records": [
            {
                "reference_id": r.reference_id,
                "categories": r.categories,
                "max_severity": r.max_severity,
            }
            for r in summary.priority_records[:5]
        ],
        "original_deterministic_draft": deterministic_draft,
    }


def verify_refined_note_consistency(
    refined_text: str, summary: ExceptionSummary
) -> tuple[bool, str]:
    """Verify that core validated figures remain accurate and unaltered in Groq output."""
    if not refined_text.strip():
        return False, "Refined note was empty."

    # Core numbers that must appear accurately if numbers are cited
    required_counts = [
        str(summary.total_records),
        str(summary.records_with_exceptions),
    ]
    if summary.total_exception_instances != summary.records_with_exceptions:
        required_counts.append(str(summary.total_exception_instances))

    # Extract standalone numeric tokens (excluding dates like 2026-12-06 or decimals formatted as percentages)
    text_without_dates = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "", refined_text)
    found_numbers = set(re.findall(r"\b\d+(?:\.\d+)?\b", text_without_dates))

    missing_core = [n for n in required_counts if n not in found_numbers]
    if missing_core:
        return (
            False,
            f"Consistency check warning: expected validated count(s) {', '.join(missing_core)} were omitted or altered.",
        )

    # Check category counts are preserved
    for cat in summary.category_breakdown:
        if str(cat.affected_record_count) not in found_numbers and str(cat.instance_count) not in found_numbers:
            return (
                False,
                f"Consistency check warning: count for category '{cat.category}' was omitted or altered.",
            )

    return True, "Verified: all core counts and category figures match validated Python summary."


def refine_status_note_with_groq(
    filename: str,
    processing_date: str,
    summary: ExceptionSummary,
    data_quality: DataQualitySummary,
    deterministic_draft: str,
    model: str | None = None,
) -> tuple[str, str, bool, str]:
    """Call Groq API to polish wording without altering facts, numbers, or percentages.

    Returns (refined_text, model_used, verification_passed, verification_notes).
    """
    api_key = Settings.get_groq_api_key()
    if not api_key:
        raise GroqRefinementError(
            "Groq API key is not configured. Add GROQ_API_KEY to your local .env file to enable optional AI refinement."
        )

    chosen_model = (model or Settings.DEFAULT_GROQ_MODEL).strip() or Settings.DEFAULT_GROQ_MODEL
    payload = _build_validated_payload(
        filename=filename,
        processing_date=processing_date,
        summary=summary,
        data_quality=data_quality,
        deterministic_draft=deterministic_draft,
    )

    system_prompt = (
        "You are an executive business operations editor. "
        "Your ONLY task is to refine the wording, sentence structure, and clarity of the provided "
        "Python-generated operational status note.\n"
        "STRICT RULES:\n"
        "1. Preserve ALL numbers, counts, percentages, dates, reference IDs, and exception categories EXACTLY as given.\n"
        "2. Do NOT recalculate any figures, invent reasons, add unverified facts, or recommend actions unrelated to the reported categories.\n"
        "3. Keep the distinction between affected records and total exception instances accurate.\n"
        "4. Return ONLY the refined status note text in clean plain business prose (no markdown code fences or meta-commentary)."
    )

    user_prompt = (
        "Refine the following validated status note using only the verified summary JSON below:\n\n"
        f"VALIDATED_SUMMARY_JSON:\n{json.dumps(payload, indent=2)}"
    )

    try:
        client = Groq(api_key=api_key, timeout=Settings.GROQ_TIMEOUT_SECONDS)
        completion = client.chat.completions.create(
            model=chosen_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            max_completion_tokens=700,
        )
        refined_text = (completion.choices[0].message.content or "").strip()
    except RateLimitError as exc:
        raise GroqRefinementError(
            "Groq API rate limit reached. The deterministic status note remains available."
        ) from exc
    except APITimeoutError as exc:
        raise GroqRefinementError(
            "Groq API request timed out. The deterministic status note remains available."
        ) from exc
    except APIConnectionError as exc:
        raise GroqRefinementError(
            "Unable to reach Groq API due to a network interruption. The deterministic status note remains available."
        ) from exc
    except APIError as exc:
        raise GroqRefinementError(
            f"Groq API returned an error (status {getattr(exc, 'status_code', 'unknown')}). The deterministic status note remains available."
        ) from exc
    except Exception as exc:  # noqa: BLE001
        raise GroqRefinementError(
            "Unexpected error while communicating with Groq API. The deterministic status note remains available."
        ) from exc

    if not refined_text:
        raise GroqRefinementError(
            "Groq API returned an empty response. The deterministic status note remains preserved."
        )

    passed, notes = verify_refined_note_consistency(refined_text, summary)
    return refined_text, chosen_model, passed, notes
