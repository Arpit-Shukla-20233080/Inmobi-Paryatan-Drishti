from datetime import date
from typing import Annotated, Literal

from pydantic import Field, field_validator

from app.schemas.intelligence import Hint, Intake, Issue, Key, Language, Text, Wire
from app.schemas.persistence import Digest

Level = Literal["project", "city", "district", "state"]
Metric = Literal[
    "open_cases", "upcoming_milestones", "hidden_green_milestones", "approved_rupees", "spent_rupees"
]
FormCode = Literal["S01", "S11", "S12"]
Signal = Literal["PROGRESS", "OPEN_BLOCKER", "RESOLVED"]
RevisionNumber = Annotated[int, Field(strict=True, ge=1)]


class ProposedFields(Wire):
    form: FormCode | None = None
    category: Issue | None = None
    signal: Signal | None = None
    milestone: Key | None = None
    effective: date | None = None
    reported_amount_rupees: Annotated[int, Field(strict=True, ge=0, le=9007199254740991)] | None = None
    evidence_ids: list[Annotated[int, Field(gt=0)]] = Field(default_factory=list, max_length=20)


class NewDraft(Wire):
    project: Key
    text: Text
    language: Hint = "auto"
    fields: ProposedFields | None = None
    urgent_verification: bool = False
    submission_key: Key | None = None

    @field_validator("text")
    @classmethod
    def transcript_budget(cls, value):
        return Intake.bounded_transcript(value)


class Correction(Wire):
    revision: RevisionNumber
    fields: ProposedFields
    language: Language


class Confirm(Wire):
    revision: RevisionNumber
    confirmed: Literal[True]


class OfficerApproval(Wire):
    expected_sha256: Digest
    confirmed: Literal[True]


class Transition(Wire):
    expected_event: RevisionNumber
    action: Literal["acknowledge", "resolve", "refer"]
    confirmed: Literal[True] | None = None
    note: Annotated[str, Field(min_length=1, max_length=240)]


Topic = Literal["finding", "impact", "steps", "authority", "precedent", "finance", "sources", "unknown"]


class InvestigationIntent(Wire):
    topic: Topic


class MetricQuestion(Wire):
    level: Level
    key: Key
    metric: Metric | None = None
    question: Text | None = None
    language: Language = "en"
    case_id: Annotated[int, Field(gt=0)] | None = None
    conversation: bool = False
    previous_topic: Topic | None = None
    milestone_id: Key | None = None
    evidence_id: Annotated[int, Field(gt=0)] | None = None


class MetricIntent(Wire):
    metric: Metric | None
