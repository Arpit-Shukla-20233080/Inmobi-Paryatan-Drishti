"""Public, additive local intelligence contracts."""
from datetime import date, datetime
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.mcp.contracts import FinanceTotals, ProjectInfo

Language = Literal["en", "hi", "awa"]
Hint = Literal["auto", "en", "hi", "awa"]
Channel = Literal["telegram", "whatsapp", "slack", "simulator"]
Key = Annotated[str, Field(min_length=1, max_length=120)]
Text = Annotated[str, Field(min_length=1, max_length=900)]
Category = Literal["Heritage / ASI NOC", "Utility Shifting", "Structural QA", "Material & Mobilization"]
Issue = Literal["Utility Shifting", "Structural QA", "Heritage NOC", "Budget Overrun", "Progress Update"]
Intent = Literal["FIELD_REPORT", "OFFICER_QUERY"]


class Wire(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DirectoryRow(ProjectInfo):
    city: str | None = None
    register_statuses: list[str]
    monitoring_category: str | None
    open_blockers_count: int
    upcoming_handovers_count: int
    approved_rupees: int | None
    spent_rupees: int | None
    utilization_pct: float | None


class MoneyRow(Wire):
    project_id: str
    approved_rupees: int | None
    spent_rupees: int | None
    remaining_rupees: int | None
    utilization_pct: float | None
    coverage_status: Literal["COMPLETE", "MISSING", "CONFLICT"]


class ActionItem(BaseModel):
    model_config = ConfigDict(extra="allow")
    action_id: int
    action_type: str
    status: str
    clause_excerpt: str | None


class ActionList(Wire):
    items: list[ActionItem]
    pending_count: int
    executed_count: int
    total: int


class Summary(FinanceTotals):
    projects: list[MoneyRow]


class Meter(Wire):
    verified_claims: int
    stripped_claims: int
    rupee_exact: bool
    blocked_statements: list[str]


class ToolStep(Wire):
    step: int
    tool: str
    summary: str
    records_inspected: int
    duration_ms: int
    status: Literal["ok", "error", "skipped"]


class Scorecard(Wire):
    entity_name: str
    entity_type: Literal["CONTRACTOR", "OWNER", "AGENCY"]
    projects_count: int
    hidden_green_count: int
    hidden_green_rate_pct: float
    overdue_count: int
    rupees_at_risk: int
    affected_districts: list[str]
    risk_tier: Literal["CRITICAL", "HIGH", "WATCH"]


class Cluster(Wire):
    category: Category
    open_blockers: int
    projects_affected: int
    districts: list[str]
    rupees_stalled: int
    sample_project_ids: list[str]


class Patterns(Wire):
    review_date: date
    headline_insight: str
    agency_scorecards: list[Scorecard]
    bottleneck_clusters: list[Cluster]


class Delay(Wire):
    milestone_id: Key
    delay_days: Annotated[int, Field(ge=0, strict=True)]
    review_date: date | None = None


class Cascade(Wire):
    milestone_id: str
    original_due_date: date
    projected_due_date: date
    new_status: Literal["BREACHES_HANDOVER", "OVERDUE", "WATCH"]


class Intervention(Wire):
    id: Literal["clause_44_ld", "clause_24_eot"]
    title: str
    recommended_when: str
    financial_impact_rupees: int
    action_type: Literal["ESCALATION_NOTICE", "VERIFICATION_TASK"]
    rationale: str


class Simulation(Wire):
    project_id: str
    milestone_id: str
    delay_days: int
    commenced_weeks: int
    base_value_rupees: int
    base_scope: Literal["MILESTONE", "PROJECT"]
    weekly_ld_rupees: int
    cumulative_ld_rupees: int
    max_statutory_ld_rupees: int
    ld_pct_applied: float
    cascade_impacts: list[Cascade]
    interventions: list[Intervention]


class AdviceQuery(Wire):
    project_id: Key
    milestone_id: Key
    issue_query: Text | None = None
    language: Language = "en"
    review_date: date | None = None


class Precedent(Wire):
    source_project_id: str
    district: str | None
    blocker_summary: str
    resolution_summary: str
    days_to_resolve: int | None
    evidence_id: Annotated[int, Field(gt=0)]


class Action(Wire):
    priority: Literal["IMMEDIATE", "48H", "7D"]
    action: str
    owner: str


class Advice(Wire):
    project_id: str
    matched_precedents: list[Precedent]
    precautions: list[str]
    immediate_actions: list[Action]
    verification_meter: Meter | None
    rendered_language: Language


class Intake(Wire):
    raw_text: Text
    source_language: Hint
    channel: Literal["web", "telegram", "whatsapp", "slack", "simulator"]
    reporter_name: Key | None = None
    review_date: date | None = None


    @field_validator("raw_text")
    @classmethod
    def bounded_transcript(cls,value):
        if len(json.dumps(value, ensure_ascii=True)) > 3200:
            raise ValueError("Transcript exceeds the guided draft wire budget")
        return value


class Form(Wire):
    code: Literal["S01", "S11", "S12"]
    name: str


class Officer(Wire):
    role: str
    district: str | None


class Fields(Wire):
    status_signal: Literal["OPEN_BLOCKER", "RESOLVED", "PROGRESS"]
    severity: Literal["CRITICAL", "HIGH", "MEDIUM"]
    effective_date: date
    summary: Text


class GuidedDraft(Wire):
    draft_id: Key
    detected_language: Language
    original_text: Text
    english_canonical: Text | None
    matched_project_id: Key | None
    matched_milestone_id: Key | None
    confidence: Annotated[float, Field(ge=0, le=1)]
    detected_issue_type: Issue
    recommended_form: Form
    target_officer: Officer | None
    prefilled_fields: Fields
    contradicts_green_register: bool


class Submit(Wire):
    draft: GuidedDraft
    confirm_ingest: bool


class Filing(Wire):
    status: Literal["INGESTED"]
    evidence_id: Annotated[int, Field(gt=0)]
    risk_recomputed: bool
    new_alert_triggered: bool


class Translate(Wire):
    text: Text
    target_language: Language


class Translation(Wire):
    target_language: Language
    translated_text: str
    numbers_preserved: bool
    translation_available: bool


class Inbound(Wire):
    channel: Channel
    sender_id: Key
    sender_name: Key
    message_text: Text
    language_hint: Hint
    auto_submit: Literal[False] = False
    review_date: date | None = None
    simulated: bool | None = None
    external_event_id: Key | None = None


    @field_validator("message_text")
    @classmethod
    def bounded_message(cls,value):
        return Intake.bounded_transcript(value)


class Reply(Wire):
    event_id: str
    intent: Intent
    reply_text: str
    reply_language: Language
    draft: GuidedDraft | None
    submission: None
    confirmation_path: str | None


class FeedItem(Wire):
    event_id: str
    received_at: datetime
    channel: Channel
    sender_name: str
    message_text: str
    intent: Intent
    reply_text: str
    draft_id: str | None
    matched_project_id: str | None
    status: Literal["DRAFTED", "SUBMITTED", "ANSWERED", "FAILED"]
    simulated: bool


class Feed(Wire):
    items: list[FeedItem]


class Firewall(Wire):
    injected_payload: str
    injection_detected: bool
    guard_triggered: list[Literal["INSTRUCTION", "local-evidence/1"]]
    blocked_claims: list[str]
    safe_verified_output: str
    original_blocker_preserved: bool
