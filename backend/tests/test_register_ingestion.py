import csv
from datetime import date
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys

from alembic import command
import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ingestion.register_importer import RegisterImporter, validate_register
from app.ingestion.register_validation import COLUMNS, ColumnMapping, load_mapping, up_gov_v2_mapping
from app.models.records import (
    AuditEvent, BlockerEvent, FinancialEvidence, Milestone, MilestoneSnapshot, Project, ProjectFinancialSnapshot,
    RiskAlert, SourceDocument, SourceEvidence, SourceImport,
)
from app.repositories.register import FinancialRepository, MilestoneRepository
from app.repositories.reports import AuditRepository
from test_persistence import database

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def importer(database, tmp_path):
    engine, config = database
    command.upgrade(config, "head")
    return RegisterImporter(engine, tmp_path / "documents")


def row(**changes):
    return {**dict(zip(COLUMNS, (
        "P 01", "Project Test", "Test District", "custom-M9", "Test handover", "2027-01-10",
        "green", "site engineer", "10.125", "11", "2026-11-20",
    ), strict=True)), **changes}


def contents(*rows, headers=COLUMNS):
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=headers)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode()


@pytest.mark.parametrize(("content", "filename", "limit", "code"), [
    (b"", "register.csv", 100, "EMPTY_FILE"),
    (b"\xff", "register.csv", 100, "INVALID_ENCODING"),
    (b"x" * 10, "register.csv", 9, "FILE_TOO_LARGE"),
    (b"a,b", "../unsafe.csv", 100, "INVALID_FILE_TYPE"),
    (b"a,b", "unsafe.pdf", 100, "INVALID_FILE_TYPE"),
    (b"a,b", "expected_flags.csv", 100, "INELIGIBLE_SOURCE"),
    (b"a,a", "register.csv", 100, "AMBIGUOUS_HEADER"),
    (b"a; b", "register.csv", 100, "UNSUPPORTED_DELIMITER"),
    (b"a,b", "register.csv", 100, "MISSING_COLUMN"),
    (contents() + b'"unclosed\n', "register.csv", 1000, "MALFORMED_CSV"),
    (contents() + b'wrong,width\n', "register.csv", 1000, "ROW_WIDTH"),
])
def test_bad_files(content, filename, limit, code):
    result = validate_register(content, filename, max_bytes=limit)
    assert result.status == "REJECTED" and code in {issue.code for issue in result.errors}


@pytest.mark.parametrize(("field", "value"), [
    ("project_id", ""), ("milestone_id", "\x1f"), ("project_name", ""), ("district", ""), ("milestone", ""),
    ("due_date", "2026-02-30"), ("last_updated", "11/24/2026"), ("status", "purple"),
    ("owner_role", ""), ("approved_lakh", "-1"), ("spent_lakh", "1.000001"), ("spent_lakh", "9" * 20),
])
def test_bad_rows(field, value):
    result = validate_register(contents(row(**{field: value})), "register.csv")
    assert result.status == "REJECTED" and result.invalid_rows == 1
    assert result.errors[0].row == 1 and result.errors[0].field == field


@pytest.mark.parametrize("mapping", [
    ColumnMapping(columns={"One": "project_id"}),
    ColumnMapping(columns={**{item: item for item in COLUMNS}, "Other": "project_id"}),
])
def test_invalid_mapping(mapping):
    result = validate_register(contents(row()), "register.csv", mapping=mapping)
    assert result.errors[0].code == "INVALID_MAPPING"


def test_mapping_metadata_and_duplicate_json_keys():
    with pytest.raises(ValidationError):
        load_mapping(b'{"monetary_unit":"rupees"}')
    with pytest.raises(ValueError, match="duplicate keys"):
        load_mapping(b'{"columns":{"A":"project_id","A":"milestone_id"}}')


