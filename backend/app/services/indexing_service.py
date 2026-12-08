"""Compute and reconcile the inspection collection against authoritative evidence."""
from hashlib import file_digest, sha256
import json
from pathlib import Path
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.chunking import chunk_id, chunks
from app.ai.embedding_service import EvidenceError
from app.core.config import ROOT
from app.models.records import Milestone, Project, SourceDocument, SourceEvidence, SourceImport
from app.repositories.evidence import SourceRepository
from app.repositories.vector_repository import vector_operation


class IndexingService:
    def __init__(self, engine, encoder, vectors):
        self.engine = engine
        self.encoder = encoder
        self.vectors = vectors

    def inventory(self):
        settings = self.encoder.settings
        root = (ROOT / (settings.document_storage_directory or settings.storage_root / "documents")).resolve()
        fingerprint = self.encoder.fingerprint()
        records, pages, failed, checked = {}, {}, [], {}
        with Session(self.engine) as session:
            repo = SourceRepository(session)
            rows = session.scalars(select(SourceEvidence).join(
                SourceDocument, SourceEvidence.document_id == SourceDocument.id
            ).where(SourceEvidence.evidence_type == "PDF_PAGE", SourceDocument.processing_status == "SUCCEEDED",
                    ~((SourceEvidence.validation_status != "VERIFIED") & SourceDocument.original_filename.like("S09%")),
                    select(SourceImport.id).where(SourceImport.document_id == SourceEvidence.document_id,
                                                  SourceImport.status == "SUCCEEDED").exists()
                    ).order_by(SourceEvidence.id))
            for row in rows:
                doc = row.document
                if doc.id not in checked:
                    path = (root / doc.storage_ref).resolve()
                    try:
                        if not path.is_relative_to(root):
                            raise OSError("Invalid document path")
                        with path.open("rb") as stream:
                            checked[doc.id] = file_digest(stream, "sha256").hexdigest() == doc.sha256
                    except OSError:
                        checked[doc.id] = False
                text = row.page_text
                checksum = sha256(text.encode()).hexdigest()
                pages[row.id] = []
                if not checked[doc.id] or checksum != row.content_sha256 or row.validation_status != "VERIFIED":
                    failed.append(row.id)
                    continue
                links = [link for link in repo.associations(row.id) if link.status == "VERIFIED"]
                projects = {link.project_id for link in links}
                project = session.get(Project, next(iter(projects))).external_id if len(projects) == 1 else ""
                milestones = {session.get(Milestone, link.milestone_id).external_id
                              for link in links if project and link.milestone_id is not None}
                for ordinal, (start, end, scope, ambiguous) in enumerate(chunks(text, milestones, self.encoder)):
                    cid = chunk_id(row.id, checksum, start, end, fingerprint)
                    pages[row.id].append(cid)
                    metadata = dict(
                        chunk_id=cid, evidence_id=row.id, document_id=doc.id, source_filename=Path(doc.original_filename).name,
                        source_type="PDF_PAGE", source_page=row.ordinal, source_text_checksum=checksum,
                        chunk_index=ordinal, original_start_offset=start, original_end_offset=end,
                        external_project_id=project, verified_milestone_scope=json.dumps(scope),
                        association_status="UNRESOLVED" if ambiguous or not project else "EXACT" if scope else "PROJECT",
                        source_effective_date=row.source_date.isoformat() if row.source_date else "",
                        date_ordinal=row.source_date.toordinal() if row.source_date else 0,
                        embedding_model=settings.embedding_model, embedding_dimension=settings.embedding_dimension,
                        embedding_fingerprint=fingerprint, chunking_version=settings.chunking_version,
                    )
                    records[cid] = (text[start:end], metadata)
                if not pages[row.id]:
                    failed.append(row.id)
        return records, pages, failed

    @staticmethod
    def compare(collection, records):
        with vector_operation():
            stored = collection.get(include=["documents", "metadatas"]) if collection is not None else {
                "ids": [], "documents": [], "metadatas": []}
        actual = dict(zip(stored["ids"], zip(stored["documents"], stored["metadatas"])))
        missing = sorted(records.keys() - actual.keys())
        orphaned = sorted(actual.keys() - records.keys())
        stale = sorted(cid for cid in records.keys() & actual.keys() if records[cid] != actual[cid])
        return missing, orphaned, stale, len(actual)

    def run(self, *, evidence_id=None, evidence_ids=None, project=None, dry_run=False, check=False, fresh=False):
        start = perf_counter()
        records, pages, failed = self.inventory()
        selected = {cid for cid, (_, data) in records.items() if
                    (evidence_id is None or data["evidence_id"] == evidence_id)
                    and (evidence_ids is None or data["evidence_id"] in evidence_ids)
                    and (project is None or data["external_project_id"] == project)}
        if (evidence_id is not None or project is not None) and not selected:
            raise EvidenceError("NO_ELIGIBLE_EVIDENCE")
        try:
            collection = self.vectors.open(create=not (dry_run or check), fresh=fresh)
        except EvidenceError as exc:
            if str(exc) != "INDEX_MISSING":
                raise
            collection = None
        missing, orphaned, stale, count = self.compare(collection, records)
        pending = sorted(selected & set(missing + stale))
        embedded = 0
        calls = 0
        embedding_ms = 0
        if collection is not None and not (dry_run or check):
            batch = self.encoder.settings.embedding_batch_size
            for offset in range(0, len(pending), batch):
                ids = pending[offset:offset + batch]
                passages, metadata = zip(*(records[cid] for cid in ids))
                tick = perf_counter()
                vectors = self.encoder.encode(passages)
                embedding_ms += (perf_counter() - tick) * 1000
                calls += 1
                with vector_operation():
                    collection.upsert(ids=ids, documents=list(passages), embeddings=vectors, metadatas=list(metadata))
                embedded += len(ids)
            if evidence_ids and orphaned:
                with vector_operation():
                    existing = collection.get(ids=orphaned,include=["metadatas"])
                    obsolete = [cid for cid,meta in zip(existing["ids"],existing["metadatas"],strict=True)
                                if meta.get("evidence_id") in evidence_ids and meta.get("evidence_id") not in failed]
                    if obsolete:
                        collection.delete(ids=obsolete)
            missing, orphaned, stale, count = self.compare(collection, records)
        if collection is not None and not (dry_run or check or missing or stale or orphaned or failed) and hasattr(self.vectors, "client"):
            from app.services.portfolio_rollups import publish
            publish(self, records)
        bad = set(missing + stale)
        complete_pages = sum(bool(ids) and not bad.intersection(ids) for ids in pages.values())
        return dict(status="INDEX_MISSING" if collection is None else
                    "INDEX_INCOMPLETE" if bad or orphaned or failed else "COMPLETE",
                    eligible_pages=len(pages), indexed_pages=complete_pages, failed_pages=failed,
                    incomplete_pages=len(pages)-complete_pages, generated_chunks=len(records), selected_chunks=len(selected),
                    planned_embeddings=len(pending), newly_embedded=embedded, reused_chunks=len(selected)-len(pending),
                    embedding_calls=calls, persisted_vectors=count, missing=missing, orphaned=orphaned, stale=stale,
                    embedding_ms=round(embedding_ms, 3), elapsed_ms=round((perf_counter()-start)*1000, 3),
                    model=self.encoder.metadata())

