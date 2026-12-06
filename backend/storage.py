"""In-memory session store for uploaded spreadsheets and processing results."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import RLock
from typing import Any
import uuid

import pandas as pd

from backend.schemas import (
    ColumnMapping,
    DataQualitySummary,
    ExceptionSummary,
    FlaggedRecordView,
    ProcessingStageStatus,
    ProcessingTimings,
    RuleApplicability,
    RuleConfiguration,
    SpreadsheetInspection,
    StatusNoteState,
)


@dataclass
class SessionData:
    session_id: str
    filename: str
    file_format: str
    file_bytes: bytes
    sheet_names: list[str]
    selected_sheet: str | None
    df_raw: pd.DataFrame
    inspection: SpreadsheetInspection
    file_reading_ms: float
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    # Populated after processing
    mapping: ColumnMapping | None = None
    rules: RuleConfiguration | None = None
    rule_applicability: list[RuleApplicability] = field(default_factory=list)
    df_clean: pd.DataFrame | None = None
    data_quality: DataQualitySummary | None = None
    summary: ExceptionSummary | None = None
    flagged_records: list[FlaggedRecordView] = field(default_factory=list)
    row_exceptions_map: dict[int, list[dict[str, Any]]] = field(default_factory=dict)
    row_dq_map: dict[int, list[str]] = field(default_factory=dict)
    review_state: dict[int, dict[str, str]] = field(default_factory=dict)
    stages: list[ProcessingStageStatus] = field(default_factory=list)
    timings: ProcessingTimings | None = None
    status_note: StatusNoteState | None = None


class SessionStore:
    """Thread-safe in-memory session storage (avoids unnecessary database infra)."""

    def __init__(self, max_sessions: int = 50) -> None:
        self._sessions: dict[str, SessionData] = {}
        self._lock = RLock()
        self._max_sessions = max_sessions

    def create(self, session: SessionData) -> SessionData:
        with self._lock:
            if len(self._sessions) >= self._max_sessions:
                oldest_id = next(iter(self._sessions))
                del self._sessions[oldest_id]
            self._sessions[session.session_id] = session
            return session

    def get(self, session_id: str) -> SessionData | None:
        with self._lock:
            return self._sessions.get(session_id)

    @staticmethod
    def new_id() -> str:
        return uuid.uuid4().hex[:12]


session_store = SessionStore()
