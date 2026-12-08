"""Shared arguments, source citations, and structured MCP results."""
from datetime import date
from enum import StrEnum
import re
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, JsonValue, ValidationError, model_validator

from app.models.types import RegisterStatus, RiskClassification
from app.schemas.linking_contracts import CanonicalHistory
from app.schemas.risk_contracts import Amounts, MilestoneDecision, ProjectFinance

REGISTER = "query_project_register"
INSPECTION = "retrieve_inspection_evidence"
Id = Annotated[int, Field(gt=0, le=2**63 - 1, strict=True)]
Key = Annotated[str, Field(min_length=1, max_length=120)]
Scope = Literal["exact", "project", "sibling", "unresolved", "all"]
DecisionStatus = Literal["CONFIRMED_RISK", "NO_CONFIRMED_RISK", "INSUFFICIENT_EVIDENCE"]


def calendar_date(value):
    if type(value) is date:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return date.fromisoformat(value)
    raise ValueError("Expected an ISO calendar date")


CalendarDate = Annotated[date, BeforeValidator(calendar_date)]


class ToolError(StrEnum):
    INVALID_ARGUMENTS = "INVALID_ARGUMENTS"
    UNKNOWN_TOOL = "UNKNOWN_TOOL"
    UNKNOWN_OPERATION = "UNKNOWN_OPERATION"
    PROJECT_NOT_FOUND = "PROJECT_NOT_FOUND"
    MILESTONE_NOT_FOUND = "MILESTONE_NOT_FOUND"
    BLOCKER_NOT_FOUND = "BLOCKER_NOT_FOUND"
    SCOPE_CONFLICT = "SCOPE_CONFLICT"
    EVIDENCE_NOT_FOUND = "EVIDENCE_NOT_FOUND"
    NO_ELIGIBLE_EVIDENCE = "NO_ELIGIBLE_EVIDENCE"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    INDEX_UNAVAILABLE = "INDEX_UNAVAILABLE"
    INDEX_INCOMPLETE = "INDEX_INCOMPLETE"
    EMBEDDING_UNAVAILABLE = "EMBEDDING_UNAVAILABLE"
    DATABASE_UNAVAILABLE = "DATABASE_UNAVAILABLE"
    RESPONSE_LIMIT_EXCEEDED = "RESPONSE_LIMIT_EXCEEDED"
    TOOL_TIMEOUT = "TOOL_TIMEOUT"
    SESSION_UNAVAILABLE = "SESSION_UNAVAILABLE"
    PROTOCOL_ERROR = "PROTOCOL_ERROR"


class Failure(Exception):
    def __init__(self, code: ToolError):
        self.code = code
        super().__init__(code.value)


class RegisterOperation(StrEnum):
    PORTFOLIO = "portfolio_summary"
    PROJECTS = "list_projects"
    PROJECT = "get_project"
    MILESTONE = "get_milestone"
    FINANCIAL = "get_financials"
    RISKS = "list_risks"
    DECISION = "get_milestone_decision"
    HISTORY = "get_blocker_history"
    REVIEWS = "list_review_candidates"
    EVIDENCE = "get_register_evidence"


class InspectionOperation(StrEnum):
    WARM = "warm_dependencies"
    SEARCH = "semantic_search"
    PAGE = "get_page"
    PROJECT = "list_project_evidence"
    MILESTONE = "list_milestone_evidence"


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project_id: Key | None = None
    milestone_id: Key | None = None
    review_date: CalendarDate | None = None
    limit: Annotated[int, Field(ge=1, le=50, strict=True)] | None = None
    offset: Annotated[int, Field(ge=0, strict=True)] = 0
    document_id: Id | None = None
    evidence_id: Id | None = None

    def allows(self, fields, *, required=()):
        used = self.model_fields_set - {"operation", "review_date"}
        if not used <= set(fields.split()) or any(getattr(self, field) is None for field in required):
            raise Failure(ToolError.INVALID_ARGUMENTS)

    def exact_location(self, ordinal):
        parts = (self.document_id, getattr(self, ordinal))
        if self.evidence_id is not None:
            valid = all(part is None for part in parts)
        else:
            valid = all(part is not None for part in parts)
        if not valid:
            raise Failure(ToolError.INVALID_ARGUMENTS)

    def check(self, settings):
        if self.limit and self.limit > settings.mcp_max_page_size:
            raise Failure(ToolError.INVALID_ARGUMENTS)


