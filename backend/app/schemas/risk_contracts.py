from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.linking_contracts import Citation, Decision


class SourceRef(Citation):
    role: str
    import_version: int | None = None
    fields: dict[str, str] = Field(default_factory=dict)


class CoverageIssue(BaseModel):
    reason: str
    evidence_id: int | None = None
    attempt_id: int | None = None
    review_candidate: bool = False
    candidate: dict | None = None
    pending: bool = False


class BlockerState(BaseModel):
    blocker_id: int
    issue: str
    state: Literal["OPEN", "RESOLVED", "CONFLICT", "UNKNOWN"]
    observations: list[Decision]
    active_inspection_date: date | None = None


class PhysicalProgress(BaseModel):
    percent: Decimal
    scope: Literal["MILESTONE", "PROJECT"]
    citation: SourceRef


class MilestoneDecision(BaseModel):
    project_id: str
    milestone_id: str
    review_date: date
    rule_version: str
    milestone_name: str | None = None
    handover: bool | None = None
    register_snapshot_id: int | None = None
    register_update: date | None = None
    original_register_status: str | None = None
    derived_monitoring_status: str = "NO_CONFIRMED_RISK"
    decision_status: str = "NO_CONFIRMED_RISK"
    planned_due_date: date | None = None
    revised_due_date: date | None = None
    effective_due_date: date | None = None
    days_remaining: int | None = None
    completion: str = "UNVERIFIED"
    upcoming_handover_flag: bool = False
    hidden_green_contradiction: bool = False
    overdue_flag: bool = False
    effective_open_blocker_ids: list[int] = Field(default_factory=list)
    resolved_blocker_ids: list[int] = Field(default_factory=list)
    blockers: list[BlockerState] = Field(default_factory=list)
    evidence_coverage_status: str = "COMPLETE"
    coverage_issues: list[CoverageIssue] = Field(default_factory=list)
    applicable_rule_ids: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    citations: list[SourceRef] = Field(default_factory=list)
    responsible_owner_role: str | None = None
    suggested_next_actions: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    physical_progress: PhysicalProgress | None = None


class Amounts(BaseModel):
    approved_rupees: int | None
    spent_rupees: int | None
    remaining_rupees: int | None
    overrun_rupees: int | None
    utilization_pct: Decimal | None


class ProjectFinance(Amounts):
    project_id: str
    snapshot_id: int | None
    source_date: date | None
    coverage: str
    citations: list[SourceRef] = Field(default_factory=list)
    responsible_owner_role: str | None = None
    physical_progress: list[PhysicalProgress] = Field(default_factory=list)
    spend_minus_progress_points: Decimal | None = None

