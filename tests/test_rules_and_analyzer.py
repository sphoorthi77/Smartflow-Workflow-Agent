"""Tests for configurable exception rules, multi-exception handling, and Pandas summary."""

from __future__ import annotations

from datetime import date

import pandas as pd

from backend.schemas import ColumnMapping, RuleConfiguration
from backend.services.analyzer import compute_exception_summary
from backend.services.rules import detect_exceptions
from backend.services.validator import validate_and_normalise


def test_all_rules_boundary_and_multi_exception(
    standard_mapping: ColumnMapping,
) -> None:
    rules = RuleConfiguration(processing_date=date(2026, 12, 6))
    rules.due_shortly.window_days = 7
    rules.high_value.threshold = 10000.0

    df_raw = pd.DataFrame(
        [
            # Row 2: Clean completed record (even though due date is past, status is Completed)
            {
                "Reference ID": "REF-01",
                "Description": "Completed prior item",
                "Due Date": "2026-11-01",
                "Completion Date": "2026-10-30",
                "Status": "Completed",
                "Amount": "10000.00",  # Exactly threshold -> NOT High Value (strict >)
                "Owner": "Ops",
            },
            # Row 3: Overdue + High Value + Duplicate (3 exceptions on ONE record!)
            {
                "Reference ID": "REF-DUP",
                "Description": "Large overdue invoice",
                "Due Date": "2026-12-05",  # 1 day past 2026-12-06
                "Completion Date": "",
                "Status": "Pending",
                "Amount": "15000.00",
                "Owner": "Finance",
            },
            # Row 4: Boundary Due Shortly (exact processing date: 0 days left) + Duplicate
            {
                "Reference ID": "REF-DUP",
                "Description": "Due today item",
                "Due Date": "2026-12-06",
                "Completion Date": "",
                "Status": "Open",
                "Amount": "500.00",
                "Owner": "Finance",
            },
            # Row 5: Boundary Due Shortly (exact +7 days: 2026-12-13)
            {
                "Reference ID": "REF-04",
                "Description": "Window edge item",
                "Due Date": "2026-12-13",
                "Completion Date": "",
                "Status": "In Progress",
                "Amount": "100.00",
                "Owner": "IT",
            },
            # Row 6: Just outside window (+8 days: 2026-12-14) -> Clean!
            {
                "Reference ID": "REF-05",
                "Description": "Future clean item",
                "Due Date": "2026-12-14",
                "Completion Date": "",
                "Status": "Pending",
                "Amount": "100.00",
                "Owner": "IT",
            },
            # Row 7: Incomplete (missing description & due_date) + Invalid Status ("Blocked")
            {
                "Reference ID": "REF-06",
                "Description": "",
                "Due Date": "",
                "Completion Date": "",
                "Status": "Blocked",
                "Amount": "200.00",
                "Owner": "HR",
            },
        ]
    )

    df_clean, dq, row_dq, _ = validate_and_normalise(df_raw, standard_mapping, rules)
    app, all_inst, flagged, _, _ = detect_exceptions(
        df_raw, df_clean, standard_mapping, rules, row_dq
    )
    summary, _ = compute_exception_summary(len(df_raw), all_inst, flagged)

    assert all(r.applicable for r in app)
    assert summary.total_records == 6
    assert summary.records_without_exceptions == 2  # Row 2 and Row 6
    assert summary.records_with_exceptions == 4     # Rows 3, 4, 5, 7
    assert summary.affected_record_rate_pct == round(4 / 6 * 100, 2)
    # Instances: Row3(3) + Row4(2) + Row5(1) + Row7(2) = 8
    assert summary.total_exception_instances == 8
    assert summary.multi_exception_records_count == 3  # Rows 3, 4, 7

    by_row = {r.row_number: r for r in flagged}
    assert set(by_row[3].categories) == {"Overdue", "Duplicate", "High Value"}
    assert set(by_row[4].categories) == {"Due Shortly", "Duplicate"}
    assert set(by_row[5].categories) == {"Due Shortly"}
    assert set(by_row[7].categories) == {"Incomplete", "Invalid Status"}


def test_partial_mapping_skips_unmapped_rules_cleanly() -> None:
    partial_map = ColumnMapping(reference_id="ID", status="State")
    rules = RuleConfiguration(processing_date=date(2026, 12, 6))
    df_raw = pd.DataFrame(
        [
            {"ID": "A1", "State": "Pending"},
            {"ID": "A2", "State": "WeirdState"},
        ]
    )

    df_clean, dq, row_dq, _ = validate_and_normalise(df_raw, partial_map, rules)
    app, all_inst, flagged, _, _ = detect_exceptions(
        df_raw, df_clean, partial_map, rules, row_dq
    )

    app_by_id = {a.rule_id: a for a in app}
    assert app_by_id["RULE_OVERDUE"].applicable is False
    assert "Due Date" in (app_by_id["RULE_OVERDUE"].reason or "")
    assert app_by_id["RULE_HIGH_VALUE"].applicable is False
    assert app_by_id["RULE_INVALID_STATUS"].applicable is True
    assert len(flagged) == 1
    assert flagged[0].categories == ["Invalid Status"]
