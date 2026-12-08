"""The public configuration and immutable factual snapshots for weekly briefs."""
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.models.types import ReportState
from app.schemas.business import Freshness
from app.schemas.persistence import Digest, Id, Input
from app.schemas.risk_contracts import Amounts

Key = Annotated[str, StringConstraints(pattern=r"^[\w.-]{1,120}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ActionKey = Annotated[str, StringConstraints(pattern=r"^[\w./-]{1,160}$")]


class Scope(Input):
    kind: Literal["PORTFOLIO","DISTRICT","PROJECT","PRIORITIES"] = "PORTFOLIO"
    district: Annotated[str, StringConstraints(strip_whitespace=True,min_length=1,max_length=120)] | None = None
    project_ids: list[Key] = Field(default_factory=list,max_length=20)
    milestone_ids: list[Key] = Field(default_factory=list,max_length=20)
    risk_ids: list[Id] = Field(default_factory=list,max_length=20)

    @model_validator(mode="after")
    def applicable(self):
        requested = bool(self.project_ids or self.milestone_ids or self.risk_ids)
        valid = {
            "PORTFOLIO":not self.district and not requested,
            "DISTRICT":bool(self.district) and not requested,
            "PROJECT":not self.district and len(self.project_ids)==1 and not self.milestone_ids and not self.risk_ids,
            "PRIORITIES":not self.district and requested,
        }
        if not valid[self.kind]:
            raise ValueError("Scope inputs do not match the requested scope")
        for field in ("project_ids","milestone_ids","risk_ids"):
            setattr(self,field,sorted(set(getattr(self,field))))
        return self


class Configure(Input):
    scope: Scope = Field(default_factory=Scope)
    review_date: date | None = None
    risk_window_days: Annotated[int, Field(strict=True,ge=1,le=90)] | None = None
    priority_limit: Annotated[int, Field(strict=True,ge=1,le=3)] = 2


class Revise(Input):
    expected_sha256: Digest
    configuration: Configure | None = None
    selected_actions: list[ActionKey] | None = Field(default=None,max_length=200)
    commentary: Annotated[str, StringConstraints(strip_whitespace=True,max_length=240)] | None = None

    @field_validator("commentary")
    @classmethod
    def printable(cls,value):
        if value and not value.isprintable():
            raise ValueError("Use printable text")
        return value


class Approve(Input):
    expected_sha256: Digest
    approver_label: Label
    confirmed: Literal[True]

    @field_validator("approver_label")
    @classmethod
    def printable(cls,value):
        if not value.isprintable():
            raise ValueError("Use printable text")
        return value


class Source(Input):
    number: int
    evidence_id: int
    document_id: int
    filename: str
    source_type: Literal["PDF_PAGE","CSV_ROW","FIELD_TEXT"]
    ordinal: int
    version: int
    source_date: date | None
    project_id: str
    milestone_ids: list[str]
    roles: list[str]
    quotation: str | None = None
    source_field: str | None = None
    offsets: tuple[int,int] | None = None


class Action(Input):
    key: str
    text: str


class Finding(Input):
    key: str
    project_id: str
    milestone_id: str
    blocker_id: int
    classification: str
    decision_status: str
    issue: str
    register_status: str | None
    register_date: date | None
    inspection_date: date | None
    planned_date: date | None
    revised_date: date | None
    deadline: date | None
    days_remaining: int | None
    owner_role: str | None
    refs: list[int]
    actions: list[Action]


class Resolution(Input):
    project_id: str
    milestone_id: str
    issue: str
    date: date
    refs: list[int]


class Gap(Input):
    project_id: str
    milestone_id: str | None = None
    reason: str
    owner_role: str | None = None
    refs: list[int] = Field(default_factory=list)


class Progress(Input):
    scope: Literal["PROJECT","MILESTONE"]
    milestone_id: str
    percent: Decimal
    ref: int


class Finance(Amounts):
    project_id: str
    snapshot_id: int | None
    source_date: date | None
    coverage: str
    owner_role: str | None
    refs: list[int]
    progress: list[Progress]
    actions: list[Action]


class BriefFacts(Input):
    scope_label: str
    project_ids: list[str]
    milestones: int
    upcoming: int
    hidden_green: int
    insufficient: int
    overdue: int
    extraction_candidates: int
    totals: Amounts
    totals_scope: Literal["COMPLETE","KNOWN_DATA"]
    finances: list[Finance]
    findings: list[Finding]
    gaps: list[Gap]
    resolutions: list[Resolution]
    sources: list[Source]


class OfficerBriefContext(Input):
    principal: str
    persona: str
    jurisdiction: str
    level: str
    key: str
    case_id: int | None = None
    event_id: int | None = None
    finding: str | None = None
    owner: str | None = None
    next_action: str | None = None
    ack_due: str | None = None
    evidence_ids: list[int] = Field(default_factory=list)


class Snapshot(Input):
    officer: OfficerBriefContext | None = None
    provenance: Literal["SYSTEM_DEMO"] | None = None
    schema_version: Literal["weekly-brief/1"] = "weekly-brief/1"
    configuration: Configure
    review_date: date
    risk_window_days: int
    data_revision: str
    monitoring_revision: str
    monitoring: Freshness
    generated_at: datetime
    validation_ms: float
    facts: BriefFacts
    selected_actions: list[str]
    commentary: str = ""


class RevisionSummary(Input):
    report_id: int
    revision_id: int
    version: int
    state: ReportState
    review_date: date
    risk_window_days: int | None
    scope_label: str
    data_revision: str | None
    generated_at: datetime
    approved_at: datetime | None
    approver_label: str | None
    pdf_available: bool
    superseded: bool
    needs_refresh: bool


class Revision(RevisionSummary):
    snapshot: Snapshot
    sha256: Digest


class Artifact(Input):
    revision_id: int
    review_date: date
    sha256: Digest
    bytes: int
    pages: int
    render_ms: float | None
