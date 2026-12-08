"""Load dated extraction coverage and the Phase 09 published decisions in one database snapshot."""
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import or_, select

from app.ai.blocker_extractor import prompt_version
from app.models.records import EvidenceAssociation, SourceEvidence, SourceImport
from app.repositories.evidence import HistoricalConflict, scoped_evidence
from app.schemas.risk_contracts import CoverageIssue, SourceRef
from app.services.blocker_reconciliation import scoped_plan, latest_decisions, decision_matches
from app.services.evidence_linking import applicable
from app.services.extraction_service import eligible, latest, prepare
from app.services.risk_engine import blocker_state


def citation(session, evidence_id, project_id, milestone_id, day, role, *, quote="", field=None, start=None, import_id=None):
    row = scoped_evidence(session, evidence_id, project_id, milestone_id, as_of=day)
    values = row.row_values or {}
    if quote:
        text = values.get(field) if field else row.page_text
        if text is None or start is None or start < 0 or text[start:start+len(quote)] != quote:
            raise ValueError("CITATION_MISMATCH")
    imports = select(SourceImport).filter_by(document_id=row.document_id, status="SUCCEEDED")
    if import_id is not None:
        imports = imports.filter_by(id=import_id)
    source_import = session.scalar(imports.order_by(SourceImport.version).limit(1))
    if source_import is None:
        raise ValueError("UNIMPORTED_SOURCE")
    return SourceRef(evidence_id=row.id, document_id=row.document_id, filename=row.document.original_filename,
        source_type=row.evidence_type, ordinal=row.ordinal, effective_date=row.source_date,
        source_field=field, start=start, quotation=quote, import_version=source_import.version, fields=values, role=role)


@dataclass
class Inputs:
    issues: dict = field(default_factory=lambda: defaultdict(list))
    states: dict = field(default_factory=lambda: defaultdict(list))
    revisions: dict = field(default_factory=lambda: defaultdict(list))
    versions: dict = field(default_factory=lambda: defaultdict(set))
    reconciliation_ids: dict = field(default_factory=lambda: defaultdict(set))


def load_inputs(session, milestones, day):
    data = Inputs()
    targets = {m.id: m for m in milestones}
    external = {m.external_id: m.id for m in milestones}
    sources, scope = [], {}
    attempts = {}
    if not targets:
        return data
    associated = select(EvidenceAssociation.id).where(EvidenceAssociation.evidence_id==SourceEvidence.id,
                                                       EvidenceAssociation.status=="VERIFIED")
    scoped = associated.where(EvidenceAssociation.project_id.in_({m.project_id for m in milestones}))
    candidates = eligible().where(or_(SourceEvidence.source_date.is_(None),SourceEvidence.source_date<=day),
                                  or_(scoped.exists(), ~associated.exists()))
    rows = list(session.scalars(candidates.order_by(SourceEvidence.id)))
    grouped_links = defaultdict(list)
    for link in session.scalars(select(EvidenceAssociation).where(EvidenceAssociation.status=="VERIFIED",
            EvidenceAssociation.evidence_id.in_(candidates.with_only_columns(SourceEvidence.id))).order_by(EvidenceAssociation.id)):
        grouped_links[link.evidence_id].append(link)
    for row in rows:
        links = grouped_links[row.id]
        projects = {link.project_id for link in links}
        linked = {link.milestone_id for link in links if link.milestone_id}
        mids = [mid for mid, m in targets.items() if (not projects or m.project_id in projects)
                and (not linked or mid in linked)]
        if not mids:
            continue
        scope[row.id] = mids
        try:
            unit = prepare(session, row.id, eligible_row=row, verified_links=links)
            attempt = latest(session, row.id, prompt_version(unit))
        except HistoricalConflict:
            for mid in mids:
                data.issues[mid].append(CoverageIssue(reason="CONFLICTING_REGISTER", evidence_id=row.id, pending=True))
            continue
        if not row.source_date or not linked or not unit.verified or attempt is None or attempt.state not in {
                "EXTRACTED", "NEEDS_REVIEW", "NO_RELEVANT_OBSERVATIONS"}:
            reason = ("UNDATED_SOURCE" if not row.source_date else "UNVERIFIED_SCOPE" if not linked or not unit.verified
                      else "EXTRACTION_" + (attempt.state if attempt else "NOT_PROCESSED"))
            for mid in mids:
                data.issues[mid].append(CoverageIssue(reason=reason, evidence_id=row.id,
                                                      attempt_id=attempt.id if attempt else None, pending=True))
            continue
        sources.append((row, unit))
        attempts[attempt.id] = attempt
        for mid in mids:
            data.versions[mid].add(attempt.id)
    observations, reviews, _ = applicable(session, prepared_sources=sources)
    for review in reviews:
        candidate = review.candidate or {}
        ref = external.get(candidate.get("milestone"))
        mids = scope[review.evidence_id]
        for mid in ([ref] if ref in mids else mids):
            data.issues[mid].append(CoverageIssue(reason=review.reason, evidence_id=review.evidence_id,
                attempt_id=review.extraction_attempt_id, review_candidate=bool(review.candidate),
                candidate=review.candidate, pending=review.candidate is None))
    prior = latest_decisions(session)
    decisions = [p.materialize() for p in scoped_plan(session, observations)]
    published = {(d.extraction_attempt_id, d.observation_id) for d in decisions
                 if decision_matches(prior.get((d.extraction_attempt_id, d.observation_id)), d)}
    grouped = defaultdict(list)
    for d in decisions:
        mid = external.get(d.milestone_id)
        if mid is None:
            continue
        key = (d.extraction_attempt_id, d.observation_id)
        if key not in published or any(pair not in published for pair in zip(
                d.supporting_extraction_attempt_ids, d.supporting_observation_ids, strict=True)):
            data.issues[mid].append(CoverageIssue(reason="RECONCILIATION_PENDING", evidence_id=d.source.evidence_id,
                                                  attempt_id=d.extraction_attempt_id, pending=True))
            continue
        data.reconciliation_ids[mid].add(prior[key].id)
        if d.status == "NEEDS_REVIEW":
            data.issues[mid].append(CoverageIssue(reason=d.reason or "UNRESOLVED_IDENTITY",
                                                  evidence_id=d.source.evidence_id, pending=True))
        elif d.blocker_id is not None:
            grouped[mid, d.blocker_id].append(d)
        if d.status in {"LINKED", "CONTEXT_ONLY"}:
            record = next(a for a in attempts[d.extraction_attempt_id].result["accepted"]
                          if a["event_id"] == d.observation_id)
            if record.get("revised_deadline"):
                data.revisions[mid].append((record["revised_deadline"], d.source))
    for (mid, bid), events in grouped.items():
        state = blocker_state(bid, events[0].issue, events, day)
        data.states[mid].append(state)
        if state.state in {"CONFLICT", "UNKNOWN"}:
            data.issues[mid].append(CoverageIssue(reason="BLOCKER_" + state.state,
                                                  evidence_id=events[-1].source.evidence_id))
    return data