def test_mapping_bom_quotes_multiline_and_formula_provenance(importer):
    fields = {f"External {index}": column for index, column in enumerate(COLUMNS)}
    original = row(milestone='A "quoted", line\nsecond line', approved_lakh="0", owner_role="=FIELD()")
    external = {header: original[field] for header, field in fields.items()}
    external["Extra"] = "=1+1"
    source = b"\xef\xbb\xbf" + contents(external, headers=tuple(external))
    result = importer.import_bytes(source, "mapped.csv", mapping=ColumnMapping(columns=fields))
    assert result.status == "SUCCEEDED"
    with Session(importer.engine) as session:
        evidence = session.scalar(select(SourceEvidence))
        assert evidence.ordinal == 1 and evidence.row_values == external
        snapshot = session.scalar(select(MilestoneSnapshot))
        assert snapshot.original_description == original["milestone"] and snapshot.owner_role == "=FIELD()"
        financial = session.scalar(select(ProjectFinancialSnapshot))
        assert (financial.approved_rupees, financial.spent_rupees) == (0, 1_100_000)
        assert (importer.documents / session.get(SourceDocument, result.document_id).storage_ref).read_bytes() == source


def test_relationships_and_identical_multimapped_rows(importer):
    source = contents(row(), row(), row(milestone_id="custom-M42"))
    result = importer.import_bytes(source, "register.csv")
    assert (result.projects_created, result.milestones_created, result.source_rows_created) == (1, 2, 3)
    assert (result.register_snapshots_created, result.register_snapshots_reused) == (2, 1)
    assert (result.financial_snapshots_created, result.financial_snapshots_reused) == (1, 2)
    with Session(importer.engine) as session:
        assert session.scalar(select(func.count()).select_from(FinancialEvidence)) == 3
        assert session.scalar(select(ProjectFinancialSnapshot)).approved_rupees == 1_012_500


def test_repeated_amounts_with_distinct_source_dates_keep_dated_evidence(importer):
    source = contents(row(), row(milestone_id="custom-M42", last_updated="2026-11-23"))
    result = importer.import_bytes(source, "register.csv")
    assert result.status == "SUCCEEDED" and result.financial_snapshots_created == 2
    with Session(importer.engine) as session:
        project = session.scalar(select(Project))
        finances = FinancialRepository(session)
        old = finances.as_of(project.id, date(2026, 11, 21))
        new = finances.as_of(project.id, date(2026, 11, 24))
        assert [link.evidence.ordinal for link in old.evidence_links] == [1]
        assert [link.evidence.ordinal for link in new.evidence_links] == [2]


@pytest.mark.parametrize(("last", "code"), [
    (row(project_id="another"), "MILESTONE_SCOPE_CONFLICT"),
    (row(spent_lakh="12"), "FINANCIAL_CONFLICT"),
    (row(status="amber"), "SNAPSHOT_CONFLICT"),
    (row(project_name="Different"), "PROJECT_CONFLICT"),
])
def test_cross_row_conflicts(last, code):
    result = validate_register(contents(row(), last), "register.csv")
    assert result.status == "REJECTED" and code in {issue.code for issue in result.errors}


def test_bad_final_row_records_rejection_without_business_writes(importer):
    result = importer.import_bytes(contents(row(), row(last_updated="bad")), "register.csv")
    assert result.status == "REJECTED" and result.invalid_rows == 1 and result.import_id
    assert result.projects_created == 0 and not importer.documents.exists()
    with Session(importer.engine) as session:
        assert list(session.scalars(select(Project))) == []
        assert session.get(SourceImport, result.import_id).status == "REJECTED"
        assert session.scalar(select(AuditEvent)).outcome == "REJECTED"


def test_audit_failure_rolls_back_data_and_retry_recovers_storage(importer, monkeypatch):
    original = AuditRepository.record
    def fail_success(self, data):
        if data.outcome == "SUCCEEDED":
            raise RuntimeError("Simulated audit write failure")
        return original(self, data)

    monkeypatch.setattr(AuditRepository, "record", fail_success)
    source = contents(row())
    failed = importer.import_bytes(source, "register.csv")
    assert failed.status == "FAILED" and failed.source_rows_created == 0 and failed.import_id
    assert len(list(importer.documents.rglob("*.csv"))) == 1
    with Session(importer.engine) as session:
        for model in (Project, Milestone, SourceEvidence, SourceDocument, MilestoneSnapshot, ProjectFinancialSnapshot):
            assert session.scalar(select(func.count()).select_from(model)) == 0
        assert session.get(SourceImport, failed.import_id).status == "FAILED"
        assert session.scalar(select(AuditEvent)).outcome == "FAILED"
    monkeypatch.setattr(AuditRepository, "record", original)
    assert importer.import_bytes(source, "register.csv").status == "SUCCEEDED"
    assert len(list(importer.documents.rglob("*.csv"))) == 1