class RegisterArguments(Arguments):
    operation: RegisterOperation
    blocker_id: Id | None = None
    risk_window_days: Annotated[int, Field(ge=0, le=3650, strict=True)] | None = None
    risk_type: RiskClassification | None = None
    register_status: RegisterStatus | None = None
    district: Key | None = None
    decision_status: DecisionStatus | None = None
    register_row: Id | None = None
    document_version: Id | None = None

    def check(self, settings):
        super().check(settings)
        op = self.operation
        windows = "risk_window_days"
        scoped = "project_id milestone_id"
        paged = "limit offset"
        filters = "register_status district decision_status"
        if op == RegisterOperation.PORTFOLIO:
            self.allows(windows)
        elif op == RegisterOperation.PROJECTS:
            self.allows(f"{paged} {filters} {windows}")
        elif op == RegisterOperation.PROJECT:
            self.allows(f"project_id {paged} {windows}", required=["project_id"])
        elif op in {RegisterOperation.MILESTONE, RegisterOperation.DECISION}:
            self.allows(f"{scoped} {windows}", required=["milestone_id"])
        elif op == RegisterOperation.FINANCIAL:
            self.allows(f"project_id {paged}")
        elif op == RegisterOperation.RISKS:
            self.allows(f"{scoped} {paged} {filters} {windows} risk_type")
        elif op == RegisterOperation.REVIEWS:
            self.allows(f"{scoped} {paged} {windows}")
        elif op == RegisterOperation.HISTORY:
            self.allows(f"{scoped} blocker_id", required=["blocker_id"])
        else:
            self.allows(f"{scoped} evidence_id document_id document_version register_row")
            self.exact_location("register_row")
            if self.evidence_id is not None and self.document_version is not None:
                raise Failure(ToolError.INVALID_ARGUMENTS)


class InspectionArguments(Arguments):
    operation: InspectionOperation
    query: Annotated[str, Field(min_length=1, max_length=4000)] | None = None
    page_number: Id | None = None
    date_from: CalendarDate | None = None
    date_to: CalendarDate | None = None
    evidence_scope: Scope | None = None
    top_k: Annotated[int, Field(ge=1, le=20, strict=True)] | None = None
    include_undated: bool = False

    def check(self, settings):
        super().check(settings)
        common = "project_id milestone_id include_undated evidence_scope date_from date_to"
        op = self.operation
        if op == InspectionOperation.WARM:
            self.allows("")
        elif op == InspectionOperation.SEARCH:
            self.allows(f"{common} query top_k limit offset", required=["query"])
            if len(self.query) > settings.mcp_max_query_chars or (self.top_k and self.top_k > settings.retrieval_max_top_k):
                raise Failure(ToolError.INVALID_ARGUMENTS)
        elif op == InspectionOperation.PAGE:
            self.allows(f"{common} evidence_id document_id page_number")
            self.exact_location("page_number")
        else:
            required = "project_id" if op == InspectionOperation.PROJECT else "milestone_id"
            self.allows(f"{common} limit offset", required=[required])
            if op == InspectionOperation.PROJECT and self.milestone_id:
                raise Failure(ToolError.INVALID_ARGUMENTS)
        if (self.evidence_scope == "sibling" and not self.milestone_id
                or self.evidence_scope == "all" and self.milestone_id):
            raise Failure(ToolError.INVALID_ARGUMENTS)
        review = self.review_date or settings.review_date
        if self.date_from and self.date_from > min(review, self.date_to or review):
            raise Failure(ToolError.INVALID_ARGUMENTS)


