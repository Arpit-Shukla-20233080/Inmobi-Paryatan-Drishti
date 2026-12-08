"""Shared transaction, audit, and content-addressed storage for source imports."""

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.ingestion.import_contracts import issue
from app.models.records import SourceImport
from app.models.types import ProcessingStatus
from app.repositories.evidence import SourceRepository
from app.repositories.reports import AuditRepository
from app.schemas.persistence import AuditEventCreate, SourceImportCreate


def hash_bytes(content):
    return sha256(content).hexdigest()


class ImportConflict(ValueError):
    def __init__(self, code, message, row=None, field=None):
        self.problem = issue(code, message, row, field)
        super().__init__(message)


class DocumentImporter:
    def __init__(self, engine, documents: Path, *, event_type: str):
        self.engine = engine
        self.documents = documents.resolve()
        self.event_type = event_type

    @contextmanager
    def _transaction(self):
        with self.engine.connect().execution_options(sqlite_begin_immediate=True) as connection:
            with Session(connection) as session, session.begin():
                self._require_schema(session)
                yield session

    def _require_schema(self, session):
        version_table = session.execute(text(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'alembic_version'"
        )).scalar_one_or_none()
        head = session.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none() if version_table else None
        if self.event_type == "REGISTER_IMPORT" and head not in {"0006", "0007", "0008", "0009"}:
            raise ImportConflict("MIGRATION_REQUIRED", "Upgrade the database before importing a register")
        if head not in {"0001", "0002", "0003", "0004", "0005", "0006", "0007", "0008", "0009"}:
            raise ImportConflict("MIGRATION_REQUIRED", "Apply the approved Alembic migration before importing")

    def _previous_success(self, session, document_id):
        return session.scalar(select(SourceImport).filter_by(
            document_id=document_id, status=ProcessingStatus.SUCCEEDED,
        ).order_by(SourceImport.version).limit(1))

    def _attempt(self, session, result, document_id, *, pending=False, detail=None):
        latest = session.scalar(select(func.max(SourceImport.version)).where(SourceImport.document_id == document_id))
        record = SourceRepository(session).record_import(SourceImportCreate(
            document_id=document_id, version=(latest or 0) + 1,
            status=ProcessingStatus.PROCESSING if pending else result.status,
            detail=json.dumps({
                "file_checksum": result.file_checksum, "duplicate_of": result.duplicate_of,
                "errors": [item.model_dump(exclude={"message"}, exclude_none=True) for item in result.errors],
                **(detail or {}),
            }),
        ))
        result.import_id = record.id

    def _record_failure(self, result, *, detail=None):
        attempt = result.model_copy()
        with self._transaction() as session:
            document = SourceRepository(session).by_checksum(result.file_checksum)
            attempt.document_id = document.id if document is not None else None
            self._attempt(session, attempt, attempt.document_id, detail=detail)
            self._audit(session, attempt)
        result.import_id, result.document_id = attempt.import_id, attempt.document_id

    def _audit(self, session, result, count=0):
        AuditRepository(session).record(AuditEventCreate(
            event_type=self.event_type, entity_type="source_import", entity_identifier=str(result.import_id),
            outcome=result.status.value, details={
                "code": result.errors[0].code if result.errors else result.status.value, "count": count,
            },
        ))

    def _source_path(self, ref):
        target = self.documents / ref
        if not target.is_relative_to(self.documents) or target.resolve() != target:
            raise OSError("Unsafe stored source reference")
        return target

    def _verify_storage(self, ref, content):
        target = self._source_path(ref)
        with target.open("rb") as source:
            if source.read(len(content) + 1) != content:
                raise OSError("Stored source checksum mismatch")

    def _store_bytes(self, ref, content):
        target = self._source_path(ref)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            with NamedTemporaryFile(dir=target.parent, prefix=".ingestion-", delete=False) as staging:
                temporary = Path(staging.name)
            try:
                with temporary.open("wb") as staging:
                    staging.write(content)
                    staging.flush()
                    os.fsync(staging.fileno())
                try:
                    os.link(temporary, target)
                except FileExistsError:
                    pass
            finally:
                temporary.unlink()
        self._verify_storage(ref, content)