def test_changed_files_keep_as_of_history_and_disallow_equal_date_conflicts(importer):
    later = row(last_updated="2026-11-23", due_date="2026-12-02", status="amber", owner_role="new role",
                approved_lakh="20", spent_lakh="19")
    assert importer.import_bytes(contents(later), "register.csv").status == "SUCCEEDED"
    assert importer.import_bytes(contents(row()), "register.csv").status == "SUCCEEDED"
    conflict = importer.import_bytes(contents({**later, "status": "red"}), "register.csv")
    assert conflict.status == "REJECTED" and conflict.errors[0].code == "SNAPSHOT_CONFLICT"
    with Session(importer.engine) as session:
        project, milestone = session.scalar(select(Project)), session.scalar(select(Milestone))
        history = MilestoneRepository(session)
        earlier = history.as_of(milestone.id, date(2026, 11, 22))
        newest = history.as_of(milestone.id, date(2026, 11, 24))
        assert (earlier.register_status, earlier.owner_role, earlier.planned_due_date) == (
            "GREEN", "site engineer", date(2027, 1, 10),
        )
        assert (newest.register_status, newest.owner_role, newest.planned_due_date) == (
            "AMBER", "new role", date(2026, 12, 2),
        )
        assert FinancialRepository(session).as_of(project.id, date(2026, 11, 24)).approved_rupees == 2_000_000


def test_exact_duplicates_alternative_filename_and_mapping_conflict(importer):
    source = contents(row())
    first = importer.import_bytes(source, "register.csv")
    for name in ("register.csv", "renamed.csv"):
        duplicate = importer.import_bytes(source, name)
        assert duplicate.status == "DUPLICATE" and duplicate.duplicate_of == first.import_id
        assert duplicate.document_id == first.document_id and duplicate.source_rows_created == 0
    mapping = {item: item for item in COLUMNS}
    mapping["project_id"], mapping["milestone_id"] = "milestone_id", "project_id"
    result = importer.import_bytes(source, "register.csv", mapping=ColumnMapping(columns=mapping))
    assert result.status == "REJECTED" and result.errors[0].code == "MAPPING_CONFLICT"
    with Session(importer.engine) as session:
        assert session.scalar(select(func.count()).select_from(SourceEvidence)) == 1
        assert session.scalar(select(func.count()).select_from(SourceDocument)) == 1
        assert session.scalar(select(func.count()).select_from(AuditEvent)) == 4


def test_duplicate_with_missing_original_storage_is_never_successful(importer):
    source = contents(row())
    first = importer.import_bytes(source, "register.csv")
    assert first.status == "SUCCEEDED"
    path = next(importer.documents.rglob("*.csv"))
    path.unlink()
    failed = importer.import_bytes(source, "register.csv")
    assert failed.status == "FAILED" and failed.errors[0].code == "SOURCE_STORAGE_FAILED"


