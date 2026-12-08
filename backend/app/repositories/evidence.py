from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.records import EvidenceAssociation, SourceDocument, SourceEvidence, SourceImport
from app.models.types import AssociationStatus, DocumentType, EvidenceType, ProcessingStatus, ValidationStatus
from app.schemas.persistence import EvidenceAssociationCreate, SourceDocumentCreate, SourceEvidenceCreate, SourceImportCreate


class PersistenceConflict(ValueError):
    """A stable identity already has incompatible values."""


class HistoricalConflict(PersistenceConflict):
    def __init__(self, effective_date: date, record_ids: tuple[int, ...]):
        self.effective_date = effective_date
        self.record_ids = record_ids
        super().__init__(f"Conflicting records effective {effective_date}: {record_ids}")


def require(session, model, record_id):
    value = session.get(model, record_id)
    if value is None:
        raise ValueError(f"{model.__name__} {record_id} does not exist")
    return value


def add(session, model, fields):
    row = model(**fields)
    session.add(row)
    session.flush()
    return row


def scoped_evidence(session, evidence_id, project_id, milestone_id=None, *, verified=True, as_of=None):
    evidence = require(session, SourceEvidence, evidence_id)
    if as_of is not None and evidence.source_date is not None and evidence.source_date > as_of:
        raise ValueError("Evidence is dated after the applicable source or review date")
    if verified and evidence.validation_status != ValidationStatus.VERIFIED:
        raise ValueError("Evidence content has not been verified")
    if project_id is not None:
        scope = select(EvidenceAssociation.id).where(
            EvidenceAssociation.evidence_id == evidence_id, EvidenceAssociation.project_id == project_id
        )
        if milestone_id is not None:
            scope = scope.where(EvidenceAssociation.milestone_id == milestone_id)
        if verified:
            scope = scope.where(EvidenceAssociation.status == AssociationStatus.VERIFIED)
        if session.scalar(scope.limit(1)) is None:
            raise ValueError("Evidence has no eligible association in this scope")
    return evidence


def register_evidence(session, evidence_id, import_id, project_id, milestone_id=None, *, as_of=None):
    evidence = scoped_evidence(session, evidence_id, project_id, milestone_id, as_of=as_of)
    source_import = require(session, SourceImport, import_id)
    if evidence.evidence_type != EvidenceType.CSV_ROW or source_import.document_id != evidence.document_id:
        raise ValueError("The register row must belong to the file referenced by the import")
    return evidence


