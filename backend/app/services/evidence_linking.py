"""Select applicable extraction observations and recheck their source provenance."""
from dataclasses import dataclass
from hashlib import sha256
import json
import re
import unicodedata

from sqlalchemy import select

from app.ai.blocker_extractor import Observation, prompt_version, validate
from app.models.records import BlockerEvent, EvidenceAssociation, Milestone, Project, SourceEvidence
from app.repositories.register import MilestoneRepository, ProjectRepository
from app.schemas.linking_contracts import Citation, ReviewCandidate
from app.services.extraction_service import eligible, latest, prepare


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.findall(r"\w+", text))


def resolve_project(session, reference, *, aliases=None):
    """Resolve a user or approved mapping reference. Source authority is checked independently."""
    project = ProjectRepository(session).by_external_id(reference)
    if project is None and aliases and reference in aliases:
        project = ProjectRepository(session).by_external_id(aliases[reference])
    if project is not None:
        return project
    matches = [row for row in session.scalars(select(Project)) if normalize(row.name) == normalize(reference)]
    if len(matches) != 1:
        raise ValueError("AMBIGUOUS_PROJECT" if matches else "UNKNOWN_PROJECT")
    return matches[0]


def resolve_milestone(session, project, reference, *, candidates=None, aliases=None):
    """Resolve an exact ID or a source-supported reference within a project's known scope."""
    repo = MilestoneRepository(session)
    if reference:
        match = repo.by_external_id(reference)
        if match is not None:
            if match.project_id != project.id or (candidates is not None and reference not in candidates):
                raise ValueError("MILESTONE_SCOPE_MISMATCH")
            return match
    if candidates is not None:
        if reference is None and len(candidates) == 1:
            return repo.by_external_id(next(iter(candidates)))
        matches = [key for key, (_, description) in candidates.items()
                   if reference and description and normalize(reference) == normalize(description)]
        if len(matches) > 1:
            raise ValueError("AMBIGUOUS_MILESTONE")
        if matches:
            return resolve_milestone(session, project, matches[0], candidates=candidates)
    if aliases and reference in aliases:
        return resolve_milestone(session, project, aliases[reference], candidates=candidates)
    raise ValueError("UNKNOWN_MILESTONE" if reference else "MILESTONE_UNRESOLVED")


@dataclass(frozen=True)
class ApplicableObservation:
    event: BlockerEvent
    citation: Citation
    attempt_id: int
    project: str | None
    milestone: str | None
    source_text: str
    reason: str | None


def check_observation(session, row, unit, attempt, accepted, event):
    expected_location = (row.id, row.document_id, row.document.original_filename, row.ordinal,
                         str(row.source_date) if row.source_date else None, unit.field)
    details = attempt.result
    declared_location = tuple(details.get(key) for key in
                              ("evidence_id", "document_id", "filename", "ordinal", "effective_date", "source_field"))
    payload = (row.page_text if row.row_values is None else
               json.dumps(row.row_values, ensure_ascii=False, sort_keys=True))
    if (declared_location != expected_location or event.source_evidence_id != row.id
            or row.document.processing_status != "SUCCEEDED" or not payload
            or sha256(payload.encode()).hexdigest() != row.content_sha256):
        return "SOURCE_REFERENCE_MISMATCH"
    if row.source_date is None or event.source_effective_date is None:
        return "MISSING_SOURCE_DATE"
    if (not unit.verified or event.source_effective_date != row.source_date
            or event.extraction_model != attempt.model or accepted.get("classification") != event.classification
            or event.validation_status == "REJECTED" or event.association_status != "VERIFIED"):
        return "UNVERIFIED_OBSERVATION"
    project = session.get(Project, unit.project_id) if unit.project_id else None
    if not project or event.project_id != project.id:
        return "PROJECT_SCOPE_MISMATCH"
    try:
        milestone = resolve_milestone(session, project, accepted.get("milestone"), candidates=unit.candidates)
    except ValueError as exc:
        return str(exc)
    if event.milestone_id != milestone.id:
        return "MILESTONE_SCOPE_MISMATCH"
    quote = event.supporting_excerpt
    start = accepted.get("start")
    if (type(start) is not int or start < 0 or accepted.get("quote") != quote
            or unit.text[start:start+len(quote)] != quote):
        return "QUOTE_MISMATCH"
    role = {"OPEN": "BLOCKER_OPEN", "RESOLVED": "BLOCKER_RESOLUTION"}.get(event.classification, "SUPPORTING_CONTEXT")
    if not any(link.evidence_id == row.id and link.role == role and link.excerpt == quote
               for link in event.evidence_links):
        return "CITATION_MISMATCH"
    if event.classification != "UNKNOWN":
        candidate = Observation(classification=event.classification, milestone=milestone.external_id, quote=quote)
        span, reason = validate(unit, candidate)
        if reason or span != quote:
            return reason or "QUOTE_MISMATCH"
    return None