def test_original_dataset_import_and_all_source_rows(importer):
    path = ROOT / "data/synthetic/register.csv"
    raw = path.read_bytes()
    first = importer.import_bytes(raw, "register.csv")
    assert first.status == "SUCCEEDED", first.model_dump()
    assert (first.projects_created, first.milestones_created, first.source_rows_created) == (12, 21, 21)
    duplicate = importer.import_bytes(raw, "register.csv")
    assert duplicate.status == "DUPLICATE" and duplicate.duplicate_of == first.import_id
    with Session(importer.engine) as session:
        projects = list(session.scalars(select(Project)))
        milestones = list(session.scalars(select(Milestone).order_by(Milestone.id)))
        sources = list(session.scalars(select(SourceEvidence).order_by(SourceEvidence.ordinal)))
        assert (len(projects), len(milestones), len(sources)) == (12, 21, 21)
        expected = list(csv.DictReader(StringIO(raw.decode("utf-8-sig"))))
        assert [item.ordinal for item in sources] == list(range(1, 22))
        assert [item.row_values for item in sources] == expected
        date_used = date(2026, 11, 24)
        for source, milestone in zip(sources, milestones, strict=True):
            snapshot = MilestoneRepository(session).as_of(milestone.id, date_used)
            assert snapshot.source_evidence_id == source.id
            assert snapshot.owner_role == source.row_values["owner_role"]
        assert sources[6].row_values["milestone_id"] == "VAR-07-M2"
        finances = [FinancialRepository(session).as_of(project.id, date_used) for project in projects]
        assert (sum(item.approved_rupees for item in finances), sum(item.spent_rupees for item in finances)) == (
            83_200_000, 58_700_000,
        )
        for model in (BlockerEvent, RiskAlert):
            assert session.scalar(select(func.count()).select_from(model)) == 0
    assert path.read_bytes() == raw


def test_cli_dry_run_does_not_create_artifacts(tmp_path):
    data = tmp_path / "test.csv"
    data.write_bytes(contents(row()))
    db = tmp_path / "missing.db"
    result = subprocess.run([
        sys.executable, str(ROOT / "scripts/import_register.py"), str(data), "--validate-only",
        "--database-url", f"sqlite:///{db.as_posix()}",
    ], capture_output=True, text=True, check=True)
    assert json.loads(result.stdout)["status"] == "SUCCEEDED"
    assert sorted(tmp_path.iterdir()) == [data]


def test_milestone_allocations_are_source_effective_and_transactional(importer):
    from app.services.risk_service import RiskService
    mapping = ColumnMapping(financial_scope="milestone_allocated")
    first = row(approved_lakh="1", spent_lakh="1.50001")
    sibling = row(milestone_id="custom-M10", approved_lakh="2", spent_lakh="1.6")
    data = contents(first, sibling, first)
    assert importer.import_bytes(data, "allocations.csv", mapping=mapping).status == "SUCCEEDED"
    assert importer.import_bytes(data, "allocations.csv", mapping=mapping).status == "DUPLICATE"
    later = contents(row(approved_lakh="1", spent_lakh="1.8", last_updated="2026-11-23"))
    assert importer.import_bytes(later, "update.csv", mapping=mapping).status == "SUCCEEDED"
    conflict = contents(row(approved_lakh="1", spent_lakh="0.5", last_updated="2026-11-23"),
                        row(milestone_id="new", approved_lakh="2"))
    assert importer.import_bytes(conflict, "conflict.csv", mapping=mapping).status == "REJECTED"
    service = RiskService(importer.engine)
    for day, spent in ((20, 310001), (24, 340000)):
        result = service.evaluate(review_date=date(2026, 11, day), persist=True)
        finance, = result["projects"]
        assert (finance["approved_rupees"], finance["spent_rupees"]) == (300000, spent)
        assert len(finance["citations"]) == 2
        anomalies = [a for a in result["alerts"] if a["classification"] == "FINANCIAL_ANOMALY"]
        assert len(anomalies) == 2 and sum(a["milestone_id"] is None for a in anomalies) == 1
        assert all(a["evidence"] for a in anomalies)
        assert service.evaluate(review_date=date(2026, 11, day), persist=True)["persistence"]["alerts_created"] == 0


def test_preset_header_contract():
    preset = up_gov_v2_mapping()
    values = row()
    raw = {header: values[field] for header, field in preset.columns.items()}
    raw.update(physical_progress_pct="100", handover_status="Completed", evidence_verified="1")
    data = contents(raw, headers=raw)
    assert validate_register(data, "input.csv", mapping=preset).valid_rows == 1
    assert validate_register(data, "input.csv").status == "REJECTED"
    raw["physical_progress_pct"] = "101"
    assert validate_register(contents(raw, headers=raw), "input.csv", mapping=preset).status == "REJECTED"