class SourceRepository:
    def __init__(self, session: Session):
        self.session = session

    def document(self, document_id: int) -> SourceDocument | None:
        return self.session.get(SourceDocument, document_id)

    def by_checksum(self, sha256: str) -> SourceDocument | None:
        return self.session.scalar(select(SourceDocument).where(SourceDocument.sha256 == sha256))

    def store_document(self, data: SourceDocumentCreate) -> SourceDocument:
        existing = self.by_checksum(data.sha256)
        if existing:
            if existing.document_type != data.document_type or existing.size_bytes != data.size_bytes or (
                existing.page_count is not None and data.page_count is not None
                and existing.page_count != data.page_count
            ):
                raise PersistenceConflict("Conflicting metadata for an existing checksum")
            return existing
        return add(self.session, SourceDocument, data.model_dump())

    def record_import(self, data: SourceImportCreate) -> SourceImport:
        return add(self.session, SourceImport, data.model_dump())

    def set_document_processing(
        self, document_id: int, status: ProcessingStatus, *, page_count: int | None = None
    ) -> SourceDocument:
        document = require(self.session, SourceDocument, document_id)
        if page_count is not None:
            if document.document_type != DocumentType.INSPECTION_PDF or page_count < 1:
                raise ValueError("A positive page count applies only to inspection PDFs")
            if document.page_count not in (None, page_count):
                raise PersistenceConflict("The original document already has a different page count")
            last_page = self.session.scalar(select(func.max(SourceEvidence.ordinal)).where(
                SourceEvidence.document_id == document.id,
            ))
            if last_page is not None and page_count < last_page:
                raise PersistenceConflict("Page count is below an existing page number")
            document.page_count = page_count
        document.processing_status = status
        self.session.flush()
        return document

    def set_import_status(self, import_id: int, status: ProcessingStatus) -> SourceImport:
        row = require(self.session, SourceImport, import_id)
        if row.status not in {ProcessingStatus.PENDING, ProcessingStatus.PROCESSING} and row.status != status:
            raise PersistenceConflict("Terminal import attempts retain their recorded outcome")
        row.status = status
        self.session.flush()
        return row

    def set_evidence_validation(self, evidence_id: int, status: ValidationStatus) -> SourceEvidence:
        row = require(self.session, SourceEvidence, evidence_id)
        if row.validation_status == ValidationStatus.VERIFIED and status != row.validation_status:
            raise PersistenceConflict("Verified source evidence retains its validation status")
        row.validation_status = status
        self.session.flush()
        return row

    def store_evidence(self, data: SourceEvidenceCreate) -> SourceEvidence:
        document = require(self.session, SourceDocument, data.document_id)
        if data.evidence_type == EvidenceType.PDF_PAGE and document.page_count is not None:
            if data.ordinal > document.page_count:
                raise ValueError("Page number exceeds document page count")
        return add(self.session, SourceEvidence, {**data.model_dump(), "document_type": document.document_type})

    def csv_row(self, document_id: int, data_row: int) -> SourceEvidence | None:
        return self._at(document_id, data_row, EvidenceType.CSV_ROW)

    def pdf_page(self, document_id: int, page: int) -> SourceEvidence | None:
        return self._at(document_id, page, EvidenceType.PDF_PAGE)

    def pdf_page_by_evidence_id(self, evidence_id: int) -> SourceEvidence | None:
        return self.session.scalar(select(SourceEvidence).filter_by(id=evidence_id, evidence_type=EvidenceType.PDF_PAGE))

    def _at(self, document_id: int, ordinal: int, kind: EvidenceType) -> SourceEvidence | None:
        return self.session.scalar(select(SourceEvidence).where(
            SourceEvidence.document_id == document_id, SourceEvidence.ordinal == ordinal,
            SourceEvidence.evidence_type == kind,
        ))

    def associate(self, data: EvidenceAssociationCreate) -> EvidenceAssociation:
        evidence = require(self.session, SourceEvidence, data.evidence_id)
        if evidence.evidence_type == EvidenceType.CSV_ROW and data.status == AssociationStatus.VERIFIED:
            verified_scopes = self.session.scalars(select(EvidenceAssociation).filter_by(
                evidence_id=evidence.id, status=AssociationStatus.VERIFIED,
            ))
            if any(
                link.project_id != data.project_id or (
                    link.milestone_id is not None and data.milestone_id is not None
                    and link.milestone_id != data.milestone_id
                )
                for link in verified_scopes
            ):
                raise PersistenceConflict("A CSV row may establish only one verified milestone scope")
        existing = self.session.scalar(select(EvidenceAssociation).filter_by(
            evidence_id=data.evidence_id, project_id=data.project_id, milestone_id=data.milestone_id,
        ))
        if existing:
            if existing.status == AssociationStatus.VERIFIED and data.status != existing.status:
                raise PersistenceConflict("A verified association cannot be withdrawn in place")
            existing.status = data.status
            self.session.flush()
            return existing
        return add(self.session, EvidenceAssociation, data.model_dump())

    def associations(self, evidence_id: int) -> list[EvidenceAssociation]:
        return list(self.session.scalars(select(EvidenceAssociation).filter_by(evidence_id=evidence_id).order_by(
            EvidenceAssociation.project_id, EvidenceAssociation.milestone_id
        )))
