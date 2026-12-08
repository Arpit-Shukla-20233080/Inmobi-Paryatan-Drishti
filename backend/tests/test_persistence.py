from datetime import date, timedelta, timezone
from hashlib import sha256
from pathlib import Path

from alembic import command
from alembic.config import Config
import pytest
from pydantic import ValidationError
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.models import Base
from app.models.records import (
    Blocker, EvidenceAssociation, Milestone, Project, ProjectFinancialSnapshot, ReportEvidence, RiskAlert, SourceEvidence,
)
from app.models.types import ProcessingStatus, RiskClassification
from app.repositories.evidence import HistoricalConflict, PersistenceConflict, SourceRepository
from app.repositories.monitoring import BlockerRepository, RiskRepository
from app.repositories.register import FinancialRepository, MilestoneRepository, ProjectRepository
from app.repositories.reports import AuditRepository, ReportRepository
from app.schemas.persistence import (
    AuditEventCreate, BlockerCreate, BlockerEventCreate, EvidenceAssociationCreate, EvidenceRef, FinancialSnapshotCreate,
    MilestoneCreate, MilestoneSnapshotCreate, Page, ProjectCreate, ReportCreate, ReportRevisionCreate, RiskAlertCreate,
    RiskFilter, SourceDocumentCreate, SourceEvidenceCreate, SourceImportCreate,
)

DAY = date(2025, 1, 10)
YESTERDAY = DAY - timedelta(days=1)
TOMORROW = DAY + timedelta(days=1)


