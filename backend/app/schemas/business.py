from datetime import date, datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field

from app.mcp.contracts import Citation, FinanceTotals, MilestoneInfo, Portfolio, ProjectInfo
from app.schemas.linking_contracts import CanonicalHistory
from app.schemas.risk_contracts import MilestoneDecision, ProjectFinance


T = TypeVar("T")
Freshness = Literal["CURRENT","PROCESSING","STALE","PARTIAL","UNAVAILABLE"]
JobStatus = Literal["QUEUED","RUNNING","COMPLETED","COMPLETED_WITH_WARNINGS","FAILED","NEEDS_REVIEW","INTERRUPTED"]


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    offset: int
    limit: int
    next_offset: int | None


class Meta(BaseModel):
    source_revision: int
    monitoring_revision: str
    retrieval_revision: str
    monitoring: Freshness
    retrieval: Freshness


class Envelope(BaseModel, Generic[T]):
    request_id: str
    data: T
    review_date: date
    data_revision: str
    freshness_status: Freshness
    meta: Meta
    warnings: list[str] = Field(default_factory=list)


class Dashboard(Portfolio):
    districts: dict[str, int]
    deadlines: dict[str, int]


class Financial(ProjectFinance):
    financial_anomaly: bool


class ProjectDetail(ProjectInfo):
    financial: Financial
    milestones: Page[MilestoneInfo]


class Document(BaseModel):
    document_id: int
    filename: str
    document_type: str
    size_bytes: int
    page_count: int | None
    version: int
    content_url: str
    imported_at: datetime
    evidence_count: int
    first_source_date: date | None
    last_source_date: date | None
    project_ids: list[str]
    processing_status: str
    processing_warning: str | None = None
    job_id: str | None = None


class EvidenceLocation(BaseModel):
    evidence_id: int
    ordinal: int
    source_effective_date: date | None


class FieldProvenance(BaseModel):
    draft_id: str
    channel: str
    reporter: str | None
    original: str
    english_canonical: str | None
    language: str


class ExactEvidence(Citation):
    page_text: str | None = None
    content_url: str


class FieldEvidence(ExactEvidence):
    field_report: FieldProvenance


class Risk(BaseModel):
    risk_id: int | None
    project_id: str
    milestone_id: str | None
    blocker_id: int | None
    classification: str
    deadline: date | None
    days_remaining: int | None
    explanation: str
    owner_role: str | None
    suggested_next_actions: list[str]
    review_date: date
    rule_version: str
    state: str
    original_register_status: str | None
    decision_status: str | None
    coverage: str | None
    citations: list[Citation]


class MilestoneDetail(MilestoneDecision):
    source_citations: list[Citation]
    alerts: list[Risk]


class BlockerHistory(CanonicalHistory):
    state: str


class Stage(BaseModel):
    status: Literal["PENDING","RUNNING","COMPLETED","SKIPPED","FAILED","BLOCKED"]
    duration_ms: float | None = None
    finished_at: datetime | None = None
    results: dict = Field(default_factory=dict)


class JobFile(BaseModel):
    filename: str
    size: int


class UploadLimits(BaseModel):
    bytes_per_file: int
    inspection_files: int
    pages_per_inspection: int


class Job(BaseModel):
    job_id: str
    job_type: str
    files: list[JobFile]
    status: JobStatus
    review_date: date
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    attempted_count: int
    current_stage: str | None
    affected_project_ids: list[str]
    source_import_references: list[int]
    stage_results: dict[str, Stage]
    error_code: str | None
    safe_error_message: str | None
    retryable: bool
    processing_version: str


class AssistantStatus(BaseModel):
    mcp_ready: bool
    bge_ready: bool
    qwen_ready: bool
    busy: bool
    warmup: dict | None = None
    provider: str | None = None
    active_model: str | None = None
    openai_configured: bool = False
    action_tools_ready: bool = True


class ErrorInfo(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    request_id: str
    error: ErrorInfo
    retryable: bool
