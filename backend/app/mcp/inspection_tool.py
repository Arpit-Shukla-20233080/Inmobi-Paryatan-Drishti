"""Exact inspection reads and lazy access to existing semantic retrieval."""
from datetime import date
import sqlite3
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.chunking import sections
from app.ai.embedding_service import EmbeddingService, EvidenceError
from app.mcp.contracts import EvidencePassage, Failure, InspectionOperation as Op, InspectionResult, ToolError
from app.mcp.read_support import bounded_page, citation, resolve_scope, source_scope
from app.mcp.vector_snapshot import VectorSnapshot, vector_files
from app.models.records import SourceDocument, SourceEvidence
from app.repositories.evidence import SourceRepository
from app.services.evidence_retrieval import EvidenceRetrieval, SearchRequest
from app.services.extraction_service import eligible
from app.services.indexing_service import IndexingService


DEPENDENCY_ERRORS = {
    "INDEX_MISSING": ToolError.INDEX_UNAVAILABLE,
    "VECTOR_STORE_FAILURE": ToolError.INDEX_UNAVAILABLE,
    "INCOMPATIBLE_INDEX": ToolError.INDEX_INCOMPLETE,
    "INDEX_INCOMPLETE": ToolError.INDEX_INCOMPLETE,
    "CORRUPT_OR_STALE_SOURCE": ToolError.INDEX_INCOMPLETE,
    "EMBEDDING_MODEL_UNAVAILABLE": ToolError.EMBEDDING_UNAVAILABLE,
    "EMBEDDING_GENERATION_FAILED": ToolError.EMBEDDING_UNAVAILABLE,
    "INVALID_QUERY": ToolError.INVALID_ARGUMENTS,
    "UNKNOWN_PROJECT": ToolError.PROJECT_NOT_FOUND,
    "INVALID_MILESTONE_SCOPE": ToolError.SCOPE_CONFLICT,
}


def eligible_date(day, args, cutoff):
    if day is None:
        return args.include_undated
    return day <= cutoff and (args.date_from is None or day >= args.date_from)


def passage(session, row, start, end, mids, relation, **ranking):
    ref = citation(session, row, quote=row.page_text[start:end], offsets=(start, end), scoped_milestones=mids)
    return EvidencePassage(**ref.model_dump(exclude={"association_status"}), page_number=ref.ordinal,
        inspection_date=ref.source_effective_date, original_passage=ref.quotation, evidence_scope=relation,
        association_status="UNRESOLVED" if relation == "unresolved" else ref.association_status, **ranking)


