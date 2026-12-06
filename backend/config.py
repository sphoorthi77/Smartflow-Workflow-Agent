"""Application configuration and environment loading."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"

# Load local .env if present (never create .env.example or expose keys)
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)


class Settings:
    """Centralized, immutable-friendly runtime configuration."""

    APP_NAME: str = "SmartFlow — Spreadsheet Workflow Automation"
    APP_VERSION: str = "1.0.0"

    MAX_UPLOAD_SIZE_MB: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "25"))
    MAX_UPLOAD_BYTES: int = MAX_UPLOAD_SIZE_MB * 1024 * 1024
    ALLOWED_EXTENSIONS: tuple[str, ...] = (".xlsx", ".xls", ".csv")

    DEFAULT_GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    GROQ_TIMEOUT_SECONDS: float = float(os.getenv("GROQ_TIMEOUT_SECONDS", "25.0"))

    @staticmethod
    def get_groq_api_key() -> str | None:
        """Read GROQ_API_KEY dynamically from environment (never returned via API)."""
        key = os.getenv("GROQ_API_KEY", "").strip()
        return key if key else None

    @classmethod
    def is_groq_configured(cls) -> bool:
        return cls.get_groq_api_key() is not None


BUSINESS_FIELDS: dict[str, dict[str, str]] = {
    "reference_id": {
        "label": "Reference / Account ID",
        "description": "Unique record, invoice, ticket, or account identifier.",
    },
    "description": {
        "label": "Description / Item",
        "description": "Short summary or details of the record or task.",
    },
    "due_date": {
        "label": "Due Date",
        "description": "Target completion or payment due date.",
    },
    "completion_date": {
        "label": "Completion Date",
        "description": "Actual date the item was closed or completed.",
    },
    "status": {
        "label": "Status",
        "description": "Current workflow state (e.g., Pending, In Progress, Completed).",
    },
    "amount": {
        "label": "Amount / Value",
        "description": "Monetary or numerical figure associated with the record.",
    },
    "owner": {
        "label": "Owner / Responsible",
        "description": "Assigned person, team, or department.",
    },
}

DEFAULT_PENDING_STATUSES: list[str] = [
    "Pending",
    "Open",
    "In Progress",
    "Overdue",
    "On Hold",
]

DEFAULT_ACCEPTED_STATUSES: list[str] = [
    "Pending",
    "Open",
    "In Progress",
    "Completed",
    "Closed",
    "Cancelled",
    "On Hold",
]

VALID_REVIEW_STATUSES: list[str] = [
    "Pending Review",
    "Approved",
    "Resolved",
    "Escalated",
    "Dismissed",
]