@pytest.fixture
def database(tmp_path, monkeypatch):
    settings = Settings(_env_file=None, storage_root=tmp_path, database_url=None)
    monkeypatch.setenv("DATABASE_URL", settings.sqlite_url.render_as_string(hide_password=False))
    engine = create_sqlite_engine(settings.sqlite_url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    yield engine, config
    engine.dispose()


@pytest.fixture
def session(database):
    engine, config = database
    command.upgrade(config, "head")
    with Session(engine) as connection:
        with connection.begin():
            yield connection


class Records:
    """Independent fixtures. No submitted data is read by these tests."""

    def __init__(self, session):
        self.session = session
        self.projects = ProjectRepository(session)
        self.milestones = MilestoneRepository(session)
        self.sources = SourceRepository(session)
        self.project = self.projects.get_or_create(ProjectCreate(external_id="T1", name="Test Project"))
        self.first = self.milestones.get_or_create(MilestoneCreate(external_id="T1-1", project_id=self.project.id))
        self.second = self.milestones.get_or_create(MilestoneCreate(external_id="T1-2", project_id=self.project.id))

    def document(self, key, *, pdf=False):
        ext = "pdf" if pdf else "csv"
        return self.sources.store_document(SourceDocumentCreate(
            document_type="INSPECTION_PDF" if pdf else "REGISTER_CSV", original_filename=f"{key}.{ext}",
            storage_ref=f"sources/{key}.{ext}", sha256=sha256(key.encode()).hexdigest(), size_bytes=20,
            page_count=3 if pdf else None,
        ))

    def row(self, document, milestone, ordinal=1, source_date=DAY, status="Green"):
        return self.source(document, milestone, ordinal, source_date, row_values={
            "milestone_id": milestone.external_id, "status": status, "milestone": "Test handover",
        })

    def page(self, document, milestone, ordinal=1, source_date=DAY):
        return self.source(document, milestone, ordinal, source_date, page_text="Independent evidence")

    def source(self, document, milestone, ordinal, source_date, **payload):
        row = self.sources.store_evidence(SourceEvidenceCreate(
            document_id=document.id, evidence_type="PDF_PAGE" if "page_text" in payload else "CSV_ROW",
            ordinal=ordinal, source_date=source_date, validation_status="VERIFIED", **payload,
        ))
        self.associate(row, milestone)
        return row

    def associate(self, evidence, milestone):
        return self.sources.associate(EvidenceAssociationCreate(
            evidence_id=evidence.id, project_id=milestone.project_id, milestone_id=milestone.id, status="VERIFIED",
        ))

    def import_register(self, document, status="SUCCEEDED", version=1):
        return self.sources.record_import(SourceImportCreate(document_id=document.id, version=version, status=status))

    def snapshot(self, name, effective=DAY, status="GREEN", import_status="SUCCEEDED", **optional):
        document = self.document(name)
        attempt = self.import_register(document, status=import_status)
        source = self.row(document, self.first, source_date=effective, status=status.lower())
        return self.milestones.store_snapshot(MilestoneSnapshotCreate(
            milestone_id=self.first.id, import_id=attempt.id, source_evidence_id=source.id,
            original_description="Test handover", register_status=status, source_effective_date=effective, **optional,
        ))

    def blocker(self):
        return BlockerRepository(self.session).create(BlockerCreate(
            project_id=self.project.id, milestone_id=self.first.id, description="Obstructed test access",
        ))


@pytest.fixture
def records(session):
    return Records(session)


def test_migration_upgrade_repeat_inspection_downgrade_and_reupgrade(database):
    engine, config = database
    # Reproduce Phase 01 readiness opening SQLite before the first migration.
    Path(engine.url.database).parent.mkdir(parents=True)
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT 1").scalar() == 1
        assert not inspect(connection).get_table_names()
    command.upgrade(config, "0005")
    assert "approved_rupees" not in {c["name"] for c in inspect(engine).get_columns("milestone_register_snapshots")}
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    inspector = inspect(engine)
    assert set(inspector.get_table_names()) == {*Base.metadata.tables, "alembic_version"}
    assert {item["name"] for item in inspector.get_indexes("risk_alerts")} == {
        "uq_alert_active_context", "ix_risk_alerts_review_classification", "ix_risk_alerts_scope",
    }
    assert any(index["column_names"] == ["milestone_id", "source_effective_date", "import_id"]
               for index in inspector.get_unique_constraints("milestone_register_snapshots"))
    command.check(config)
    with Session(engine) as session, session.begin():
        r = Records(session)
        r.snapshot("downgrade-check")
    command.downgrade(config, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0009"
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert connection.exec_driver_sql(
            "SELECT count(*) FROM sqlite_master WHERE type='trigger' AND name='source_evidence_no_delete'"
        ).scalar() == 1


def test_project_identity_relationships_and_foreign_keys(session, records):
    r = records
    second_project = r.projects.get_or_create(ProjectCreate(external_id="T2", name="Second Project"))
    assert r.projects.get_or_create(ProjectCreate(external_id="T1", name="Different display name")).id == r.project.id
    assert [row.external_id for row in r.projects.list(Page(limit=1, offset=1))] == ["T2"]
    assert [item.id for item in r.project.milestones] == [r.first.id, r.second.id]
    assert [item.id for item in r.milestones.for_project(r.project.id)] == [r.first.id, r.second.id]
    assert r.milestones.by_external_id("T1-2") is r.second
    assert r.project.created_at.tzinfo == timezone.utc
    with pytest.raises(PersistenceConflict):
        r.milestones.get_or_create(MilestoneCreate(external_id="T1-1", project_id=second_project.id))
    for invalid in (
        Project(external_id=r.project.external_id, name="Duplicate"),
        Milestone(external_id=r.first.external_id, project_id=r.project.id),
        Milestone(external_id="orphan", project_id=999),
        Blocker(project_id=second_project.id, milestone_id=r.first.id, description="Foreign scope"),
    ):
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(invalid)
            session.flush()


def test_source_types_ordinals_checksums_and_immutable_evidence(session, records):
    r = records
    csv = r.document("register")
    pdf = r.document("inspection", pdf=True)
    row = r.row(csv, r.first)
    page = r.page(pdf, r.first)
    page2 = r.page(pdf, r.first, 2, TOMORROW)
    assert r.document("register") is csv
    assert r.sources.by_checksum(csv.sha256) is csv
    assert r.sources.document(pdf.id) is pdf
    assert r.sources.csv_row(csv.id, 1) is row
    assert r.sources.pdf_page(pdf.id, 1) is page
    assert r.sources.pdf_page(csv.id, 1) is None
    assert r.sources.pdf_page(pdf.id, 2).source_date == TOMORROW
    with pytest.raises(PersistenceConflict):
        r.associate(row, r.second)
    with pytest.raises(IntegrityError), session.begin_nested():
        session.add(EvidenceAssociation(
            evidence_id=row.id, project_id=r.project.id, milestone_id=r.second.id, status="VERIFIED",
        ))
        session.flush()
    r.associate(page, r.second)
    assert {link.milestone_id for link in r.sources.associations(page.id)} == {r.first.id, r.second.id}
    for ordinal in (0, -1):
        with pytest.raises(ValidationError):
            SourceEvidenceCreate(document_id=pdf.id, evidence_type="PDF_PAGE", ordinal=ordinal, page_text="invalid")
    with pytest.raises(ValueError, match="page count"):
        r.page(pdf, r.first, 4)
    with pytest.raises(IntegrityError), session.begin_nested():
        r.row(csv, r.first)
    with pytest.raises(IntegrityError), session.begin_nested():
        r.sources.store_evidence(SourceEvidenceCreate(
            document_id=pdf.id, evidence_type="CSV_ROW", ordinal=3, row_values={"status": "bad"},
        ))
    for statement in (
        "UPDATE source_evidence SET page_text='changed' WHERE id=:id",
        "DELETE FROM source_evidence WHERE id=:id",
        "INSERT OR REPLACE INTO source_evidence SELECT * FROM source_evidence WHERE id=:id",
    ):
        with pytest.raises(IntegrityError), session.begin_nested():
            session.connection().exec_driver_sql(statement.replace(":id", "?"), (page2.id,))
    with pytest.raises(IntegrityError), session.begin_nested():
        session.add(SourceEvidence(
            document_id=pdf.id, document_type="INSPECTION_PDF", evidence_type="PDF_PAGE",
            ordinal=0, page_text="Zero", validation_status="VERIFIED",
        ))
        session.flush()
    assert r.sources.pdf_page(pdf.id, 2).page_text == "Independent evidence"


@pytest.mark.parametrize(("filename", "ref"), [
    ("expected_flags.csv", "sources/a.csv"),
    ("test.csv", "../test.csv"),
    ("test.csv", "C:/test.csv"),
    ("test.csv", "sources/expected_flags.csv"),
])
def test_runtime_document_boundary(filename, ref):
    with pytest.raises(ValidationError):
        SourceDocumentCreate(
            document_type="REGISTER_CSV", original_filename=filename, storage_ref=ref,
            sha256="a" * 64, size_bytes=1,
        )


def test_source_import_attempts_independent_of_file_identity(records):
    r = records
    document = r.document("retry")
    rejected = r.sources.record_import(SourceImportCreate(version=1, status="REJECTED"))
    attempt = r.import_register(document, status="PROCESSING")
    assert r.sources.set_import_status(attempt.id, "SUCCEEDED").id == attempt.id
    duplicate = r.import_register(document, status="DUPLICATE", version=2)
    assert rejected.document_id is None and duplicate.document_id == attempt.document_id
    pdf = r.document("processing", pdf=True)
    assert r.sources.set_document_processing(pdf.id, ProcessingStatus.SUCCEEDED, page_count=3).page_count == 3
    with pytest.raises(PersistenceConflict, match="page count"):
        r.sources.set_document_processing(pdf.id, ProcessingStatus.PROCESSING, page_count=2)
    with pytest.raises(PersistenceConflict):
        r.sources.set_import_status(attempt.id, "FAILED")


def test_financial_history_duplicate_support_and_constraints(session, records):
    r = records
    repository = FinancialRepository(session)
    def save(key, effective, amounts):
        doc = r.document(key)
        attempt = r.import_register(doc)
        first = r.row(doc, r.first, source_date=effective)
        second = r.row(doc, r.second, 2, effective)
        data = FinancialSnapshotCreate(
            project_id=r.project.id, import_id=attempt.id, source_effective_date=effective,
            approved_rupees=amounts[0], spent_rupees=amounts[1], evidence_ids=(first.id,),
        )
        result = repository.store_snapshot(data)
        assert repository.store_snapshot(data.model_copy(update={"evidence_ids": (first.id, second.id)})) is result
        assert {link.evidence_id for link in result.evidence_links} == {first.id, second.id}
        return result, data

    older, earlier = save("older", YESTERDAY, (0, 5))
    later, data = save("later", TOMORROW, (100, 150))
    assert repository.as_of(r.project.id, DAY) is older
    assert repository.as_of(r.project.id, TOMORROW) is later
    with pytest.raises(PersistenceConflict):
        repository.store_snapshot(earlier.model_copy(update={"spent_rupees": 7}))
    with pytest.raises(ValidationError):
        FinancialSnapshotCreate(**{**data.model_dump(), "approved_rupees": -1})
    for money in (-1, 1.5, "bad"):
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(ProjectFinancialSnapshot(
                project_id=r.project.id, import_id=later.import_id,
                source_effective_date=DAY, spent_rupees=money,
            ))
            session.flush()
    conflict, _ = save("conflict", TOMORROW, (101, 150))
    with pytest.raises(HistoricalConflict) as error:
        repository.as_of(r.project.id, TOMORROW)
    assert error.value.record_ids == (later.id, conflict.id)
    assert len(list(session.scalars(select(ProjectFinancialSnapshot)))) == 3


def test_snapshot_history_has_conflicts_and_ignores_unsuccessful_imports(session, records):
    r = records
    earlier = r.snapshot("register1", YESTERDAY)
    later = r.snapshot("register2", TOMORROW, status="AMBER")
    r.snapshot("register3", DAY, status="RED", import_status="FAILED")
    assert r.milestones.as_of(r.first.id, DAY).id == earlier.id
    assert r.milestones.as_of(r.first.id, TOMORROW).id == later.id
    assert r.milestones.as_of(r.first.id, YESTERDAY - timedelta(days=1)) is None
    same = r.snapshot("register4", TOMORROW, status="AMBER")
    assert r.milestones.as_of(r.first.id, TOMORROW).id == later.id
    contradiction = r.snapshot("register5", TOMORROW, status="RED")
    with pytest.raises(HistoricalConflict) as error:
        r.milestones.as_of(r.first.id, TOMORROW)
    assert set(error.value.record_ids) == {later.id, same.id, contradiction.id}
    assert earlier.source_evidence.row_values["status"] == "green"
    with pytest.raises(IntegrityError), session.begin_nested():
        session.connection().exec_driver_sql("UPDATE milestone_register_snapshots SET register_status='RED'")


def test_snapshot_revised_deadline_source_becomes_visible_only_as_of_its_date(records):
    r = records
    pdf = r.document("revision", pdf=True)
    revised = r.page(pdf, r.first, source_date=TOMORROW)
    new_date = TOMORROW + timedelta(days=6)
    r.snapshot("register", revised_deadline=new_date, revision_evidence_id=revised.id)
    assert r.milestones.as_of(r.first.id, DAY).revised_deadline is None
    report = r.milestones.as_of(r.first.id, TOMORROW)
    assert report.revised_deadline == new_date and report.revision_evidence_id == revised.id
    with pytest.raises(ValidationError):
        MilestoneSnapshotCreate(
            milestone_id=r.first.id, import_id=1, source_evidence_id=1, original_description="text",
            source_effective_date=DAY, completed_on=DAY,
        )


def test_events_chronology_conflicts_and_exact_scope(session, records):
    r = records
    repo = BlockerRepository(session)
    blocker = r.blocker()
    pdf = r.document("inspection", pdf=True)
    opening = r.page(pdf, r.first, source_date=YESTERDAY)
    resolution = r.page(pdf, r.first, 2)
    future = r.page(pdf, r.first, 3, TOMORROW)
    csv = r.document("register")
    row = r.row(csv, r.first)
    def event(kind, source, effective, **options):
        return repo.record_event(BlockerEventCreate(
            blocker_id=blocker.id, project_id=r.project.id, milestone_id=r.first.id, classification=kind,
            source_effective_date=effective, source_evidence_id=source.id, supporting_excerpt="Explicit phrase",
            association_status="VERIFIED", validation_status="VERIFIED", **options,
        ))

    open_event = event("OPEN", opening, YESTERDAY)
    pdf_resolution = event("RESOLVED", resolution, DAY)
    register_resolution = event("RESOLVED", row, DAY, evidence=(
        EvidenceRef(evidence_id=resolution.id, role="SUPPORTING_CONTEXT", excerpt="Other source"),
    ))
    contradicts = event("OPEN", resolution, DAY)
    later = event("OPEN", future, TOMORROW)
    early_event_from_future_page = event("RESOLVED", future, YESTERDAY)
    for kind in ("POTENTIAL_CONCERN", "UNKNOWN", "NO_BLOCKER"):
        repo.record_event(BlockerEventCreate(
            project_id=r.project.id, milestone_id=r.second.id, classification=kind,
            source_effective_date=DAY, source_evidence_id=opening.id, supporting_excerpt="Candidate",
        ))
    result = repo.events_for_milestone(r.project.id, r.first.id, as_of=DAY)
    assert [row.id for row in result.events] == [open_event.id, pdf_resolution.id, register_resolution.id, contradicts.id]
    assert result.conflicting_event_ids == {pdf_resolution.id, register_resolution.id, contradicts.id}
    assert register_resolution.source_evidence.evidence_type == "CSV_ROW"
    assert register_resolution.evidence_links[0].evidence.id == resolution.id
    unbounded = repo.events_for_milestone(r.project.id, r.first.id)
    assert unbounded.events[-1].id == later.id and early_event_from_future_page in unbounded.events
    other = repo.events_for_milestone(r.project.id, r.second.id, as_of=DAY)
    assert {candidate.classification for candidate in other.events} == {"POTENTIAL_CONCERN", "UNKNOWN", "NO_BLOCKER"}
    assert not other.conflicting_event_ids
    with pytest.raises(ValueError, match="eligible association"):
        repo.record_event(BlockerEventCreate(
            project_id=r.project.id, milestone_id=r.second.id, classification="NO_BLOCKER",
            source_evidence_id=row.id, supporting_excerpt="Wrong scope", association_status="VERIFIED",
        ))


def test_alert_provenance_history_and_active_uniqueness(session, records):
    r = records
    repo = RiskRepository(session)
    register = r.snapshot("register")
    pdf = r.document("inspection", pdf=True)
    page = r.page(pdf, r.first)
    blocker = r.blocker()
    source = EvidenceRef(evidence_id=page.id, role="BLOCKER_OPEN", excerpt="Exact snippet")
    data = RiskAlertCreate(
        project_id=r.project.id, milestone_id=r.first.id, blocker_id=blocker.id, register_snapshot_id=register.id,
        classification="HIDDEN_HANDOVER_RISK", deadline=TOMORROW, days_remaining=1,
        explanation="Placeholder derived result", review_date=DAY, rule_version="test",
        evidence=(source, EvidenceRef(evidence_id=register.source_evidence_id, role="REGISTER_STATUS")),
    )
    first = repo.store(data)
    assert repo.store(data.model_copy(update={"evidence": tuple(reversed(data.evidence))})) is first
    assert {link.evidence_id for link in repo.evidence(first.id)} == {register.source_evidence_id, page.id}
    next_alert = repo.store(data.model_copy(update={
        "classification": RiskClassification.OTHER_HANDOVER_RISK, "explanation": "Revised",
    }))
    assert first.state == "SUPERSEDED" and next_alert.revision == 2 and next_alert.context_key == first.context_key
    assert repo.get(first.id).register_snapshot.register_status == "GREEN"
    finance = repo.store(RiskAlertCreate(
        project_id=r.project.id, classification="FINANCIAL_ANOMALY", explanation="Separate financial signal",
        review_date=DAY, rule_version="test", evidence=(
            EvidenceRef(evidence_id=register.source_evidence_id, role="FINANCIAL_VALUE"),
        ),
    ))
    assert finance.milestone_id is None and finance.blocker_id is None
    assert [item.id for item in repo.list(RiskFilter(review_date=DAY, classification="FINANCIAL_ANOMALY"))] == [finance.id]
    with pytest.raises(ValueError, match="outside the alert scope"):
        repo.store(data.model_copy(update={"milestone_id": r.second.id}))
    for changes in ({"revision": 9}, {"revision": 10, "project_id": 999, "context_key": "a" * 64}):
        with pytest.raises(IntegrityError), session.begin_nested():
            fields = {**data.model_dump(exclude={"evidence"}), "state": "ACTIVE", "context_key": first.context_key}
            session.add(RiskAlert(**{**fields, **changes}))
            session.flush()


def test_report_revision_preserves_approval_and_audit(session, records):
    r = records
    repo = ReportRepository(session)
    source = r.snapshot("register")
    risk = RiskRepository(session).store(RiskAlertCreate(
        project_id=r.project.id, classification="FINANCIAL_ANOMALY", explanation="Finance placeholder",
        review_date=DAY, rule_version="test", evidence=(EvidenceRef(
            evidence_id=source.source_evidence_id, role="FINANCIAL_VALUE",
        ),),
    ))
    report = repo.create(ReportCreate(review_date=DAY))
    evidence = EvidenceRef(evidence_id=source.source_evidence_id, role="SUPPORTING_CONTEXT")
    data = ReportRevisionCreate(
        report_id=report.id, draft_content="Reviewed text", project_ids=(r.project.id,),
        alert_ids=(risk.id,), evidence=(evidence,),
    )
    draft = repo.add_revision(data)
    with pytest.raises(PersistenceConflict):
        repo.record_approval(draft.id, "0" * 64)
    digest = sha256(data.draft_content.encode()).hexdigest()
    approved = repo.record_approval(draft.id, digest)
    second = repo.add_revision(data.model_copy(update={"draft_content": "Later draft"}))
    assert second.version == 2 and second.approved_content is None
    assert repo.get_revision(approved.id).approved_content == "Reviewed text"
    assert approved.approved_sha256 == digest and approved.approved_at.tzinfo == timezone.utc
    assert approved.project_links[0].project_id == r.project.id and approved.alert_links[0].alert_id == risk.id
    assert approved.evidence_links[0].evidence.id == source.source_evidence_id
    with pytest.raises(IntegrityError), session.begin_nested():
        session.add(ReportEvidence(revision_id=approved.id, evidence_id=source.source_evidence_id, role="DEADLINE"))
        session.flush()
    with pytest.raises(IntegrityError), session.begin_nested():
        session.connection().exec_driver_sql("UPDATE report_revisions SET approved_content='mutated' WHERE id=?", (approved.id,))
    assert repo.set_artifact(approved.id, "reports/test.pdf").artifact_ref == "reports/test.pdf"
    audit = AuditRepository(session)
    recorded = audit.record(AuditEventCreate(
        event_type="approval", entity_type="revision", entity_identifier=str(approved.id),
        outcome="recorded", details={"count": 1},
    ))
    assert audit.get(recorded.id).details == {"count": 1}
    assert audit.list(Page(limit=1))[0].timestamp.tzinfo == timezone.utc


def test_caller_transaction_rolls_back_flushed_changes(database):
    engine, config = database
    command.upgrade(config, "head")
    with pytest.raises(RuntimeError, match="abort"), Session(engine) as session, session.begin():
        with session.begin_nested():
            r = Records(session)
            r.snapshot("rollback")
        raise RuntimeError("abort")
    with Session(engine) as session:
        assert not list(session.scalars(select(Project)))
        assert not list(session.scalars(select(SourceEvidence)))
        assert not list(session.scalars(select(EvidenceAssociation)))