def applicable(session, *, project_id=None, milestone_id=None, prepared_sources=None):
    observations, reviews, failures = [], [], []
    sources = prepared_sources
    if sources is None:
        query = eligible()
        if project_id is not None or milestone_id is not None:
            links = select(EvidenceAssociation.id).where(EvidenceAssociation.evidence_id==SourceEvidence.id,
                                                         EvidenceAssociation.status=="VERIFIED")
            if project_id is not None:
                links = links.where(EvidenceAssociation.project_id==project_id)
            if milestone_id is not None:
                links = links.where(EvidenceAssociation.milestone_id==milestone_id)
            query = query.where(links.exists())
        sources = ((row, prepare(session, row.id, eligible_row=row))
                   for row in session.scalars(query.order_by(SourceEvidence.id)))
    for row, unit in sources:
        if project_id is not None and unit.project_id != project_id:
            continue
        if milestone_id is not None and milestone_id not in {mid for mid, _ in unit.candidates.values()}:
            continue
        attempt = latest(session, row.id, prompt_version(unit))
        if attempt is None:
            continue
        if attempt.state == "FAILED":
            failures.append(ReviewCandidate(extraction_attempt_id=attempt.id, evidence_id=row.id,
                                            reason=attempt.result.get("error", "EXTRACTION_FAILED")))
        if attempt.state not in {"EXTRACTED", "NEEDS_REVIEW"}:
            continue
        external_milestone = next((ref for ref, (mid, _) in unit.candidates.items() if mid == milestone_id), None)
        for item in attempt.result.get("rejected", []):
            if external_milestone is None or item["candidate"].get("milestone") in {external_milestone, None}:
                reviews.append(ReviewCandidate(extraction_attempt_id=attempt.id, evidence_id=row.id,
                                               reason=item["reason"], candidate=item["candidate"]))
        if attempt.state == "NEEDS_REVIEW" and attempt.result.get("error"):
            reviews.append(ReviewCandidate(extraction_attempt_id=attempt.id, evidence_id=row.id,
                                           reason=attempt.result["error"]))
        seen = set()
        for item in attempt.result.get("accepted", []):
            event = session.get(BlockerEvent, item.get("event_id")) if item.get("event_id") else None
            if event is None:
                reviews.append(ReviewCandidate(extraction_attempt_id=attempt.id, evidence_id=row.id,
                                               reason="MISSING_OBSERVATION", candidate=item))
                continue
            if event.source_evidence_id != row.id:
                reviews.append(ReviewCandidate(extraction_attempt_id=attempt.id, evidence_id=row.id,
                                               reason="SOURCE_REFERENCE_MISMATCH", candidate=item))
                continue
            if event.id in seen or (milestone_id is not None and event.milestone_id != milestone_id):
                continue
            seen.add(event.id)
            reason = check_observation(session, row, unit, attempt, item, event)
            milestone = session.get(Milestone, event.milestone_id) if event.milestone_id else None
            source = Citation(evidence_id=row.id, document_id=row.document_id, filename=row.document.original_filename,
                              source_type=row.evidence_type, ordinal=row.ordinal, effective_date=row.source_date,
                              quotation=event.supporting_excerpt, source_field=unit.field, start=item.get("start"))
            observations.append(ApplicableObservation(event, source, attempt.id, unit.project,
                                                      milestone.external_id if milestone else None, unit.text, reason))
    return observations, reviews, failures

