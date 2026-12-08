from datetime import date, datetime
from pathlib import PurePosixPath, PureWindowsPath
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator, AfterValidator

from app.models.types import (
    AlertState, AssociationStatus, BlockerClassification, DocumentType, EvidenceRole,
    EvidenceType, ProcessingStatus, RegisterStatus, ReportState, RiskClassification, ValidationStatus,
)

Id = Annotated[int, Field(strict=True, gt=0)]
Ordinal = Annotated[int, Field(strict=True, gt=0)]
Money = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]
Digest = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Nonblank = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]


def relative_storage_ref(value: str) -> str:
    path = PurePosixPath(value)
    if not value or "\\" in value or ":" in value or path.is_absolute() or any(
        part in {"", ".", ".."} or PureWindowsPath(part).is_reserved() or part.endswith((" ", "."))
        or any(ord(char) < 32 or char in '<>"|?*' for char in part)
        for part in value.split("/")
    ):
        raise ValueError("Expected a safe, relative storage reference")
    return value


StorageRef = Annotated[str, AfterValidator(relative_storage_ref)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page(Input):
    limit: Annotated[int, Field(ge=1, le=100)] = 25
    offset: Annotated[int, Field(ge=0)] = 0


class ProjectCreate(Input):
    external_id: Name
    name: Nonblank
    district: str | None = None


class ProjectRead(ProjectCreate):
    model_config = ConfigDict(from_attributes=True)
    id: Id
    created_at: datetime
    updated_at: datetime


class MilestoneCreate(Input):
    external_id: Name
    project_id: Id


class MilestoneRead(MilestoneCreate):
    model_config = ConfigDict(from_attributes=True)
    id: Id
    created_at: datetime


class SourceDocumentCreate(Input):
    document_type: DocumentType
    original_filename: Annotated[str, StringConstraints(min_length=1, max_length=255, pattern=r"\S")]
    storage_ref: StorageRef
    sha256: Digest
    size_bytes: Money
    page_count: Ordinal | None = None
    processing_status: ProcessingStatus = ProcessingStatus.PENDING

    @model_validator(mode="after")
    def check_file_type(self) -> Self:
        filename = self.original_filename.casefold()
        suffix = {DocumentType.REGISTER_CSV: ".csv", DocumentType.INSPECTION_PDF: ".pdf", DocumentType.FIELD_REPORT: ".txt"}[self.document_type]
        forbidden = {"01_brief.pdf", "expected_flags.csv", "03_eval_questions.pdf", "var-07_review_brief.pdf"}
        if (
            PureWindowsPath(filename).name != filename or ":" in filename
            or not filename.endswith(suffix) or filename in forbidden
            or self.storage_ref.rsplit("/", 1)[-1].casefold() in forbidden
        ):
            raise ValueError("Expected a supported runtime source filename")
        if self.document_type != DocumentType.INSPECTION_PDF and self.page_count is not None:
            raise ValueError("Register CSV cannot have a page count")
        return self


class SourceDocumentRead(SourceDocumentCreate):
    model_config = ConfigDict(from_attributes=True)
    id: Id
    created_at: datetime


class SourceImportCreate(Input):
    document_id: Id | None = None
    version: Ordinal
    status: ProcessingStatus
    detail: str | None = None

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if self.document_id is None and self.status not in {ProcessingStatus.REJECTED, ProcessingStatus.FAILED}:
            raise ValueError("This import status requires a document")
        return self


class SourceImportRead(SourceImportCreate):
    model_config = ConfigDict(from_attributes=True)
    id: Id
    imported_at: datetime


class SourceEvidenceCreate(Input):
    document_id: Id
    evidence_type: EvidenceType
    ordinal: Ordinal
    row_values: dict[str, str] | None = None
    page_text: str | None = None
    content_sha256: Digest | None = None
    source_date: date | None = None
    validation_status: ValidationStatus = ValidationStatus.PENDING

    @model_validator(mode="after")
    def check_payload(self) -> Self:
        if self.evidence_type == EvidenceType.CSV_ROW:
            if not self.row_values or self.page_text is not None:
                raise ValueError("CSV evidence requires original row values only")
        elif self.row_values is not None or self.page_text is None:
            raise ValueError("PDF evidence requires original page text only")
        return self


class SourceEvidenceRead(SourceEvidenceCreate):
    model_config = ConfigDict(from_attributes=True)
    id: Id
    document_type: DocumentType
    recorded_at: datetime


class EvidenceAssociationCreate(Input):
    evidence_id: Id
    project_id: Id
    milestone_id: Id | None = None
    status: AssociationStatus


class EvidenceAssociationRead(EvidenceAssociationCreate):
    model_config = ConfigDict(from_attributes=True)
    id: Id


class EvidenceRef(Input):
    evidence_id: Id
    role: EvidenceRole
    excerpt: Nonblank | None = None


class EvidenceRefs(Input):
    evidence: tuple[EvidenceRef, ...] = ()

    @model_validator(mode="after")
    def unique_refs(self) -> Self:
        pairs = {(link.evidence_id, link.role) for link in self.evidence}
        if len(pairs) != len(self.evidence):
            raise ValueError("Evidence roles may be supplied once per source")
        return self


class FinancialValues(Input):
    project_id: Id
    import_id: Id
    source_effective_date: date
    approved_rupees: Money | None = None
    spent_rupees: Money | None = None


class FinancialSnapshotCreate(FinancialValues):
    evidence_ids: Annotated[tuple[Id, ...], Field(min_length=1)]


class FinancialSnapshotRead(FinancialValues):
    model_config = ConfigDict(from_attributes=True)
    id: Id
    recorded_at: datetime


class MilestoneSnapshotCreate(Input):
    approved_rupees: Money | None = None
    spent_rupees: Money | None = None
    milestone_id: Id
    import_id: Id
    source_evidence_id: Id
    original_description: Nonblank
    normalized_description: str | None = None
    milestone_type: str | None = None
    planned_due_date: date | None = None
    register_status: RegisterStatus = RegisterStatus.UNKNOWN
    owner_role: str | None = None
    source_effective_date: date
    revised_deadline: date | None = None
    revision_evidence_id: Id | None = None
    completed_on: date | None = None
    completion_evidence_id: Id | None = None

    @model_validator(mode="after")
    def check_date_provenance(self) -> Self:
        if (self.revised_deadline is None) != (self.revision_evidence_id is None) or (
            (self.completed_on is None) != (self.completion_evidence_id is None)
        ):
            raise ValueError("Revision and completion dates each require supporting evidence")
        return self


class MilestoneSnapshotRead(MilestoneSnapshotCreate):
    model_config = ConfigDict(from_attributes=True)
    id: Id
    recorded_at: datetime


class BlockerCreate(Input):
    project_id: Id
    milestone_id: Id
    description: Nonblank


class BlockerRead(BlockerCreate):
    model_config = ConfigDict(from_attributes=True)
    id: Id
    created_at: datetime


class BlockerEventValues(Input):
    blocker_id: Id | None = None
    project_id: Id | None = None
    milestone_id: Id | None = None
    classification: BlockerClassification
    source_effective_date: date | None = None
    source_evidence_id: Id
    supporting_excerpt: Nonblank
    extraction_model: str | None = None
    association_status: AssociationStatus = AssociationStatus.UNVERIFIED
    validation_status: ValidationStatus = ValidationStatus.PENDING

    @model_validator(mode="after")
    def check_scope(self) -> Self:
        verified = self.association_status == AssociationStatus.VERIFIED
        if (self.milestone_id is not None and self.project_id is None) or (
            verified and (self.project_id is None or self.milestone_id is None)
        ):
            raise ValueError("Verified associations require exact project and milestone scope")
        if self.blocker_id is not None and not verified:
            raise ValueError("Unverified or ambiguous events cannot attach to a blocker")
        if (
            self.classification in {BlockerClassification.OPEN, BlockerClassification.RESOLVED}
            and verified and self.validation_status == ValidationStatus.VERIFIED
            and self.blocker_id is None
        ):
            raise ValueError("Verified lifecycle transitions require a blocker identity")
        return self


class BlockerEventCreate(BlockerEventValues, EvidenceRefs):
    pass


class BlockerEventRead(BlockerEventValues):
    model_config = ConfigDict(from_attributes=True)
    id: Id
    recorded_at: datetime


class RiskAlertValues(Input):
    project_id: Id
    milestone_id: Id | None = None
    blocker_id: Id | None = None
    register_snapshot_id: Id | None = None
    classification: RiskClassification
    severity: str | None = None
    deadline: date | None = None
    days_remaining: int | None = None
    explanation: Nonblank
    follow_up: str | None = None
    owner_role: str | None = None
    review_date: date
    rule_version: Name

    @model_validator(mode="after")
    def check_alert(self) -> Self:
        if self.milestone_id is None and (self.blocker_id is not None or self.register_snapshot_id is not None):
            raise ValueError("Blocker and register snapshot require milestone scope")
        if self.classification in {RiskClassification.HIDDEN_HANDOVER_RISK, RiskClassification.OTHER_HANDOVER_RISK}:
            if any(value is None for value in (self.blocker_id, self.register_snapshot_id, self.deadline, self.days_remaining)):
                raise ValueError("Confirmed handover alerts require blocker, register snapshot and deadline")
        return self


class RiskAlertCreate(RiskAlertValues, EvidenceRefs):
    evidence: Annotated[tuple[EvidenceRef, ...], Field(min_length=1)]


class RiskAlertRead(RiskAlertValues):
    model_config = ConfigDict(from_attributes=True)
    id: Id
    context_key: Digest
    revision: Ordinal
    state: AlertState
    evaluated_at: datetime


class RiskFilter(Page):
    review_date: date | None = None
    classification: RiskClassification | None = None
    project_id: Id | None = None
    state: AlertState | None = None


class ReportCreate(Input):
    review_date: date


class ReportRead(ReportCreate):
    model_config = ConfigDict(from_attributes=True)
    id: Id
    created_at: datetime


class ReportRevisionCreate(EvidenceRefs):
    report_id: Id
    draft_content: Nonblank
    project_ids: Annotated[tuple[Id, ...], Field(min_length=1)]
    alert_ids: tuple[Id, ...] = ()


class ReportRevisionRead(Input):
    model_config = ConfigDict(from_attributes=True)
    id: Id
    report_id: Id
    version: Ordinal
    state: ReportState
    draft_content: str
    approved_content: str | None
    approved_sha256: Digest | None
    approved_at: datetime | None
    artifact_ref: StorageRef | None
    recorded_at: datetime


class AuditEventCreate(Input):
    event_type: Name
    entity_type: Name
    entity_identifier: Name | None = None
    outcome: Name
    details: dict[Literal["code", "request_id", "count", "duration_ms", "approver_label", "sha256", "bytes"],
                  str | int | bool | None] = Field(
        default_factory=dict
    )


class AuditEventRead(AuditEventCreate):
    model_config = ConfigDict(from_attributes=True)
    id: Id
    timestamp: datetime