INPUTS = {REGISTER: RegisterArguments, INSPECTION: InspectionArguments}


def validate_arguments(name, arguments, settings):
    model = INPUTS.get(name)
    if model is None:
        raise Failure(ToolError.UNKNOWN_TOOL)
    if isinstance(arguments, dict) and isinstance(arguments.get("operation"), str):
        enum = RegisterOperation if name == REGISTER else InspectionOperation
        if arguments["operation"].strip() not in enum._value2member_map_:
            raise Failure(ToolError.UNKNOWN_OPERATION)
    try:
        value = model.model_validate(arguments)
    except ValidationError:
        raise Failure(ToolError.INVALID_ARGUMENTS) from None
    value.check(settings)
    return value


class Output(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Citation(Output):
    evidence_id: Id
    document_id: Id
    source_filename: Annotated[str, Field(min_length=1, max_length=255)]
    source_type: Literal["CSV_ROW", "PDF_PAGE", "FIELD_TEXT"]
    document_version: Id
    ordinal: Id
    source_effective_date: date | None
    project_id: Key | None
    applicable_milestone_ids: list[Key]
    association_status: Literal["VERIFIED", "UNRESOLVED"]
    fields: dict[str, str] | None = None
    quotation: str | None = None
    original_source_offsets: tuple[int, int] | None = None
    source_field: str | None = None
    role: str | None = None

    @model_validator(mode="after")
    def check_offsets(self):
        if self.source_filename in {".", ".."} or any(ch in self.source_filename for ch in "/\\:"):
            raise ValueError("Invalid source filename")
        if self.original_source_offsets:
            start, end = self.original_source_offsets
            if start < 0 or self.quotation is None or end - start != len(self.quotation):
                raise ValueError("Invalid source offsets")
        return self


class EvidencePassage(Citation):
    source_type: Literal["PDF_PAGE"]
    page_number: Id
    inspection_date: date | None
    original_passage: str
    evidence_scope: Scope
    cosine_distance: float | None = None
    rank: Id | None = None

    @model_validator(mode="after")
    def check_page(self):
        if (self.page_number != self.ordinal or self.inspection_date != self.source_effective_date
                or self.original_passage != self.quotation or self.original_source_offsets is None):
            raise ValueError("Invalid page metadata")
        return self


class Pagination(Output):
    offset: int = Field(ge=0)
    limit: Id
    total: int = Field(ge=0)
    next_offset: int | None


class ProjectInfo(Output):
    project_id: Key
    name: str
    district: str | None
    milestone_count: int = Field(ge=0)


class MilestoneInfo(Output):
    project_id: Key
    milestone_id: Key
    milestone_name: str | None
    register_update: date | None
    original_register_status: RegisterStatus | None
    decision_status: DecisionStatus
    derived_monitoring_status: str
    planned_due_date: date | None
    revised_due_date: date | None
    effective_due_date: date | None
    days_remaining: int | None
    responsible_owner_role: str | None
    upcoming_handover_flag: bool
    overdue_flag: bool
    hidden_green_contradiction: bool
    evidence_coverage_status: str
    missing_information: list[str]


class RiskInfo(Output):
    project_id: Key
    milestone_id: Key | None
    blocker_id: Id | None
    classification: RiskClassification
    deadline: date | None
    days_remaining: int | None
    explanation: str
    follow_up: str | None
    owner_role: str | None
    evidence_ids: list[Id]


class ReviewInfo(Output):
    milestone_ids: list[Key]
    evidence_id: Id | None
    attempt_id: Id | None
    reason: str
    candidate: dict[str, JsonValue] | None
    pending: bool


class FinanceTotals(Amounts):
    total_projects: int
    valid_projects: int
    missing_projects: int
    conflicting_projects: int
    totals_scope: Literal["COMPLETE", "KNOWN_DATA"]


class Portfolio(Output):
    total_projects: int
    total_milestones: int
    evaluated_milestones: int
    unevaluated_milestones: int
    decision_counts: dict[DecisionStatus, int]
    coverage_counts: dict[str, int]
    upcoming_milestones: int
    hidden_green_milestones: int
    other_upcoming_milestones: int
    qualifying_open_blockers: int
    open_blockers: int
    resolved_blockers: int
    overdue_milestones: int
    financial_anomalies: int
    review_candidates: int
    financial_totals: FinanceTotals


class RegisterData(Output):
    summary: Portfolio | None = None
    projects: list[ProjectInfo] | None = None
    milestones: list[MilestoneInfo] | None = None
    decision: MilestoneDecision | None = None
    financial_totals: FinanceTotals | None = None
    financials: list[ProjectFinance] | None = None
    risks: list[RiskInfo] | None = None
    history: CanonicalHistory | None = None
    reviews: list[ReviewInfo] | None = None


class Result(Output):
    status: Literal["SUCCEEDED", "PARTIAL", "EMPTY", "FAILED"]
    review_date: date
    error: ToolError | None = None
    applied_scope: dict[str, JsonValue] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    pagination: Pagination | None = None
    result_count: int = Field(default=0, ge=0)
    duration_ms: float = Field(default=0, ge=0)

    @model_validator(mode="after")
    def check_status(self):
        if (self.status == "FAILED") != (self.error is not None and self.error != ToolError.NO_ELIGIBLE_EVIDENCE):
            raise ValueError("Inconsistent result status")
        return self


class RegisterResult(Result):
    operation: RegisterOperation
    risk_window_days: int = Field(ge=0)
    freshness_status: Literal["READ_ONLY_PREVIEW", "PENDING", "SOURCE_LOOKUP"] | None = None
    evidence_coverage: dict[str, int] | None = None
    missing_information: list[str] = Field(default_factory=list)
    data: RegisterData | None = None
    citations: list[Citation] = Field(default_factory=list)

    def matches_request(self, args, settings):
        window = args.risk_window_days if args.risk_window_days is not None else settings.risk_window_days
        if self.risk_window_days != window:
            return False
        if self.status == "FAILED":
            return self.data is None and not self.citations
        if self.operation == RegisterOperation.EVIDENCE:
            return (self.status == "EMPTY" or
                    len(self.citations) == 1 and self.citations[0].source_type == "CSV_ROW") and self.data is None
        fields = {
            RegisterOperation.PORTFOLIO: "summary",
            RegisterOperation.PROJECTS: "projects",
            RegisterOperation.PROJECT: "milestones",
            RegisterOperation.MILESTONE: "decision",
            RegisterOperation.DECISION: "decision",
            RegisterOperation.FINANCIAL: "financials",
            RegisterOperation.RISKS: "risks",
            RegisterOperation.REVIEWS: "reviews",
            RegisterOperation.HISTORY: "history",
        }
        return self.data is not None and getattr(self.data, fields[self.operation]) is not None


class InspectionResult(Result):
    bge_ready: bool = False
    snapshot_ready: bool = False
    operation: InspectionOperation
    evidence: list[EvidencePassage] = Field(default_factory=list)
    index_coverage_status: Literal["COMPLETE", "INDEX_INCOMPLETE", "UNAVAILABLE", "NOT_REQUIRED"] = "NOT_REQUIRED"
    total_eligible_results: int | None = None
    query_embedding_ms: float | None = None
    snapshot_refresh_ms: float | None = None

    def matches_request(self, args, settings):
        if self.result_count != len(self.evidence):
            return False
        return all((args.project_id is None or item.project_id == args.project_id)
                   and (args.milestone_id is None or item.evidence_scope not in {"exact", "sibling"}
                        or (args.milestone_id in item.applicable_milestone_ids) == (item.evidence_scope == "exact"))
                   and (item.inspection_date <= self.review_date if item.inspection_date else args.include_undated)
                   for item in self.evidence)


OUTPUTS = {REGISTER: RegisterResult, INSPECTION: InspectionResult}

