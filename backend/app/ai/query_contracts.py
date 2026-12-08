from datetime import date
from enum import StrEnum
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from app.mcp.contracts import Citation, Key
from app.ai.claim_contracts import Kind, Outcome, ValidationReport
from app.schemas.intelligence import Language, Meter, ToolStep


class Intent(StrEnum):
    PORTFOLIO = "PORTFOLIO_SUMMARY"
    PROJECT = "PROJECT_LOOKUP"
    MILESTONE = "MILESTONE_LOOKUP"
    FINANCE = "FINANCIAL_LOOKUP"
    RISKS = "RISK_LOOKUP"
    EXPLAIN = "RISK_EXPLANATION"
    HISTORY = "BLOCKER_HISTORY"
    INSPECT = "INSPECTION_SEARCH"
    MISSING = "MISSING_INFORMATION"
    COMPARE = "COMPARISON"
    CLARIFY = "CLARIFICATION_REQUIRED"
    UNSUPPORTED = "UNSUPPORTED_REQUEST"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Context(Strict):
    project_id: Key | None = None
    milestone_id: Key | None = None
    review_date: date | None = None
    risk_window_days: int | None = Field(None, ge=0, le=3650)
    previous_intent: Intent | None = None


class Question(Strict):
    language: Language = "en"
    question: str = Field(min_length=1, max_length=1000)
    selected_project_id: Key | None = None
    selected_milestone_id: Key | None = None
    review_date: date | None = None
    risk_window_days: int | None = Field(None, ge=0, le=3650)
    context: Context = Field(default_factory=Context)
    request_id: str = Field(default_factory=lambda: uuid4().hex, pattern=r"^[\w.-]{1,80}$")


class Plan(Strict):
    intent: Intent


class Claim(Strict):
    text: str = Field(min_length=1, max_length=2000)
    citation_ids: list[str] = Field(default_factory=list)
    derived_from: str | None = None
    claim_id: str | None = None
    claim_type: Kind = Kind.SOURCE
    fact_ref: str | None = None
    project_id: Key | None = None
    milestone_id: Key | None = None
    review_date: date | None = None
    values: dict[str, str | int | None] = Field(default_factory=dict)
    validation_result: Outcome | None = None


class Draft(Strict):
    sentence: str = Field(min_length=1, max_length=500)
    labels: list[str] = Field(min_length=1,max_length=5)


class HybridDraft(Strict):
    register_fact: Draft
    inspection_fact: Draft


class Evidence(Strict):
    label: str
    source: Citation
    roles: list[str] = Field(default_factory=list)
    excerpts: list[Citation] = Field(default_factory=list)


class Trace(Strict):
    stage: str
    operation: str
    status: str
    duration_ms: float = 0
    scope: dict = Field(default_factory=dict)
    count: int = 0
    prompt_tokens: int | None = None
    generated_tokens: int | None = None


class Answer(Strict):
    rendered_language: Language = "en"
    verification_meter: Meter | None = None
    agent_trace: list[ToolStep] = Field(default_factory=list)
    validation: ValidationReport | None = None
    request_id: str
    resolved_context: Context
    intent: Intent = Intent.CLARIFY
    retrieval_strategy: str = "NO_RETRIEVAL"
    answer_status: Literal["ANSWERED","PARTIAL","INSUFFICIENT_EVIDENCE","NOT_FOUND","CLARIFICATION_REQUIRED",
                           "UNSUPPORTED_REQUEST","SERVICE_UNAVAILABLE"] = "ANSWERED"
    answer_text: str = ""
    clarification_question: str | None = None
    claims: list[Claim] = Field(default_factory=list)
    citation_ids: list[str] = Field(default_factory=list)
    citations: list[Evidence] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    suggested_next_actions: list[str] = Field(default_factory=list)
    evidence_coverage: list[str] = Field(default_factory=list)
    trace: list[Trace] = Field(default_factory=list)
    tool_call_count: int = 0
    model_call_count: int = 0
    generation_method: str = "deterministic"
    duration_ms: float = 0
    llm_provider: str | None = None
    llm_model: str | None = None
    reasoning_steps: list[str] = Field(default_factory=list)
    proposed_actions: list[dict] = Field(default_factory=list)
    ui_command: dict | None = None
