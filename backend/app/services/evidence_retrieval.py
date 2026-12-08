"""Validated semantic and exact inspection evidence retrieval."""
from datetime import date
import json
import math
from time import perf_counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.ai.embedding_service import EvidenceError
from app.repositories.evidence import SourceRepository
from app.repositories.register import MilestoneRepository, ProjectRepository
from app.repositories.vector_repository import vector_operation


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=4000)
    project_id: str | None = None
    milestone_id: str | None = None
    review_date: date | None = None
    date_from: date | None = None
    date_to: date | None = None
    top_k: int | None = Field(default=None, ge=1, le=20, strict=True)
    evidence_scope: Literal["exact", "project", "sibling", "unresolved", "all"] | None = None
    include_undated: bool = False

    @model_validator(mode="after")
    def check_filters(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("Invalid date range")
        if self.evidence_scope == "sibling" and not self.milestone_id:
            raise ValueError("Sibling scope needs a milestone")
        return self


def exact_page(engine, *, evidence_id=None, document_id=None, page=None):
    if evidence_id is not None:
        if evidence_id < 1 or document_id is not None or page is not None:
            raise ValueError("Specify one exact source location")
    elif document_id is None or page is None or min(document_id, page) < 1:
        raise ValueError("Specify a positive document ID and one-based page")
    with Session(engine) as session:
        repo = SourceRepository(session)
        value = (repo.pdf_page_by_evidence_id(evidence_id) if evidence_id is not None
                 else repo.pdf_page(document_id, page))
        if value is None:
            return None
        return dict(evidence_id=value.id, document_id=value.document_id, page_number=value.ordinal,
                    source_filename=value.document.original_filename, original_passage=value.page_text,
                    inspection_date=value.source_date.isoformat() if value.source_date else None)


class EvidenceRetrieval:
    def __init__(self, index):
        self.index = index

    def search(self, request: SearchRequest):
        start = perf_counter()
        settings = self.index.encoder.settings
        limit = request.top_k or settings.retrieval_top_k
        review = request.review_date or settings.review_date
        cutoff = min(review, request.date_to or review)
        project = request.project_id
        milestone = request.milestone_id
        scope = request.evidence_scope or ("exact" if milestone else "all")
        data = dict(model_used=settings.embedding_model, query=request.query,
                    requested_top_k=limit, index_coverage_status="UNKNOWN", results=[], warnings=[],
                    applied_filters=request.model_dump(mode="json", exclude={"query", "top_k"}))

        def finish(status):
            return dict(data, retrieval_status=status, result_count=len(data["results"]),
                        duration_ms=round((perf_counter() - start) * 1000, 3))

        if limit > settings.retrieval_max_top_k or (request.date_from and request.date_from > cutoff):
            return finish("INVALID_QUERY")
        try:
            with Session(self.index.engine) as session:
                if project and not ProjectRepository(session).by_external_id(project):
                    return finish("UNKNOWN_PROJECT")
                if milestone:
                    ref = MilestoneRepository(session).by_external_id(milestone)
                    if not ref or (project and ref.project.external_id != project) or scope == "all":
                        return finish("INVALID_MILESTONE_SCOPE")
                    project = ref.project.external_id
            data["applied_filters"].update(project_id=project, review_date=review.isoformat(), evidence_scope=scope)
            collection = self.index.vectors.open()
            records, _, failed = self.index.inventory()
            missing, orphaned, stale, _ = self.index.compare(collection, records)
            if orphaned or stale or failed:
                data["index_coverage_status"] = "INDEX_INCOMPLETE"
                return finish("CORRUPT_OR_STALE_SOURCE")
            if missing:
                data["index_coverage_status"] = "INDEX_INCOMPLETE"
                return finish("INDEX_INCOMPLETE")
            data["index_coverage_status"] = "COMPLETE"
            candidates = {}
            for cid, (_, metadata) in records.items():
                if project and metadata["external_project_id"] != project:
                    continue
                day = metadata["date_ordinal"]
                if day:
                    if day > cutoff.toordinal() or (request.date_from and day < request.date_from.toordinal()):
                        continue
                elif not request.include_undated:
                    continue
                mids = json.loads(metadata["verified_milestone_scope"])
                relation = metadata["association_status"].lower()
                if mids and milestone and milestone not in mids:
                    relation = "sibling"
                if scope == "all" or scope == relation:
                    candidates[cid] = (relation, mids)
            data["total_eligible_results"] = len(candidates)
            if not candidates:
                return finish("NO_ELIGIBLE_EVIDENCE")
            tick = perf_counter()
            vector = self.index.encoder.encode([request.query], query=True)
            from app.services.portfolio_rollups import MACRO, linked
            if not project and not milestone and MACRO.search(request.query):
                eligible = linked(self.index, records, cutoff, request.date_from, vector, limit)
                candidates = {cid:value for cid,value in candidates.items() if records[cid][1]["evidence_id"] in eligible}
                data["total_eligible_results"] = len(candidates)
                if not candidates:
                    return finish("NO_ELIGIBLE_EVIDENCE")
            data["query_embedding_ms"] = round((perf_counter() - tick) * 1000, 3)
            with vector_operation():
                result = collection.query(query_embeddings=vector, ids=list(candidates),
                                          where={"external_project_id": project} if project else None,
                                          n_results=min(limit, len(candidates)), include=["distances", "metadatas"])
            for rank, (cid, distance, metadata) in enumerate(zip(
                    result["ids"][0], result["distances"][0], result["metadatas"][0], strict=True), 1):
                if cid not in candidates or metadata != records[cid][1] or not math.isfinite(distance):
                    data["results"].clear()
                    return finish("CORRUPT_OR_STALE_SOURCE")
                relation, mids = candidates[cid]
                data["results"].append(dict(chunk_id=cid, evidence_id=metadata["evidence_id"],
                    document_id=metadata["document_id"], source_filename=metadata["source_filename"],
                    page_number=metadata["source_page"], original_passage=records[cid][0],
                    original_source_offsets=[metadata["original_start_offset"], metadata["original_end_offset"]],
                    project_id=metadata["external_project_id"] or None, applicable_milestone_ids=mids,
                    evidence_scope=relation, association_status=metadata["association_status"],
                    inspection_date=metadata["source_effective_date"] or None,
                    cosine_distance=distance, rank=rank))
            return finish("SUCCEEDED" if data["results"] else "EMPTY_RESULTS")
        except EvidenceError as exc:
            return finish(str(exc))

