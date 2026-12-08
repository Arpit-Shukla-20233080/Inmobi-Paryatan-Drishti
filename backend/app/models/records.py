from datetime import date, datetime

from sqlalchemy import (
    BigInteger, CheckConstraint, Date, Enum, ForeignKey, ForeignKeyConstraint,
    Index, Integer, JSON, MetaData, String, Text, UniqueConstraint, text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.models.types import (
    AlertState, AssociationStatus, BlockerClassification, DocumentType, EvidenceRole,
    EvidenceType, ProcessingStatus, RegisterStatus, ReportState, RiskClassification,
    UTCDateTime, ValidationStatus, utc_now,
)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_name)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    })


def choices(enum_type, name):
    return Enum(enum_type, native_enum=False, create_constraint=True, validate_strings=True, name=name)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(String(120), unique=True)
    name: Mapped[str] = mapped_column(Text)
    district: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)

    milestones: Mapped[list["Milestone"]] = relationship(
        back_populates="project", passive_deletes="all", order_by="Milestone.external_id"
    )


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    job_type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30), index=True)
    review_date: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    attempted_count: Mapped[int] = mapped_column(default=0)
    current_stage: Mapped[str | None] = mapped_column(String(20))
    files: Mapped[list] = mapped_column(JSON)
    column_mapping: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    affected_project_ids: Mapped[list] = mapped_column(JSON, default=list)
    stage_results: Mapped[dict] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(80))
    retryable: Mapped[bool] = mapped_column(default=False)
    processing_version: Mapped[str] = mapped_column(String(40), default="source-pipeline/1")


