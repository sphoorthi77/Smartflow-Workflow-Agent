"""Pandas-based exception analysis and summary statistics."""

from __future__ import annotations

import time

import pandas as pd

from backend.schemas import (
    CategoryBreakdownItem,
    ExceptionInstance,
    ExceptionSummary,
    FlaggedRecordView,
)
from backend.services.rules import SEVERITY_RANK


def compute_exception_summary(
    total_records: int,
    all_instances: list[ExceptionInstance],
    flagged_records: list[FlaggedRecordView],
) -> tuple[ExceptionSummary, float]:
    """Calculate deterministic, accurate summary statistics using Pandas.

    Clearly distinguishes affected records from total exception instances.
    """
    t0 = time.perf_counter()

    records_with_exceptions = len(flagged_records)
    records_without_exceptions = max(0, total_records - records_with_exceptions)
    total_exception_instances = len(all_instances)

    affected_rate_pct = (
        round((records_with_exceptions / total_records) * 100, 2)
        if total_records > 0
        else 0.0
    )
    multi_exception_records_count = sum(
        1 for r in flagged_records if r.exception_count >= 2
    )

    severity_instance_breakdown = {
        "Critical": 0,
        "High": 0,
        "Medium": 0,
        "Low": 0,
    }
    severity_record_breakdown = {
        "Critical": 0,
        "High": 0,
        "Medium": 0,
        "Low": 0,
    }

    category_breakdown: list[CategoryBreakdownItem] = []

    if all_instances:
        df_exc = pd.DataFrame([e.model_dump() for e in all_instances])

        # Category-wise aggregation with Pandas
        grouped = (
            df_exc.groupby("category", sort=False)
            .agg(
                instance_count=("rule_id", "count"),
                affected_record_count=("row_number", "nunique"),
            )
            .reset_index()
            .sort_values(
                by=["affected_record_count", "instance_count", "category"],
                ascending=[False, False, True],
            )
        )

        for _, row in grouped.iterrows():
            inst_cnt = int(row["instance_count"])
            rec_cnt = int(row["affected_record_count"])
            pct_records = (
                round((rec_cnt / total_records) * 100, 2) if total_records > 0 else 0.0
            )
            pct_instances = (
                round((inst_cnt / total_exception_instances) * 100, 2)
                if total_exception_instances > 0
                else 0.0
            )
            category_breakdown.append(
                CategoryBreakdownItem(
                    category=str(row["category"]),
                    instance_count=inst_cnt,
                    affected_record_count=rec_cnt,
                    pct_of_total_records=pct_records,
                    pct_of_exception_instances=pct_instances,
                )
            )

        sev_counts = df_exc["severity"].value_counts().to_dict()
        for sev in severity_instance_breakdown:
            severity_instance_breakdown[sev] = int(sev_counts.get(sev, 0))

    for rec in flagged_records:
        if rec.max_severity in severity_record_breakdown:
            severity_record_breakdown[rec.max_severity] += 1

    # Priority records: sorted deterministically by max severity rank desc, exception count desc, row_number asc
    priority_records = sorted(
        flagged_records,
        key=lambda r: (
            -SEVERITY_RANK.get(r.max_severity, 0),
            -r.exception_count,
            r.row_number,
        ),
    )[:10]

    if records_with_exceptions == 0:
        overall_status = "Clear"
    elif severity_record_breakdown["Critical"] > 0 or affected_rate_pct >= 25.0:
        overall_status = "Immediate Attention Required"
    else:
        overall_status = "Action Required"

    summary = ExceptionSummary(
        total_records=total_records,
        records_without_exceptions=records_without_exceptions,
        records_with_exceptions=records_with_exceptions,
        affected_record_rate_pct=affected_rate_pct,
        total_exception_instances=total_exception_instances,
        multi_exception_records_count=multi_exception_records_count,
        category_breakdown=category_breakdown,
        severity_instance_breakdown=severity_instance_breakdown,
        severity_record_breakdown=severity_record_breakdown,
        priority_records=priority_records,
        overall_status=overall_status,
    )

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    return summary, elapsed_ms