class InspectionTool:
    def __init__(self, engine, settings):
        self.engine = engine
        self.settings = settings
        self.retrieval = None
        self.encoder = None
        self.snapshot = None
        self.snapshot_refresh_ms = None

    def close(self):
        self.retrieval = None
        if self.snapshot is not None:
            self.snapshot.close()
            self.snapshot = None

    def search_service(self):
        from filelock import FileLock, Timeout

        path = self.settings.storage_directories[1]
        if not path.is_dir():
            raise EvidenceError("INDEX_MISSING")
        try:
            with FileLock(str(path) + ".lock", timeout=0):
                return self._published_index(path)
        except Timeout:
            raise EvidenceError("INDEX_INCOMPLETE") from None

    def _published_index(self, path):
        self.snapshot_refresh_ms = None
        if self.snapshot is not None and self.snapshot.stamp != vector_files(path):
            self.close()
        if self.retrieval is None:
            vector_files(path)
            if self.encoder is None:
                self.encoder = EmbeddingService(self.settings).load()
            started = perf_counter()
            self.snapshot = VectorSnapshot(path, self.settings.chroma_collection_name, self.encoder.fingerprint())
            self.snapshot_refresh_ms = round((perf_counter()-started)*1000,3)
            self.retrieval = EvidenceRetrieval(IndexingService(self.engine, self.encoder, self.snapshot.repository))
        return self.retrieval

    def run(self, args, result: InspectionResult):
        if args.operation == Op.WARM:
            try:
                if self.encoder is None:
                    self.encoder = EmbeddingService(self.settings).load()
                self.encoder.encode(["inspection progress"], query=True)
                result.bge_ready = True
                self.search_service()
                result.snapshot_ready = self.snapshot is not None
                result.snapshot_refresh_ms = self.snapshot_refresh_ms
            except (EvidenceError,OSError,sqlite3.Error) as exc:
                result.status = "FAILED"
                result.error = DEPENDENCY_ERRORS.get(str(exc), ToolError.INDEX_UNAVAILABLE)
            return result
        day = result.review_date
        cutoff = min(day, args.date_to or day)
        with Session(self.engine) as session:
            project, milestone = resolve_scope(session, args)
            project_id = project.external_id if project else None
            mid = milestone.external_id if milestone else None
            scope = args.evidence_scope or ("exact" if mid else "all")
            result.applied_scope = args.model_dump(mode="json", exclude_unset=True, exclude={"operation", "query", "review_date"})
            result.applied_scope.update(project_id=project_id, milestone_id=mid, evidence_scope=scope)
            if args.operation == Op.SEARCH:
                return self.semantic(session, args, result, project_id, mid, scope)

            if args.operation == Op.PAGE:
                repo = SourceRepository(session)
                row = (repo.pdf_page_by_evidence_id(args.evidence_id) if args.evidence_id else
                       repo.pdf_page(args.document_id, args.page_number))
                if row is None:
                    raise Failure(ToolError.EVIDENCE_NOT_FOUND)
                if row.validation_status != "VERIFIED" or row.document.processing_status != "SUCCEEDED":
                    raise Failure(ToolError.NO_ELIGIBLE_EVIDENCE)
                rows = [row]
            else:
                rows = session.scalars(eligible().join(SourceDocument, SourceDocument.id == SourceEvidence.document_id)
                    .where(SourceEvidence.evidence_type == "PDF_PAGE", SourceEvidence.validation_status == "VERIFIED",
                           SourceDocument.processing_status == "SUCCEEDED")
                    .order_by(SourceEvidence.source_date.desc(), SourceEvidence.document_id, SourceEvidence.ordinal))

            values = []
            for row in rows:
                source_project, associated = source_scope(session, row)
                if project_id and source_project != project_id:
                    if args.operation == Op.PAGE:
                        raise Failure(ToolError.SCOPE_CONFLICT)
                    continue
                if not eligible_date(row.source_date, args, cutoff):
                    continue
                if scope == "all":
                    relation = "unresolved" if not source_project else "project"
                    values.append(passage(session, row, 0, len(row.page_text), associated, relation))
                    continue
                for left, right, mids, unresolved in sections(row.page_text, associated):
                    relation = "unresolved" if unresolved or not source_project else "project" if not mids else (
                        "sibling" if mid and mid not in mids else "exact")
                    if scope == relation:
                        values.append(passage(session, row, left, right, mids, relation))
            result.total_eligible_results = len(values)
            if args.operation == Op.PAGE:
                if not values:
                    raise Failure(ToolError.NO_ELIGIBLE_EVIDENCE)
                result.evidence, result.result_count = values, len(values)
                return result
            if not values:
                result.error = ToolError.NO_ELIGIBLE_EVIDENCE
            return bounded_page(result, values, args, self.settings, lambda page: setattr(result, "evidence", page))

    def semantic(self, session, args, result, project_id, mid, scope):
        request = SearchRequest(query=args.query, project_id=project_id, milestone_id=mid, review_date=result.review_date,
            date_from=args.date_from, date_to=args.date_to, top_k=args.top_k, evidence_scope=scope,
            include_undated=args.include_undated)
        try:
            search = self.search_service().search(request)
        except (EvidenceError, OSError, sqlite3.Error) as exc:
            raise Failure(DEPENDENCY_ERRORS.get(str(exc), ToolError.INDEX_UNAVAILABLE)) from None
        result.index_coverage_status = search["index_coverage_status"]
        result.total_eligible_results = search.get("total_eligible_results")
        result.query_embedding_ms = search.get("query_embedding_ms")
        result.snapshot_refresh_ms = self.snapshot_refresh_ms
        status = search["retrieval_status"]
        if status in {"NO_ELIGIBLE_EVIDENCE", "EMPTY_RESULTS"}:
            result.error = ToolError.NO_ELIGIBLE_EVIDENCE
        elif status != "SUCCEEDED":
            raise Failure(DEPENDENCY_ERRORS.get(status, ToolError.INDEX_UNAVAILABLE))
        values = []
        for hit in search["results"]:
            row = session.get(SourceEvidence, hit["evidence_id"])
            if row is None:
                raise Failure(ToolError.INDEX_INCOMPLETE)
            value = passage(session, row, *hit["original_source_offsets"], hit["applicable_milestone_ids"],
                            hit["evidence_scope"], rank=hit["rank"], cosine_distance=hit["cosine_distance"])
            if (value.original_passage != hit["original_passage"] or value.document_id != hit["document_id"]
                    or value.source_filename != hit["source_filename"] or value.page_number != hit["page_number"]
                    or value.project_id != hit["project_id"] or value.inspection_date != (
                        date.fromisoformat(hit["inspection_date"]) if hit["inspection_date"] else None)):
                raise Failure(ToolError.INDEX_INCOMPLETE)
            values.append(value)
        return bounded_page(result, values, args, self.settings, lambda page: setattr(result, "evidence", page))

