from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.records import (
    FinancialEvidence, Milestone, MilestoneSnapshot, Project, ProjectFinancialSnapshot, SourceEvidence, SourceImport,
)
from app.models.types import ProcessingStatus
from app.repositories.evidence import (
    HistoricalConflict, PersistenceConflict, add, register_evidence, require, scoped_evidence,
)
from app.schemas.persistence import (
    FinancialSnapshotCreate, MilestoneCreate, MilestoneSnapshotCreate, MilestoneSnapshotRead, Page, ProjectCreate,
)


def applicable(rows, values):
    """Rows are sorted by effective date descending, then stable ID ascending."""
    if not rows:
        return None
    latest = rows[0].source_effective_date
    contenders = [row for row in rows if row.source_effective_date == latest]
    first = values(contenders[0])
    if any(values(row) != first for row in contenders[1:]):
        raise HistoricalConflict(latest, tuple(row.id for row in contenders))
    return contenders[0]


class ProjectRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_or_create(self, data: ProjectCreate) -> Project:
        existing = self.by_external_id(data.external_id)
        return existing if existing is not None else add(self.session, Project, data.model_dump())

    def by_external_id(self, external_id: str) -> Project | None:
        return self.session.scalar(select(Project).where(Project.external_id == external_id))

    def list(self, page: Page) -> list[Project]:
        return list(self.session.scalars(select(Project).order_by(Project.external_id).limit(page.limit).offset(page.offset)))

    def milestones(self, project_id: int) -> list[Milestone]:
        return list(self.session.scalars(select(Milestone).filter_by(project_id=project_id).order_by(Milestone.external_id)))


class FinancialRepository:
    def __init__(self, session: Session):
        self.session = session

    def store_snapshot(self, data: FinancialSnapshotCreate) -> ProjectFinancialSnapshot:
        for evidence_id in set(data.evidence_ids):
            register_evidence(
                self.session, evidence_id, data.import_id, data.project_id, as_of=data.source_effective_date
            )
        fields = data.model_dump(exclude={"evidence_ids"})
        snapshot = self.session.scalar(select(ProjectFinancialSnapshot).filter_by(
            project_id=data.project_id, import_id=data.import_id, source_effective_date=data.source_effective_date,
        ))
        if snapshot:
            if (snapshot.approved_rupees, snapshot.spent_rupees) != (data.approved_rupees, data.spent_rupees):
                raise PersistenceConflict("Conflicting repeated project amounts within the same import and date")
        else:
            snapshot = add(self.session, ProjectFinancialSnapshot, fields)
        stored_ids = {link.evidence_id for link in snapshot.evidence_links}
        snapshot.evidence_links.extend(
            FinancialEvidence(evidence_id=evidence_id) for evidence_id in sorted(set(data.evidence_ids) - stored_ids)
        )
        self.session.flush()
        return snapshot

    def as_of(self, project_id: int, review_date: date) -> ProjectFinancialSnapshot | None:
        model = ProjectFinancialSnapshot
        rows = list(self.session.scalars(select(model).join(SourceImport, model.import_id == SourceImport.id).where(
            model.project_id == project_id, model.source_effective_date <= review_date,
            SourceImport.status == ProcessingStatus.SUCCEEDED,
        ).options(selectinload(model.evidence_links)).order_by(model.source_effective_date.desc(), model.id)))
        return applicable(rows, lambda row: (row.approved_rupees, row.spent_rupees))


class MilestoneRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_or_create(self, data: MilestoneCreate) -> Milestone:
        existing = self.by_external_id(data.external_id)
        if existing is None:
            return add(self.session, Milestone, data.model_dump())
        if existing.project_id != data.project_id:
            raise PersistenceConflict("Milestone identifier already belongs to another project")
        return existing

    def by_external_id(self, external_id: str) -> Milestone | None:
        return self.session.scalar(select(Milestone).where(Milestone.external_id == external_id))

    def for_project(self, project_id: int) -> list[Milestone]:
        return ProjectRepository(self.session).milestones(project_id)

    def store_snapshot(self, data: MilestoneSnapshotCreate) -> MilestoneSnapshot:
        milestone = require(self.session, Milestone, data.milestone_id)
        source = register_evidence(
            self.session, data.source_evidence_id, data.import_id, milestone.project_id, milestone.id,
        )
        if source.source_date is not None and source.source_date != data.source_effective_date:
            raise ValueError("Register snapshot must use the row's source-effective date")
        for evidence_id in (data.revision_evidence_id, data.completion_evidence_id):
            if evidence_id is not None:
                scoped_evidence(self.session, evidence_id, milestone.project_id, milestone.id)
        existing = self.session.scalar(select(MilestoneSnapshot).filter_by(
            milestone_id=data.milestone_id, import_id=data.import_id, source_effective_date=data.source_effective_date,
        ))
        fields = data.model_dump()
        if existing:
            if any(getattr(existing, key) != value for key, value in fields.items()):
                raise PersistenceConflict("Incompatible milestone snapshot within the same import and date")
            return existing
        return add(self.session, MilestoneSnapshot, fields)

    def as_of(self, milestone_id: int, review_date: date) -> MilestoneSnapshotRead | None:
        model = MilestoneSnapshot
        rows = list(self.session.scalars(select(model).join(SourceImport, model.import_id == SourceImport.id).where(
            model.milestone_id == milestone_id, model.source_effective_date <= review_date,
            SourceImport.status == ProcessingStatus.SUCCEEDED,
        ).order_by(model.source_effective_date.desc(), model.id)))
        if not rows:
            return None
        latest = rows[0].source_effective_date
        views = [self._as_of_view(row, review_date) for row in rows if row.source_effective_date == latest]
        reference_fields = {
            "id", "import_id", "recorded_at", "source_evidence_id", "revision_evidence_id", "completion_evidence_id",
        }
        return applicable(views, lambda view: view.model_dump(exclude=reference_fields))

    def _as_of_view(self, row: MilestoneSnapshot, review_date: date) -> MilestoneSnapshotRead:
        updates = {}
        for field, evidence_field in (("revised_deadline", "revision_evidence_id"), ("completed_on", "completion_evidence_id")):
            evidence_id = getattr(row, evidence_field)
            if evidence_id is not None:
                evidence_date = require(self.session, SourceEvidence, evidence_id).source_date
                if evidence_date is None or evidence_date > review_date or (
                    field == "completed_on" and row.completed_on > review_date
                ):
                    updates.update({field: None, evidence_field: None})
        return MilestoneSnapshotRead.model_validate(row).model_copy(update=updates)
