from hashlib import sha256

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.records import AuditEvent, Project, Report, ReportAlert, ReportEvidence, ReportProject, ReportRevision, RiskAlert
from app.models.types import ReportState, utc_now
from app.repositories.evidence import PersistenceConflict, add, require, scoped_evidence
from app.schemas.persistence import AuditEventCreate, Digest, Page, ReportCreate, ReportRevisionCreate, StorageRef

from pydantic import TypeAdapter


class ReportRepository:
    def __init__(self, session: Session):
        self.session = session

    def create(self, data: ReportCreate) -> Report:
        return add(self.session, Report, data.model_dump())

    def get(self, report_id: int) -> Report | None:
        return self.session.get(Report, report_id)

    def get_revision(self, revision_id: int) -> ReportRevision | None:
        return self.session.get(ReportRevision, revision_id)

    def add_revision(self, data: ReportRevisionCreate) -> ReportRevision:
        report = require(self.session, Report, data.report_id)
        projects = set(data.project_ids)
        alerts = set(data.alert_ids)
        for project_id in projects:
            require(self.session, Project, project_id)
        for alert_id in alerts:
            alert = require(self.session, RiskAlert, alert_id)
            if alert.project_id not in projects or alert.review_date != report.review_date:
                raise ValueError("Report alert must match a selected project and the report review date")
        for ref in data.evidence:
            for project_id in projects:
                try:
                    scoped_evidence(self.session, ref.evidence_id, project_id, as_of=report.review_date)
                except ValueError:
                    continue
                break
            else:
                raise ValueError("Report evidence is outside the selected projects or review date")
        version = self.session.scalar(select(func.max(ReportRevision.version)).filter_by(report_id=report.id))
        row = ReportRevision(
            report_id=report.id, version=(version or 0) + 1, state=ReportState.DRAFT, draft_content=data.draft_content,
        )
        row.project_links = [ReportProject(project_id=project_id) for project_id in sorted(projects)]
        row.alert_links = [ReportAlert(alert_id=alert_id) for alert_id in sorted(alerts)]
        row.evidence_links = [ReportEvidence(**link.model_dump()) for link in data.evidence]
        self.session.add(row)
        self.session.flush()
        return row

    def record_approval(self, revision_id: int, expected_sha256: str) -> ReportRevision:
        expected_sha256 = TypeAdapter(Digest).validate_python(expected_sha256)
        row = require(self.session, ReportRevision, revision_id)
        digest = sha256(row.draft_content.encode("utf-8")).hexdigest()
        if expected_sha256 != digest:
            raise PersistenceConflict("Approval does not match the reviewed draft")
        if row.state == ReportState.APPROVED:
            return row
        if row.state != ReportState.DRAFT:
            raise PersistenceConflict("Only a draft can receive approval")
        row.approved_content = row.draft_content
        row.approved_sha256 = digest
        row.approved_at = utc_now()
        row.state = ReportState.APPROVED
        self.session.flush()
        return row

    def set_artifact(self, revision_id: int, storage_ref: str) -> ReportRevision:
        row = require(self.session, ReportRevision, revision_id)
        if row.approved_at is None:
            raise PersistenceConflict("Artifact requires an approved revision")
        ref = TypeAdapter(StorageRef).validate_python(storage_ref)
        if row.artifact_ref not in (None, ref):
            raise PersistenceConflict("Approved revision already has an artifact reference")
        row.artifact_ref = ref
        self.session.flush()
        return row


class AuditRepository:
    def __init__(self, session: Session):
        self.session = session

    def record(self, data: AuditEventCreate) -> AuditEvent:
        return add(self.session, AuditEvent, data.model_dump())

    def get(self, event_id: int) -> AuditEvent | None:
        return self.session.get(AuditEvent, event_id)

    def list(self, page: Page) -> list[AuditEvent]:
        return list(self.session.scalars(select(AuditEvent).order_by(AuditEvent.timestamp.desc(), AuditEvent.id.desc())
                                         .limit(page.limit).offset(page.offset)))