class Milestone(Base):
    __tablename__ = "milestones"
    __table_args__ = (UniqueConstraint("id", "project_id", name="uq_milestone_scope"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(String(120), unique=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)

    project: Mapped[Project] = relationship(back_populates="milestones")


class FieldDraft(Base):
    __tablename__ = "field_drafts"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    review_date: Mapped[date]
    request: Mapped[dict] = mapped_column(JSON)
    draft: Mapped[dict] = mapped_column(JSON)
    filing: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class ChannelEvent(Base):
    __tablename__ = "channel_events"
    __table_args__ = (UniqueConstraint("channel", "simulated", "external_event_id"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    channel: Mapped[str] = mapped_column(String(12))
    simulated: Mapped[bool]
    external_event_id: Mapped[str | None] = mapped_column(String(120))
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    review_date: Mapped[date]
    reply: Mapped[dict] = mapped_column(JSON)
    feed_item: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    draft_id: Mapped[str | None] = mapped_column(ForeignKey("field_drafts.id"))


class SourceDocument(Base):
    __tablename__ = "source_documents"
    __table_args__ = (
        UniqueConstraint("id", "document_type", name="uq_document_type_scope"),
        CheckConstraint("length(sha256) = 64 AND sha256 = lower(sha256)", name="sha256"),
        CheckConstraint("size_bytes >= 0", name="size_nonnegative"),
        CheckConstraint(
            "(document_type IN ('REGISTER_CSV', 'FIELD_REPORT') AND page_count IS NULL) OR "
            "(document_type = 'INSPECTION_PDF' AND (page_count IS NULL OR page_count >= 1))",
            name="page_count_by_type",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    document_type: Mapped[DocumentType] = mapped_column(choices(DocumentType, "document_type"))
    original_filename: Mapped[str] = mapped_column(Text)
    storage_ref: Mapped[str] = mapped_column(Text, unique=True)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    page_count: Mapped[int | None]
    processing_status: Mapped[ProcessingStatus] = mapped_column(
        choices(ProcessingStatus, "processing_status"), default=ProcessingStatus.PENDING
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)


class SourceImport(Base):
    __tablename__ = "source_imports"
    __table_args__ = (
        UniqueConstraint("document_id", "version", name="uq_import_document_version"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "document_id IS NOT NULL OR status IN ('FAILED', 'REJECTED')", name="document_required"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int | None] = mapped_column(ForeignKey("source_documents.id"))
    version: Mapped[int]
    status: Mapped[ProcessingStatus] = mapped_column(choices(ProcessingStatus, "status"))
    imported_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    detail: Mapped[str | None] = mapped_column(Text)

    document: Mapped[SourceDocument | None] = relationship()


class SourceEvidence(Base):
    __tablename__ = "source_evidence"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "document_type"], ["source_documents.id", "source_documents.document_type"]
        ),
        UniqueConstraint("document_id", "ordinal", name="uq_source_evidence_location"),
        CheckConstraint("ordinal >= 1 AND ordinal = CAST(ordinal AS INTEGER)", name="ordinal_positive"),
        CheckConstraint(
            "(evidence_type = 'CSV_ROW' AND document_type = 'REGISTER_CSV' "
            "AND row_values IS NOT NULL AND page_text IS NULL) OR "
            "(evidence_type = 'PDF_PAGE' AND document_type = 'INSPECTION_PDF' "
            "AND row_values IS NULL AND page_text IS NOT NULL) OR "
            "(evidence_type = 'FIELD_TEXT' AND document_type = 'FIELD_REPORT' AND ordinal = 1 "
            "AND row_values IS NULL AND page_text IS NOT NULL)", name="type_and_payload",
        ),
        CheckConstraint("content_sha256 IS NULL OR length(content_sha256) = 64", name="content_sha256"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int]
    document_type: Mapped[DocumentType] = mapped_column(choices(DocumentType, "document_type"))
    evidence_type: Mapped[EvidenceType] = mapped_column(choices(EvidenceType, "evidence_type"))
    ordinal: Mapped[int]
    row_values: Mapped[dict[str, str] | None] = mapped_column(JSON(none_as_null=True))
    page_text: Mapped[str | None] = mapped_column(Text)
    content_sha256: Mapped[str | None] = mapped_column(String(64))
    source_date: Mapped[date | None] = mapped_column(Date)
    validation_status: Mapped[ValidationStatus] = mapped_column(choices(ValidationStatus, "validation_status"))
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)

    document: Mapped[SourceDocument] = relationship()


class EvidenceAssociation(Base):
    __tablename__ = "evidence_associations"
    __table_args__ = (
        ForeignKeyConstraint(["milestone_id", "project_id"], ["milestones.id", "milestones.project_id"]),
        UniqueConstraint("evidence_id", "project_id", "milestone_id", name="uq_evidence_scope"),
        Index("ix_evidence_scope_project_milestone", "project_id", "milestone_id", "status"),
        Index("uq_evidence_project_only", "evidence_id", "project_id", unique=True,
              sqlite_where=text("milestone_id IS NULL"), postgresql_where=text("milestone_id IS NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("source_evidence.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    milestone_id: Mapped[int | None]
    status: Mapped[AssociationStatus] = mapped_column(choices(AssociationStatus, "status"))

    evidence: Mapped[SourceEvidence] = relationship()


class ProjectFinancialSnapshot(Base):
    __tablename__ = "project_financial_snapshots"
    __table_args__ = (
        UniqueConstraint("project_id", "source_effective_date", "import_id", name="uq_financial_version"),
        CheckConstraint("approved_rupees IS NULL OR (approved_rupees >= 0 AND "
                        "approved_rupees = CAST(approved_rupees AS BIGINT))", name="approved_nonnegative"),
        CheckConstraint("spent_rupees IS NULL OR (spent_rupees >= 0 AND "
                        "spent_rupees = CAST(spent_rupees AS BIGINT))", name="spent_nonnegative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    import_id: Mapped[int] = mapped_column(ForeignKey("source_imports.id"))
    source_effective_date: Mapped[date] = mapped_column(Date)
    approved_rupees: Mapped[int | None] = mapped_column(BigInteger)
    spent_rupees: Mapped[int | None] = mapped_column(BigInteger)
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)

    evidence_links: Mapped[list["FinancialEvidence"]] = relationship()


class FinancialEvidence(Base):
    __tablename__ = "financial_evidence"

    snapshot_id: Mapped[int] = mapped_column(ForeignKey("project_financial_snapshots.id"), primary_key=True)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("source_evidence.id"), primary_key=True)

    evidence: Mapped[SourceEvidence] = relationship()


class MilestoneSnapshot(Base):
    approved_rupees: Mapped[int | None] = mapped_column(BigInteger)
    spent_rupees: Mapped[int | None] = mapped_column(BigInteger)
    __tablename__ = "milestone_register_snapshots"
    __table_args__ = (
        UniqueConstraint("milestone_id", "source_effective_date", "import_id", name="uq_milestone_version"),
        UniqueConstraint("id", "milestone_id", name="uq_register_snapshot_scope"),
        CheckConstraint(
            "(revised_deadline IS NULL) = (revision_evidence_id IS NULL) AND "
            "(completed_on IS NULL) = (completion_evidence_id IS NULL)", name="date_provenance"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    milestone_id: Mapped[int] = mapped_column(ForeignKey("milestones.id"))
    import_id: Mapped[int] = mapped_column(ForeignKey("source_imports.id"))
    source_evidence_id: Mapped[int] = mapped_column(ForeignKey("source_evidence.id"))
    original_description: Mapped[str] = mapped_column(Text)
    normalized_description: Mapped[str | None] = mapped_column(Text)
    milestone_type: Mapped[str | None] = mapped_column(String(80))
    planned_due_date: Mapped[date | None] = mapped_column(Date)
    register_status: Mapped[RegisterStatus] = mapped_column(choices(RegisterStatus, "register_status"))
    owner_role: Mapped[str | None] = mapped_column(Text)
    source_effective_date: Mapped[date] = mapped_column(Date)
    revised_deadline: Mapped[date | None] = mapped_column(Date)
    revision_evidence_id: Mapped[int | None] = mapped_column(ForeignKey("source_evidence.id"))
    completed_on: Mapped[date | None] = mapped_column(Date)
    completion_evidence_id: Mapped[int | None] = mapped_column(ForeignKey("source_evidence.id"))
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)

    source_evidence: Mapped[SourceEvidence] = relationship(foreign_keys=[source_evidence_id])


class Blocker(Base):
    __tablename__ = "blockers"
    __table_args__ = (
        ForeignKeyConstraint(["milestone_id", "project_id"], ["milestones.id", "milestones.project_id"]),
        UniqueConstraint("id", "project_id", "milestone_id", name="uq_blocker_scope"),
        Index("ix_blockers_scope", "project_id", "milestone_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    milestone_id: Mapped[int]
    description: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)


class BlockerEvent(Base):
    __tablename__ = "blocker_events"
    __table_args__ = (
        ForeignKeyConstraint(["milestone_id", "project_id"], ["milestones.id", "milestones.project_id"]),
        ForeignKeyConstraint(
            ["blocker_id", "project_id", "milestone_id"], ["blockers.id", "blockers.project_id", "blockers.milestone_id"]
        ),
        CheckConstraint("milestone_id IS NULL OR project_id IS NOT NULL", name="milestone_scope"),
        CheckConstraint(
            "blocker_id IS NULL OR (project_id IS NOT NULL AND milestone_id IS NOT NULL "
            "AND association_status = 'VERIFIED')", name="blocker_scope",
        ),
        CheckConstraint(
            "association_status <> 'VERIFIED' OR (project_id IS NOT NULL AND milestone_id IS NOT NULL)",
            name="verified_scope",
        ),
        CheckConstraint(
            "classification NOT IN ('OPEN', 'RESOLVED') OR validation_status <> 'VERIFIED' "
            "OR association_status <> 'VERIFIED' OR blocker_id IS NOT NULL", name="verified_transition",
        ),
        Index("ix_blocker_events_history", "blocker_id", "source_effective_date"),
        Index("ix_blocker_events_milestone_history", "project_id", "milestone_id", "source_effective_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    blocker_id: Mapped[int | None]
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"))
    milestone_id: Mapped[int | None]
    classification: Mapped[BlockerClassification] = mapped_column(choices(BlockerClassification, "classification"))
    source_effective_date: Mapped[date | None] = mapped_column(Date)
    source_evidence_id: Mapped[int] = mapped_column(ForeignKey("source_evidence.id"))
    supporting_excerpt: Mapped[str] = mapped_column(Text)
    extraction_model: Mapped[str | None] = mapped_column(String(160))
    validation_status: Mapped[ValidationStatus] = mapped_column(choices(ValidationStatus, "validation_status"))
    association_status: Mapped[AssociationStatus] = mapped_column(choices(AssociationStatus, "association_status"))
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)

    source_evidence: Mapped[SourceEvidence] = relationship()
    evidence_links: Mapped[list["EventEvidence"]] = relationship()


class EventEvidence(Base):
    __tablename__ = "blocker_event_evidence"

    event_id: Mapped[int] = mapped_column(ForeignKey("blocker_events.id"), primary_key=True)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("source_evidence.id"), primary_key=True)
    role: Mapped[EvidenceRole] = mapped_column(choices(EvidenceRole, "role"), primary_key=True)
    excerpt: Mapped[str | None] = mapped_column(Text)

    evidence: Mapped[SourceEvidence] = relationship()


class RiskAlert(Base):
    __tablename__ = "risk_alerts"
    __table_args__ = (
        ForeignKeyConstraint(["milestone_id", "project_id"], ["milestones.id", "milestones.project_id"]),
        ForeignKeyConstraint(
            ["blocker_id", "project_id", "milestone_id"], ["blockers.id", "blockers.project_id", "blockers.milestone_id"]
        ),
        ForeignKeyConstraint(
            ["register_snapshot_id", "milestone_id"], ["milestone_register_snapshots.id", "milestone_register_snapshots.milestone_id"]
        ),
        CheckConstraint(
            "milestone_id IS NOT NULL OR (blocker_id IS NULL AND register_snapshot_id IS NULL)",
            name="require_milestone_scope",
        ),
        CheckConstraint(
            "classification NOT IN ('HIDDEN_HANDOVER_RISK', 'OTHER_HANDOVER_RISK') OR "
            "(blocker_id IS NOT NULL AND deadline IS NOT NULL AND days_remaining IS NOT NULL "
            "AND register_snapshot_id IS NOT NULL)", name="handover_support",
        ),
        CheckConstraint("revision >= 1", name="revision_positive"),
        UniqueConstraint("context_key", "revision", name="uq_alert_revision"),
        Index("uq_alert_active_context", "context_key", unique=True,
              sqlite_where=text("state = 'ACTIVE'"), postgresql_where=text("state = 'ACTIVE'")),
        Index("ix_risk_alerts_review_classification", "review_date", "classification"),
        Index("ix_risk_alerts_scope", "project_id", "milestone_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    milestone_id: Mapped[int | None]
    blocker_id: Mapped[int | None]
    register_snapshot_id: Mapped[int | None]
    classification: Mapped[RiskClassification] = mapped_column(choices(RiskClassification, "classification"))
    severity: Mapped[str | None] = mapped_column(String(40))
    deadline: Mapped[date | None] = mapped_column(Date)
    days_remaining: Mapped[int | None]
    explanation: Mapped[str] = mapped_column(Text)
    follow_up: Mapped[str | None] = mapped_column(Text)
    owner_role: Mapped[str | None] = mapped_column(Text)
    review_date: Mapped[date] = mapped_column(Date)
    rule_version: Mapped[str] = mapped_column(String(80))
    evaluated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    state: Mapped[AlertState] = mapped_column(choices(AlertState, "state"))
    context_key: Mapped[str] = mapped_column(String(64))
    revision: Mapped[int]

    register_snapshot: Mapped[MilestoneSnapshot | None] = relationship()
    evidence_links: Mapped[list["AlertEvidence"]] = relationship()


class AlertEvidence(Base):
    __tablename__ = "risk_alert_evidence"

    alert_id: Mapped[int] = mapped_column(ForeignKey("risk_alerts.id"), primary_key=True)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("source_evidence.id"), primary_key=True)
    role: Mapped[EvidenceRole] = mapped_column(choices(EvidenceRole, "role"), primary_key=True)
    excerpt: Mapped[str | None] = mapped_column(Text)

    evidence: Mapped[SourceEvidence] = relationship()


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    review_date: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)

    revisions: Mapped[list["ReportRevision"]] = relationship()


class ReportRevision(Base):
    __tablename__ = "report_revisions"
    __table_args__ = (
        UniqueConstraint("report_id", "version", name="uq_report_revision"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "(approved_content IS NULL AND approved_at IS NULL AND approved_sha256 IS NULL AND artifact_ref IS NULL "
            "AND state IN ('DRAFT', 'ARCHIVED')) OR "
            "(approved_content IS NOT NULL AND approved_at IS NOT NULL AND approved_sha256 IS NOT NULL "
            "AND length(approved_sha256) = 64 AND state IN ('APPROVED', 'ARCHIVED'))", name="approval_snapshot"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id"))
    version: Mapped[int]
    state: Mapped[ReportState] = mapped_column(choices(ReportState, "state"))
    draft_content: Mapped[str] = mapped_column(Text)
    approved_content: Mapped[str | None] = mapped_column(Text)
    approved_sha256: Mapped[str | None] = mapped_column(String(64))
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    artifact_ref: Mapped[str | None] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)

    project_links: Mapped[list["ReportProject"]] = relationship()
    alert_links: Mapped[list["ReportAlert"]] = relationship()
    evidence_links: Mapped[list["ReportEvidence"]] = relationship()


class ReportProject(Base):
    __tablename__ = "report_projects"

    revision_id: Mapped[int] = mapped_column(ForeignKey("report_revisions.id"), primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), primary_key=True)


class ReportAlert(Base):
    __tablename__ = "report_alerts"

    revision_id: Mapped[int] = mapped_column(ForeignKey("report_revisions.id"), primary_key=True)
    alert_id: Mapped[int] = mapped_column(ForeignKey("risk_alerts.id"), primary_key=True)


class ReportEvidence(Base):
    __tablename__ = "report_evidence"

    revision_id: Mapped[int] = mapped_column(ForeignKey("report_revisions.id"), primary_key=True)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("source_evidence.id"), primary_key=True)
    role: Mapped[EvidenceRole] = mapped_column(choices(EvidenceRole, "role"), primary_key=True)
    excerpt: Mapped[str | None] = mapped_column(Text)

    evidence: Mapped[SourceEvidence] = relationship()


class ExtractionAttempt(Base):
    __tablename__ = "extraction_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("source_evidence.id"), index=True)
    model: Mapped[str] = mapped_column(String(160))
    prompt_version: Mapped[str] = mapped_column(String(80))
    schema_version: Mapped[str] = mapped_column(String(80))
    state: Mapped[str] = mapped_column(String(40))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    result: Mapped[dict] = mapped_column(JSON, default=dict)


class BlockerReconciliation(Base):
    __tablename__ = "blocker_reconciliations"
    __table_args__ = (Index("ix_blocker_reconciliations_observation", "observation_id", "extraction_attempt_id", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    observation_id: Mapped[int] = mapped_column(ForeignKey("blocker_events.id"))
    extraction_attempt_id: Mapped[int] = mapped_column(ForeignKey("extraction_attempts.id"))
    blocker_id: Mapped[int | None] = mapped_column(ForeignKey("blockers.id"), index=True)
    version: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(40))
    details: Mapped[dict] = mapped_column(JSON)
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)


class MonitoringEvaluation(Base):
    __tablename__ = "monitoring_evaluations"
    __table_args__ = (Index("ix_monitoring_evaluation_context", "scope", "review_date", "rule_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    scope: Mapped[str] = mapped_column(String(80))
    review_date: Mapped[date] = mapped_column(Date)
    rule_version: Mapped[str] = mapped_column(String(80))
    result: Mapped[dict] = mapped_column(JSON)
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_type: Mapped[str] = mapped_column(String(100))
    entity_type: Mapped[str] = mapped_column(String(100))
    entity_identifier: Mapped[str | None] = mapped_column(String(120))
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, index=True)
    outcome: Mapped[str] = mapped_column(String(80))
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class AgentAction(Base):
    """Governed AI-staged actions awaiting or recording officer approval."""

    __tablename__ = "agent_actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    action_key: Mapped[str] = mapped_column(String(160), unique=True)
    action_type: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(30), index=True, default="PENDING_APPROVAL")
    trigger_source: Mapped[str] = mapped_column(String(40), default="COPILOT")
    project_id: Mapped[str | None] = mapped_column(String(120), index=True)
    milestone_id: Mapped[str | None] = mapped_column(String(120))
    district: Mapped[str | None] = mapped_column(String(120), index=True)
    owner_role: Mapped[str | None] = mapped_column(Text)
    review_date: Mapped[date] = mapped_column(Date)
    priority: Mapped[str] = mapped_column(String(20), default="HIGH")
    title: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    result_data: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_by_model: Mapped[str] = mapped_column(String(160), default="agent")
    approved_by: Mapped[str | None] = mapped_column(String(120))
    decision_note: Mapped[str | None] = mapped_column(Text)
    data_revision: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class FollowUpTask(Base):
    """Tracked site verification or compliance tasks created by approved agent actions."""

    __tablename__ = "follow_up_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_key: Mapped[str] = mapped_column(String(160), unique=True)
    project_id: Mapped[str] = mapped_column(String(120), index=True)
    milestone_id: Mapped[str | None] = mapped_column(String(120))
    district: Mapped[str | None] = mapped_column(String(120), index=True)
    owner_role: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    due_date: Mapped[date | None] = mapped_column(Date)
    priority: Mapped[str] = mapped_column(String(20), default="HIGH")
    status: Mapped[str] = mapped_column(String(30), index=True, default="OPEN")
    source_action_id: Mapped[int | None] = mapped_column(ForeignKey("agent_actions.id"))
    evidence_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)


def ensure_agent_tables(engine) -> None:
    """Ensure agent governance tables exist on already-initialized SQLite databases."""
    from sqlalchemy import inspect

    if not inspect(engine).has_table("projects"):
        return
    Base.metadata.create_all(engine, tables=[AgentAction.__table__, FollowUpTask.__table__], checkfirst=True)
