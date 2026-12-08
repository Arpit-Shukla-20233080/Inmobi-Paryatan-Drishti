"""Store PDF pages and exact, independently verified register associations."""

import json
from pathlib import Path
import re
from time import monotonic
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.engine import Engine
from app.models.records import EvidenceAssociation, Project, SourceDocument, SourceEvidence
from sqlalchemy.exc import SQLAlchemyError

from app.ingestion.document_import import DocumentImporter, ImportConflict
from app.ingestion.pdf_extractor import (
    DEFAULT_MAX_BYTES, DEFAULT_MAX_PAGES, DEFAULT_MAX_TEXT_CHARS, PageMetadata, PdfImportResult, PdfIssue, extract_pdf,
)
from app.models.types import ProcessingStatus
from app.repositories.evidence import SourceRepository
from app.repositories.register import MilestoneRepository, ProjectRepository
from app.schemas.persistence import EvidenceAssociationCreate, SourceDocumentCreate, SourceEvidenceCreate


PACKAGE = re.compile(r"(?im)^(?:Contract / Package No\.|Contract Agreement|G\.O\. Reference|"
                     r"Shasanadesh \(G\.O\.\) No\. & Date):[ \t]*(\S+)")
STRUCTURE = re.compile(r"(?im)^(?:Number of (?:bridge|culvert) \(if any\)|(?:Bridge/Culvert|Bridge) "
                       r"structural(?:/ID)? number|Name of the Bridge/ID of the bridge):[ \t]*([^\n]+)")


def page_keys(text):
    keys = set(PACKAGE.findall(text))
    for value in STRUCTURE.findall(text):
        keys.add(value.strip().rsplit(" / ", 1)[-1])
    return keys


class InspectionBatchResult(BaseModel):
    status: Literal["SUCCEEDED", "PARTIAL", "FAILED"]
    documents: list[PdfImportResult]
    succeeded: int
    duplicates: int
    unsuccessful: int


def summarize_batch(results: list[PdfImportResult]) -> InspectionBatchResult:
    succeeded = sum(item.status == ProcessingStatus.SUCCEEDED for item in results)
    duplicates = sum(item.status == ProcessingStatus.DUPLICATE for item in results)
    unsuccessful = len(results) - succeeded - duplicates
    if not results or unsuccessful == len(results):
        status = "FAILED"
    elif unsuccessful:
        status = "PARTIAL"
    else:
        status = "SUCCEEDED"
    return InspectionBatchResult(status=status, documents=results, succeeded=succeeded, duplicates=duplicates,
                                 unsuccessful=unsuccessful)


