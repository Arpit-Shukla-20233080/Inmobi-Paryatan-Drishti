from collections import defaultdict
import json
from pathlib import Path
from time import monotonic

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.ingestion.document_import import DocumentImporter, ImportConflict, hash_bytes
from app.ingestion.register_validation import (
    DEFAULT_MAX_BYTES, UNSAFE_FILENAME, V2_STATUS_FIELDS, ColumnMapping, ImportResult, issue, parse_register,
)
from app.models.records import Milestone, MilestoneSnapshot, ProjectFinancialSnapshot, SourceEvidence
from app.models.types import ProcessingStatus
from app.repositories.evidence import PersistenceConflict, SourceRepository
from app.repositories.register import FinancialRepository, MilestoneRepository, ProjectRepository
from app.schemas.persistence import (
    EvidenceAssociationCreate, FinancialSnapshotCreate, MilestoneCreate,
    MilestoneSnapshotCreate, SourceDocumentCreate, SourceEvidenceCreate,
)


def mapping_identity(mapping):
    fields = mapping.model_dump()
    if mapping.financial_scope == "project_total":
        del fields["financial_scope"]  # Preserve identities recorded before V2.
    data = json.dumps({"semantics": "register-v1", **fields}, sort_keys=True, ensure_ascii=False)
    return hash_bytes(data.encode("utf-8"))


def validate_register(content: bytes, filename: str, *, mapping: ColumnMapping | None = None,
                      max_bytes: int = DEFAULT_MAX_BYTES) -> ImportResult:
    start = monotonic()
    result, _ = _validated(content, filename, mapping or ColumnMapping(), max_bytes)
    result.duration_ms = int((monotonic() - start) * 1000)
    return result


def _validated(content, filename, mapping, max_bytes):
    checksum = hash_bytes(content)
    rows, total, issues = parse_register(content, filename, checksum, mapping, max_bytes)
    invalid = {item.row for item in issues if item.row is not None}
    return ImportResult(
        status=ProcessingStatus.REJECTED if issues else ProcessingStatus.SUCCEEDED,
        filename="register.csv" if UNSAFE_FILENAME.search(filename) else filename,
        file_checksum=checksum, mapping_checksum=mapping_identity(mapping),
        total_data_rows=total, valid_rows=total - len(invalid), invalid_rows=len(invalid), errors=issues,
    ), rows


