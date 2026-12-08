from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.models.types import BlockerClassification


class Citation(BaseModel):
    evidence_id: int
    document_id: int
    filename: str
    source_type: str
    ordinal: int
    effective_date: date | None
    quotation: str
    source_field: str | None = None
    start: int | None = None


class Decision(BaseModel):
    observation_id: int
    extraction_attempt_id: int
    classification: BlockerClassification
    project_id: str | None = None
    milestone_id: str | None = None
    status: Literal["LINKED", "CREATED", "CONTEXT_ONLY", "ALREADY_RECONCILED", "NEEDS_REVIEW", "CONFLICT", "FAILED"]
    blocker_id: int | None = None
    issue: str | None = None
    method: str | None = None
    reason: str | None = None
    candidate_blocker_ids: list[int] = Field(default_factory=list)
    candidate_issues: list[str] = Field(default_factory=list)
    source: Citation
    supporting_sources: list[Citation] = Field(default_factory=list)
    supporting_observation_ids: list[int] = Field(default_factory=list)
    supporting_extraction_attempt_ids: list[int] = Field(default_factory=list)


class ReviewCandidate(BaseModel):
    extraction_attempt_id: int
    evidence_id: int
    reason: str
    candidate: dict | None = None


class ReconciliationReport(BaseModel):
    status: Literal["SUCCEEDED", "FAILED"]
    version: str
    dry_run: bool
    observations: int = 0
    blockers_created: int = 0
    blockers_reused: int = 0
    decisions_written: int = 0
    changed_links: int = 0
    opening_links: int = 0
    resolution_links: int = 0
    context_only: int = 0
    unresolved: int = 0
    conflicting_histories: int = 0
    unchanged: int = 0
    preserved_review_candidates: int = 0
    failed_extractions: int = 0
    elapsed_ms: float = 0
    reason: str | None = None
    decisions: list[Decision] = Field(default_factory=list)


class CanonicalHistory(BaseModel):
    blocker_id: int
    project_id: str
    milestone_id: str
    issue: str
    review_date: date
    observations: list[Decision]
    conflicting_observation_ids: list[int]
    later_observation_ids: list[int]
    undated_observation_ids: list[int]
    unresolved_observation_ids: list[int]
    pending_reconciliation_ids: list[int]