class InspectionImporter(DocumentImporter):
    def __init__(self, engine: Engine, documents: Path, *, max_bytes: int = DEFAULT_MAX_BYTES,
                 max_pages: int = DEFAULT_MAX_PAGES, max_text_chars: int = DEFAULT_MAX_TEXT_CHARS, reference_projects=None):
        super().__init__(engine, documents, event_type="INSPECTION_IMPORT")
        self.max_bytes = max_bytes
        self.reference_projects = reference_projects or {}
        self.max_pages = max_pages
        self.max_text_chars = max_text_chars

    _extract = staticmethod(extract_pdf)

    def import_bytes(self, content: bytes, filename: str, *, expected_pages: int | None = None) -> PdfImportResult:
        start = monotonic()
        result, pages = self._extract(content, filename, max_bytes=self.max_bytes, max_pages=self.max_pages,
                                    max_text_chars=self.max_text_chars, expected_pages=expected_pages)
        if result.status == ProcessingStatus.SUCCEEDED:
            try:
                committed = self._write(content, pages, result)
                committed.duration_ms = int((monotonic() - start) * 1000)
                return committed
            except ImportConflict as exc:
                result.status = ProcessingStatus.REJECTED
                result.errors.append(PdfIssue(code=exc.problem.code, message=exc.problem.message))
            except (SQLAlchemyError, OSError, ValueError, RuntimeError) as exc:
                result.status = ProcessingStatus.FAILED
                code = "SOURCE_STORAGE_FAILED" if isinstance(exc, OSError) else "PERSISTENCE_FAILED"
                result.errors.append(PdfIssue(code=code, message="PDF import rolled back. Check storage and database configuration."))
        try:
            self._record_failure(result, detail=self._attempt_detail(result))
        except (SQLAlchemyError, OSError, ValueError, RuntimeError):
            result.warnings.append("The unsuccessful attempt and audit record could not be saved.")
        result.duration_ms = int((monotonic() - start) * 1000)
        return result

    def _attempt_detail(self, result):
        return {"page_metadata": [page.model_dump(mode="json") for page in result.pages]}

    def _write(self, content, pages, base):
        with self._transaction() as session:
            sources = SourceRepository(session)
            document = sources.by_checksum(base.file_checksum)
            if document is not None:
                previous = self._previous_success(session, document.id)
                if previous is not None:
                    self._verify_storage(document.storage_ref, content)
                    resolved = [PageMetadata.model_validate(page) for page in json.loads(previous.detail)["page_metadata"]]
                    result = base.model_copy(update={
                        "status": ProcessingStatus.DUPLICATE, "document_id": document.id, "duplicate_of": previous.id,
                        "pages": resolved,
                    })
                    self._set_unresolved(result)
                    self._attempt(session, result, document.id)
                    self._audit(session, result)
                    return result
            storage_ref = document.storage_ref if document else f"inspections/{base.file_checksum}.pdf"
            self._store_bytes(storage_ref, content)
            document = sources.store_document(SourceDocumentCreate(
                document_type="INSPECTION_PDF", original_filename=base.filename, storage_ref=storage_ref,
                sha256=base.file_checksum, size_bytes=len(content), page_count=base.total_pages,
            ))
            result = base.model_copy(deep=True)
            result.document_id = document.id
            project_repo, milestone_repo = ProjectRepository(session), MilestoneRepository(session)
            for extracted, info in zip(pages, result.pages, strict=True):
                if info.extraction_method == "OCR_FALLBACK" and info.extraction_status == "EXTRACTED":
                    self._resolve_references(extracted.text, info, project_repo)
                    project = project_repo.by_external_id(info.project_references[0]) if len(info.project_references) == 1 else None
                    milestones = [milestone_repo.by_external_id(key) for key in info.milestone_references]
                    if not (project and info.inspection_date and milestones and
                            all(m and m.project_id == project.id for m in milestones)):
                        info.extraction_status = "NEEDS_REVIEW"
                evidence = sources.store_evidence(SourceEvidenceCreate(
                    document_id=document.id, evidence_type="PDF_PAGE", ordinal=info.page_number,
                    page_text=extracted.text, content_sha256=info.text_checksum, source_date=info.inspection_date,
                    validation_status="VERIFIED" if info.extraction_status == "EXTRACTED" else "PENDING",
                ))
                info.evidence_id = evidence.id
                result.evidence_records_created += 1
                if info.extraction_status == "EXTRACTED":
                    self._resolve_references(extracted.text, info, project_repo)
                    self._associate(sources, project_repo, milestone_repo, result, info)
            self._set_unresolved(result)
            self._verify_storage(storage_ref, content)
            sources.set_document_processing(document.id, ProcessingStatus.SUCCEEDED, page_count=result.total_pages)
            self._attempt(session, result, document.id, detail=self._attempt_detail(result))
            self._audit(session, result, result.evidence_records_created)
            return result

    def _resolve_references(self, text, info, projects):
        # Only explicit source labels and exact lookup keys may extend page scope.
        references = set(info.project_references)
        keys = page_keys(text)
        for key in keys:
            if key in self.reference_projects:
                references.update(self.reference_projects[key])
                continue
            # Anchor an alias only in an already imported page with an explicit verified project ID.
            anchored = (select(SourceEvidence.page_text, Project.external_id)
                .join(EvidenceAssociation, EvidenceAssociation.evidence_id == SourceEvidence.id)
                .join(Project, Project.id == EvidenceAssociation.project_id)
                .join(SourceDocument, SourceDocument.id == SourceEvidence.document_id)
                .where(EvidenceAssociation.status == "VERIFIED", EvidenceAssociation.milestone_id.is_(None),
                       SourceDocument.processing_status == "SUCCEEDED", SourceEvidence.validation_status == "VERIFIED",
                       SourceEvidence.page_text.contains(key, autoescape=True)))
            for prior_text, project in projects.session.execute(anchored):
                if key in page_keys(prior_text) and re.findall(r"(?im)^Project ID:[ \t]*(\S+)\s*$", prior_text) == [project]:
                    references.add(project)
        job = re.findall(r"(?im)^Job Name:[ \t]*([^\n]+)", text)
        for name in job:
            references.update(projects.session.scalars(select(Project.external_id).where(Project.name == name.strip())))
        if re.search(r"(?im)^Columns:.*\| Project ID \|", text):
            references.update(re.findall(r"(?m)^[^|\n]+\|[ \t]*([\w.-]+)[ \t]*\|", text))
        info.project_references = sorted(references)
        if (keys or job) and not references:
            info.project_status = "UNKNOWN"

    def _associate(self, sources, projects, milestones, result, info):
        stem = Path(result.filename).stem
        candidate = re.sub(r"(?i)_inspection$", "", stem)
        filename_hint = candidate if projects.by_external_id(candidate) or (
            stem != candidate and re.fullmatch(r"[A-Z][A-Z0-9]*-[0-9]+", candidate)
        ) else None
        if not info.project_references:
            if info.project_status != "UNKNOWN":
                info.project_status = "MISSING"
            return
        if len(info.project_references) != 1 or (filename_hint and filename_hint not in info.project_references):
            info.project_status = "CONFLICT"
            return
        project = projects.by_external_id(info.project_references[0])
        if project is None:
            info.project_status = "UNKNOWN"
            return
        sources.associate(EvidenceAssociationCreate(
            evidence_id=info.evidence_id, project_id=project.id, status="VERIFIED",
        ))
        info.project_status, info.verified_project = "VERIFIED", project.external_id
        result.verified_project_associations += 1
        for reference in info.milestone_references:
            milestone = milestones.by_external_id(reference)
            if milestone is None or milestone.project_id != project.id:
                continue
            sources.associate(EvidenceAssociationCreate(
                evidence_id=info.evidence_id, project_id=project.id, milestone_id=milestone.id, status="VERIFIED",
            ))
            result.verified_milestone_associations += 1
            info.verified_milestones.append(reference)
        if info.milestone_references:
            info.milestone_status = "VERIFIED" if info.verified_milestones == info.milestone_references else "PARTIAL"

    def _set_unresolved(self, result):
        result.unresolved_associations = sum(
            page.extraction_status == "EXTRACTED" and (
                page.project_status != "VERIFIED" or page.milestone_status != "VERIFIED"
            ) for page in result.pages
        )
        if result.unresolved_associations:
            result.warnings.append("Some page associations remain pending or conflict with source evidence.")