class RegisterImporter(DocumentImporter):
    def __init__(self, engine: Engine, documents: Path, *, max_bytes: int = DEFAULT_MAX_BYTES):
        super().__init__(engine, documents, event_type="REGISTER_IMPORT")
        self.max_bytes = max_bytes

    def import_bytes(self, content: bytes, filename: str, *, mapping: ColumnMapping | None = None) -> ImportResult:
        start = monotonic()
        result, rows = _validated(content, filename, mapping or ColumnMapping(), self.max_bytes)
        if result.status == ProcessingStatus.SUCCEEDED:
            try:
                committed = self._write(content, rows, result)
                committed.duration_ms = int((monotonic() - start) * 1000)
                return committed
            except ImportConflict as exc:
                result.status = ProcessingStatus.REJECTED
                result.errors.append(exc.problem)
            except (SQLAlchemyError, OSError, ValueError, RuntimeError) as exc:
                result.status = ProcessingStatus.FAILED
                code = "SOURCE_STORAGE_FAILED" if isinstance(exc, OSError) else "PERSISTENCE_FAILED"
                result.errors.append(issue(code, "Import was rolled back. Check storage and database configuration."))
        try:
            self._record_failure(result, detail={"mapping_checksum": result.mapping_checksum})
        except (SQLAlchemyError, OSError, ValueError, RuntimeError):
            result.warnings.append("The unsuccessful attempt and audit record could not be saved.")
        result.duration_ms = int((monotonic() - start) * 1000)
        return result

    def _write(self, content, rows, base):
        # Acquire the SQLite writer lock before checking duplicate or historical identities.
        with self._transaction() as session:
            sources = SourceRepository(session)
            document = sources.by_checksum(base.file_checksum)
            if document is not None:
                previous = self._previous_success(session, document.id)
                if previous is not None:
                    try:
                        previous_mapping = json.loads(previous.detail or "{}").get("mapping_checksum")
                    except (ValueError, AttributeError):
                        previous_mapping = None
                    if previous_mapping != base.mapping_checksum:
                        raise ImportConflict("MAPPING_CONFLICT", "This file already has a successful import with different mapping semantics")
                    self._verify_storage(document.storage_ref, content)
                    result = base.model_copy(update={
                        "status": ProcessingStatus.DUPLICATE, "document_id": document.id, "duplicate_of": previous.id,
                    })
                    self._attempt(session, result, document.id, detail={"mapping_checksum": result.mapping_checksum})
                    self._audit(session, result, result.source_rows_created)
                    return result
            projects, milestones, finances = self._check_history(session, rows)
            storage_ref = document.storage_ref if document else f"registers/{base.file_checksum}.csv"
            self._store_bytes(storage_ref, content)
            document = sources.store_document(SourceDocumentCreate(
                document_type="REGISTER_CSV", original_filename=base.filename, storage_ref=storage_ref,
                sha256=base.file_checksum, size_bytes=len(content),
            ))
            result = base.model_copy(update={"document_id": document.id})
            self._attempt(session, result, document.id, pending=True, detail={"mapping_checksum": result.mapping_checksum})
            self._persist_rows(session, rows, result, projects, milestones, finances)
            self._verify_storage(storage_ref, content)
            sources.set_document_processing(document.id, ProcessingStatus.SUCCEEDED)
            sources.set_import_status(result.import_id, ProcessingStatus.SUCCEEDED)
            self._audit(session, result, result.source_rows_created)
            return result

    def _check_history(self, session, rows):
        project_repo, milestone_repo = ProjectRepository(session), MilestoneRepository(session)
        financial_repo = FinancialRepository(session)
        projects, milestones, finances = {}, {}, defaultdict(list)
        for row in rows:
            key = row.project.external_id
            if key not in projects:
                projects[key] = project_repo.by_external_id(key)
                existing = projects[key]
                if existing:
                    allocated = "approved_rupees" in row.facts
                    opposite = (select(ProjectFinancialSnapshot.id).filter_by(project_id=existing.id) if allocated else
                                select(MilestoneSnapshot.id).join(Milestone).where(
                                    Milestone.project_id == existing.id, MilestoneSnapshot.approved_rupees.is_not(None)))
                    if session.scalar(opposite.limit(1)) is not None:
                        raise ImportConflict("FINANCIAL_CONFLICT", "Project financial scope differs", row.ordinal)
            project = projects[key]
            if project and (project.name, project.district) != (row.project.name, row.project.district):
                raise ImportConflict("PROJECT_CONFLICT", "Existing project name or district differs", row.ordinal, "project_id")
            if row.milestone_id not in milestones:
                milestones[row.milestone_id] = milestone_repo.by_external_id(row.milestone_id)
            milestone = milestones[row.milestone_id]
            if milestone and (project is None or milestone.project_id != project.id):
                raise ImportConflict("MILESTONE_SCOPE_CONFLICT", "Milestone belongs to another existing project", row.ordinal, "milestone_id")
            try:
                prior = milestone_repo.as_of(milestone.id, row.effective) if milestone else None
                if prior and prior.source_effective_date == row.effective and any(
                    getattr(prior, field) != value for field, value in row.facts.items()
                ):
                    raise PersistenceConflict("Milestone disagrees with the existing source date")
                if prior and prior.source_effective_date == row.effective and "approved_rupees" in row.facts:
                    old = session.get(SourceEvidence, prior.source_evidence_id).row_values
                    if any(old.get(field) != row.raw.get(field) for field in V2_STATUS_FIELDS):
                        raise PersistenceConflict("Milestone status disagrees at the existing source date")
            except PersistenceConflict as exc:
                raise ImportConflict("SNAPSHOT_CONFLICT", "Milestone history conflicts at the source date",
                                     row.ordinal, "last_updated") from exc
            if "approved_rupees" in row.facts:
                continue
            group = finances[key, row.effective]
            if not group and project:
                try:
                    prior_money = financial_repo.as_of(project.id, row.effective)
                    if prior_money and prior_money.source_effective_date == row.effective and (
                        prior_money.approved_rupees, prior_money.spent_rupees
                    ) != (row.approved_rupees, row.spent_rupees):
                        raise PersistenceConflict("Financial totals disagree at the existing date")
                except PersistenceConflict as exc:
                    raise ImportConflict("FINANCIAL_CONFLICT", "Financial history conflicts at the source date",
                                         row.ordinal, "approved_lakh") from exc
            group.append(row)
        return projects, milestones, finances

    def _persist_rows(self, session, rows, result, projects, milestones, finances):
        sources = SourceRepository(session)
        project_repo, milestone_repo = ProjectRepository(session), MilestoneRepository(session)
        financial_repo = FinancialRepository(session)
        project_ids, milestone_ids, evidence_ids, seen = {}, {}, {}, set()
        for row in rows:
            key = row.project.external_id
            if key not in project_ids:
                project = projects[key]
                if project is None:
                    project = project_repo.get_or_create(row.project)
                    result.projects_created += 1
                else:
                    result.projects_reused += 1
                project_ids[key] = project.id
            project_id = project_ids[key]
            if row.milestone_id not in milestone_ids:
                milestone = milestones[row.milestone_id]
                if milestone is None:
                    milestone = milestone_repo.get_or_create(MilestoneCreate(
                        external_id=row.milestone_id, project_id=project_id,
                    ))
                    result.milestones_created += 1
                else:
                    result.milestones_reused += 1
                milestone_ids[row.milestone_id] = milestone.id
            milestone_id = milestone_ids[row.milestone_id]
            evidence = sources.store_evidence(SourceEvidenceCreate(
                document_id=result.document_id, evidence_type="CSV_ROW", ordinal=row.ordinal, row_values=row.raw,
                content_sha256=hash_bytes(json.dumps(row.raw, sort_keys=True, ensure_ascii=False).encode("utf-8")),
                source_date=row.effective, validation_status="VERIFIED",
            ))
            evidence_ids[row.ordinal] = evidence.id
            sources.associate(EvidenceAssociationCreate(
                evidence_id=evidence.id, project_id=project_id, milestone_id=milestone_id, status="VERIFIED",
            ))
            result.source_rows_created += 1
            snapshot_key = milestone_id, row.effective
            if snapshot_key in seen:
                result.register_snapshots_reused += 1
            else:
                milestone_repo.store_snapshot(MilestoneSnapshotCreate(
                    milestone_id=milestone_id, import_id=result.import_id, source_evidence_id=evidence.id, **row.facts,
                ))
                result.register_snapshots_created += 1
                seen.add(snapshot_key)
        for (project_key, effective), group in finances.items():
            first = group[0]
            financial_repo.store_snapshot(FinancialSnapshotCreate(
                project_id=project_ids[project_key], import_id=result.import_id, source_effective_date=effective,
                approved_rupees=first.approved_rupees, spent_rupees=first.spent_rupees,
                evidence_ids=tuple(evidence_ids[row.ordinal] for row in group),
            ))
            result.financial_snapshots_created += 1
            result.financial_snapshots_reused += len(group) - 1
