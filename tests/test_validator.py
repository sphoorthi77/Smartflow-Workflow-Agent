"""Tests for non-destructive data validation and normalisation."""

from __future__ import annotations

from datetime import date

import pandas as pd

from backend.schemas import ColumnMapping, RuleConfiguration
from backend.services.validator import validate_and_normalise


def test_validation_preserves_raw_and_normalises_clean_copy(
    standard_mapping: ColumnMapping, fixed_rules: RuleConfiguration
) -> None:
    df_raw = pd.DataFrame(
        [
            {
                "Reference ID": " 00123 ",
                "Description": "  Vendor   payment ",
                "Due Date": "2026-12-01",
                "Completion Date": "",
                "Status": "in_progress",
                "Amount": "$12,500.50",
                "Owner": "Finance",
            },
            {
                "Reference ID": "00124",
                "Description": "Tax filing",
                "Due Date": "not-a-date",
                "Completion Date": "2026-12-03",
                "Status": "Pending",
                "Amount": "TBD",
                "Owner": "Tax",
            },
            {
                "Reference ID": "00124",
                "Description": "Duplicate ref row",
                "Due Date": "46000",  # Excel serial date
                "Completion Date": "",
                "Status": "Completed",
                "Amount": "(250.00)",
                "Owner": "Tax",
            },
        ]
    )
    raw_snapshot = df_raw.copy(deep=True)

    df_clean, dq, row_dq, elapsed_ms = validate_and_normalise(
        df_raw, standard_mapping, fixed_rules
    )

    # Safeguard 1 & 2: Original dataframe is untouched
    pd.testing.assert_frame_equal(df_raw, raw_snapshot)
    assert elapsed_ms >= 0

    # Normalisations applied cleanly
    assert df_clean.at[0, "_reference_id"] == "00123"  # leading zeros preserved!
    assert df_clean.at[0, "_description"] == "Vendor payment"
    assert df_clean.at[0, "_status"] == "In Progress"
    assert df_clean.at[0, "_amount"] == 12500.50

    # Excel serial date parsed cleanly (46000 -> 2025-12-09)
    assert df_clean.at[2, "_due_date"] == date(2025, 12, 9)
    # Accounting negative parsed without discarding sign
    assert df_clean.at[2, "_amount"] == -250.0

    # Data quality issues recorded without deleting duplicates or inventing missing values
    assert len(df_clean) == 3
    assert dq.invalid_date_count == 1
    assert dq.invalid_numeric_count == 1
    assert dq.duplicate_reference_count == 2
    # Row 3 (excel row 4) has: Status=Pending with Completion Date populated + invalid date + invalid amount + dup ref
    # Row 4 (excel row 5) has: Status=Completed with blank Completion Date + negative amount + dup ref
    assert dq.inconsistent_record_count >= 3
    assert dq.normalisation_count >= 5
    assert any("Invalid Date Format" in msg for msg in row_dq[3])
