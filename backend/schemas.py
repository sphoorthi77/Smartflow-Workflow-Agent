"""Pydantic schemas for spreadsheet inspection, mapping, rules, analysis, and notes."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator


class ColumnProfile(BaseModel):
    name: str
    dtype: str
    missing_count: int
    missing_pct: float
    non_null_count: int
    unique_count: int
    sample_values: list[str]


class MappingSuggestion(BaseModel):
    business_field: str
    label: str
    description: str
    suggested_column: str | None = None
    confidence: Literal["high", "medium", "none"] = "none"


class SpreadsheetInspection(BaseModel):
    session_id: str
    filename: str
    file_format: str
    file_size_bytes: int
    sheet_names: list[str] = Field(default_factory=list)
    selected_sheet: str | None = None
    row_count: int
    column_count: int
    columns: list[str]
    column_profiles: list[ColumnProfile]
    sample_records: list[dict[str, Any]]
    exact_duplicate_row_count: int
    potential_duplicate_columns: list[str] = Field(default_factory=list)
    mapping_suggestions: list[MappingSuggestion]
    file_reading_ms: float


class ColumnMapping(BaseModel):
    reference_id: str | None = None
    description: str | None = None
    due_date: str | None = None
    completion_date: str | None = None
    status: str | None = None
    amount: str | None = None
    owner: str | None = None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "reference_id": self.reference_id,
            "description": self.description,
            "due_date": self.due_date,
            "completion_date": self.completion_date,
            "status": self.status,
            "amount": self.amount,
            "owner": self.owner,
        }


class OverdueRuleConfig(BaseModel):
    enabled: bool = True
    pending_statuses: list[str] = Field(
        default_factory=lambda: ["Pending", "Open", "In Progress", "Overdue", "On Hold"]
    )


class DueShortlyRuleConfig(BaseModel):
    enabled: bool = True
    window_days: int = Field(default=7, ge=0, le=365)
    pending_statuses: list[str] = Field(
        default_factory=lambda: ["Pending", "Open", "In Progress", "On Hold"]
    )


class IncompleteRuleConfig(BaseModel):
    enabled: bool = True
    mandatory_fields: list[str] = Field(
        default_factory=lambda: ["reference_id", "description", "due_date", "status"]
    )


class DuplicateRuleConfig(BaseModel):
    enabled: bool = True
    key_fields: list[str] = Field(default_factory=lambda: ["reference_id"])


class HighValueRuleConfig(BaseModel):
    enabled: bool = True
    threshold: float = Field(default=10000.0, ge=0.0)


class InvalidStatusRuleConfig(BaseModel):
    enabled: bool = True
    accepted_statuses: list[str] = Field(
        default_factory=lambda: [
            "Pending",
            "Open",
            "In Progress",
            "Completed",
            "Closed",
            "Cancelled",
            "On Hold",
        ]
    )


class RuleConfiguration(BaseModel):
    processing_date: date = Field(default_factory=date.today)
    overdue: OverdueRuleConfig = Field(default_factory=OverdueRuleConfig)
    due_shortly: DueShortlyRuleConfig = Field(default_factory=DueShortlyRuleConfig)
    incomplete: IncompleteRuleConfig = Field(default_factory=IncompleteRuleConfig)
    duplicate: DuplicateRuleConfig = Field(default_factory=DuplicateRuleConfig)
    high_value: HighValueRuleConfig = Field(default_factory=HighValueRuleConfig)
    invalid_status: InvalidStatusRuleConfig = Field(default_factory=InvalidStatusRuleConfig)

    @field_validator("processing_date", mode="before")
    @classmethod
    def parse_processing_date(cls, v: Any) -> date:
        if isinstance(v, date):
            return v
        if isinstance(v, str) and v.strip():
            return date.fromisoformat(v.strip())
        return date.today()


class ProcessRequest(BaseModel):
    mapping: ColumnMapping
    rules: RuleConfiguration = Field(default_factory=RuleConfiguration)


class RuleApplicability(BaseModel):
    rule_id: str
    rule_name: str
    enabled: bool
    applicable: bool
    reason: str | None = None
    required_fields: list[str]


class NormalisationEntry(BaseModel):
    row_number: int
    reference_id: str
    field: str
    original_value: str
    normalised_value: str
    action: str


class DataQualityIssue(BaseModel):
    row_number: int
    reference_id: str
    field: str
    issue_type: str
    original_value: str
    detail: str


class DataQualitySummary(BaseModel):
    total_issues: int
    missing_mandatory_count: int
    invalid_date_count: int
    invalid_numeric_count: int
    duplicate_reference_count: int
    inconsistent_record_count: int
    normalisation_count: int
    issues_by_type: dict[str, int]
    normalisation_sample: list[NormalisationEntry]
    issues: list[DataQualityIssue]


class ExceptionInstance(BaseModel):
    row_number: int
    record_index: int
    reference_id: str
    category: str
    rule_id: str
    reason: str
    severity: Literal["Critical", "High", "Medium", "Low"]
    relevant_fields: dict[str, Any]
    processing_date: str
    review_status: str = "Pending Review"


class FlaggedRecordView(BaseModel):
    row_number: int
    record_index: int
    reference_id: str
    status: str | None = None
    owner: str | None = None
    due_date: str | None = None
    amount: str | None = None
    exception_count: int
    categories: list[str]
    max_severity: str
    reasons: list[str]
    exceptions: list[ExceptionInstance]
    data_quality_issues: list[str] = Field(default_factory=list)
    review_status: str = "Pending Review"
    reviewer_comment: str = ""
    raw_record: dict[str, Any]


class CategoryBreakdownItem(BaseModel):
    category: str
    instance_count: int
    affected_record_count: int
    pct_of_total_records: float
    pct_of_exception_instances: float


class ExceptionSummary(BaseModel):
    total_records: int
    records_without_exceptions: int
    records_with_exceptions: int
    affected_record_rate_pct: float
    total_exception_instances: int
    multi_exception_records_count: int
    category_breakdown: list[CategoryBreakdownItem]
    severity_instance_breakdown: dict[str, int]
    severity_record_breakdown: dict[str, int]
    priority_records: list[FlaggedRecordView]
    overall_status: str


class ProcessingStageStatus(BaseModel):
    stage: str
    label: str
    completed: bool
    duration_ms: float | None = None
    detail: str | None = None


class ProcessingTimings(BaseModel):
    file_reading_ms: float
    data_validation_ms: float
    exception_detection_ms: float
    summary_generation_ms: float
    status_note_generation_ms: float
    total_processing_ms: float


class StatusNoteState(BaseModel):
    original_draft: str
    groq_refined_draft: str | None = None
    groq_model_used: str | None = None
    groq_verification_passed: bool | None = None
    groq_verification_notes: str | None = None
    active_draft_source: Literal["deterministic", "groq", "manual"] = "deterministic"
    current_text: str
    approval_status: Literal["Draft", "Accepted", "Rejected", "Approved"] = "Draft"
    approved_at: str | None = None


class ProcessResponse(BaseModel):
    session_id: str
    filename: str
    processing_date: str
    mapping: ColumnMapping
    rule_applicability: list[RuleApplicability]
    stages: list[ProcessingStageStatus]
    timings: ProcessingTimings
    data_quality: DataQualitySummary
    summary: ExceptionSummary
    flagged_records: list[FlaggedRecordView]
    status_note: StatusNoteState
    groq_configured: bool
    groq_model: str


class ExceptionReviewUpdate(BaseModel):
    review_status: Literal[
        "Pending Review", "Approved", "Resolved", "Escalated", "Dismissed"
    ]
    reviewer_comment: str = ""


class StatusNoteUpdate(BaseModel):
    action: Literal["save_edit", "accept_groq", "reject_groq", "approve", "reset_to_original"]
    content: str | None = None


class GroqRefineRequest(BaseModel):
    model: str | None = None


class GroqRefineResponse(BaseModel):
    success: bool
    status_note: StatusNoteState
    message: str
