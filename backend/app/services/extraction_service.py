"""Sequential local extraction with short, serialized SQLite claim and publish transactions."""
from collections import Counter
from datetime import timedelta
from time import monotonic

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.ai.blocker_extractor import MODEL, PROMPT_VERSION, SCHEMA_VERSION, Unit, extract, prompt_version, validate, structured_record, structured_candidate
from app.models.records import (BlockerEvent, EvidenceAssociation, ExtractionAttempt, Milestone,
                               Project, SourceDocument, SourceEvidence, SourceImport)
from app.models.types import utc_now
from app.repositories.evidence import SourceRepository
from app.repositories.monitoring import BlockerRepository
from app.repositories.register import MilestoneRepository
from app.repositories.reports import AuditRepository
from app.schemas.persistence import AuditEventCreate, BlockerEventCreate


def eligible():
    review_scan = select(SourceDocument.id).where(SourceDocument.id==SourceEvidence.document_id,
        SourceDocument.original_filename.like("S09%"), SourceEvidence.validation_status!="VERIFIED").correlate(SourceEvidence).exists()
    return select(SourceEvidence).where(~review_scan, select(SourceImport.id).where(
        SourceImport.document_id == SourceEvidence.document_id, SourceImport.status == "SUCCEEDED"
    ).exists())


def prepare(session, evidence_id, *, eligible_row=None, verified_links=None):
    row = eligible_row if eligible_row is not None else session.scalar(eligible().filter_by(id=evidence_id))
    if row is None:
        raise ValueError("Ineligible source")
    links = verified_links if verified_links is not None else [
        link for link in SourceRepository(session).associations(evidence_id) if link.status == "VERIFIED"]
    projects = {link.project_id for link in links}
    project = session.get(Project, projects.pop()) if len(projects) == 1 else None
    candidates = {}
    allocated = False
    for link in links:
        if project and link.milestone_id and link.project_id == project.id:
            milestone = session.get(Milestone, link.milestone_id)
            snapshot = MilestoneRepository(session).as_of(milestone.id, row.source_date) if row.source_date else None
            allocated = snapshot is not None and snapshot.approved_rupees is not None
            candidates[milestone.external_id] = (milestone.id, snapshot.original_description if snapshot else "")
    field = None
    content = row.page_text or ""
    if row.row_values is not None:
        # For renamed import headers, recover the exact field from the verified register description.
        descriptions = {description for _, description in candidates.values()}
        fields = [key for key, value in row.row_values.items() if value in descriptions]
        if "milestone" in fields:
            field = "milestone"
        elif len(fields) == 1:
            field = fields[0]
        content = row.row_values.get(field, "")
    return Unit(row.id, row.document_id, row.document.original_filename, row.ordinal, row.evidence_type.value,
                field, content, row.source_date, project.id if project else None, project.external_id if project else None,
                candidates, row.validation_status == "VERIFIED",
                title_only=allocated and field == "milestone_name" and len(candidates) == 1)


def extraction_model(version):
    return {"s01-fields-1": "s01-structured", "register-title-1": "register-fields",
            "field-confirmed-1": "confirmed-field-report"}.get(version, MODEL)


def latest(session, evidence_id, version=None):
    version = version or prompt_version(prepare(session, evidence_id))
    return session.scalar(select(ExtractionAttempt).filter_by(
        evidence_id=evidence_id, model=extraction_model(version), prompt_version=version, schema_version=SCHEMA_VERSION
    ).order_by(ExtractionAttempt.id.desc()).limit(1))


def audit(session, attempt, count):
    AuditRepository(session).record(AuditEventCreate(event_type="BLOCKER_EXTRACTION", entity_type="extraction_attempt",
        entity_identifier=str(attempt.id), outcome=attempt.state, details={"count": count}))


def store_event(session, unit, obs, span):
    fields = dict(project_id=unit.project_id, milestone_id=unit.candidates[obs.milestone][0],
                  source_evidence_id=unit.evidence_id, source_effective_date=unit.effective,
                  classification=obs.classification, supporting_excerpt=span, extraction_model=extraction_model(prompt_version(unit)))
    existing = session.scalar(select(BlockerEvent.id).filter_by(**fields).limit(1))
    if existing:
        return existing
    transition = obs.classification in {"OPEN", "RESOLVED"}
    role = {"OPEN": "BLOCKER_OPEN", "RESOLVED": "BLOCKER_RESOLUTION"}.get(obs.classification, "SUPPORTING_CONTEXT")
    return BlockerRepository(session).record_event(BlockerEventCreate(
        **fields, association_status="VERIFIED", validation_status="PENDING" if transition else "VERIFIED",
        evidence=[dict(evidence_id=unit.evidence_id, role=role, excerpt=span)]
    )).id


class ExtractionService:
    def __init__(self, engine, client, *, lease_seconds=300):
        self.engine = engine
        self.writer = engine.execution_options(sqlite_begin_immediate=True)
        self.client = client
        self.lease_seconds = lease_seconds

    def select_ids(self, ids=(), project=None, kind=None):
        query = eligible()
        if ids:
            query = query.where(SourceEvidence.id.in_(ids))
        if kind:
            query = query.where(SourceEvidence.evidence_type == kind)
        if project:
            query = query.where(SourceEvidence.id.in_(select(EvidenceAssociation.evidence_id).join(
                Project, Project.id == EvidenceAssociation.project_id
            ).where(EvidenceAssociation.status == "VERIFIED", Project.external_id == project)))
        with Session(self.engine) as session:
            return list(session.scalars(query.with_only_columns(SourceEvidence.id).order_by(SourceEvidence.id)))

    async def process(self, evidence_id, *, dry_run=False, retry_failed=False):
        info = dict(evidence_id=evidence_id, accepted=[], rejected=[], calls=0, retries=0)
        with Session(self.engine if dry_run else self.writer) as session, session.begin():
            unit = prepare(session, evidence_id)
            info.update(document_id=unit.document_id, filename=unit.filename, ordinal=unit.ordinal,
                        source_field=unit.field, effective_date=str(unit.effective) if unit.effective else None)
            version = prompt_version(unit)
            info["prompt_version"] = version
            prior = latest(session, evidence_id, version)
            if prior:
                expired = (prior.state == "PROCESSING" and
                           utc_now() - prior.started_at > timedelta(seconds=self.lease_seconds))
                if not expired and (prior.state not in {"FAILED", "NEEDS_REVIEW"} or not retry_failed):
                    return dict(info, state="ALREADY_PROCESSED" if prior.state in {
                        "EXTRACTED", "NO_RELEVANT_OBSERVATIONS"} else prior.state,
                                previous_attempt=prior.id, previous_state=prior.state,
                                error=prior.result.get("error"), skipped=True)
                if expired and not dry_run:
                    prior.state = "FAILED"
                    prior.result = {"error": "INTERRUPTED"}
                    audit(session, prior, 0)
            if not dry_run:
                claim = ExtractionAttempt(evidence_id=evidence_id, model=extraction_model(version), prompt_version=version,
                                          schema_version=SCHEMA_VERSION, state="PROCESSING")
                session.add(claim)
                session.flush()
                claim_id = claim.id

        accepted = []
        if not unit.verified or not unit.text.strip() or not unit.effective or not unit.candidates:
            info.update(state="NEEDS_REVIEW", error="INCOMPLETE_SOURCE_CONTEXT")
        else:
            record = structured_record(unit)
            observations = None
            if unit.title_only:
                # The V2 source field is a deliverable name. Blocker narratives come from inspections.
                observations = []
            elif record is not None:
                observations = [structured_candidate(unit, record)]
            else:
                result = await extract(self.client, unit)
                info.update(calls=result.attempt_count, retries=result.validation_retry_count,
                            prompt_tokens=result.prompt_eval_count, output_tokens=result.generated_token_count,
                            latency_ms=result.wall_time_ms)
                if result.value is None or result.status != "SUCCEEDED" or result.model_used != MODEL:
                    info.update(state="NEEDS_REVIEW" if result.error_code == "INPUT_CONTEXT_LIMIT" else "FAILED",
                                error=result.error_code or "UNEXPECTED_MODEL_RESULT")
                else:
                    observations = result.value.observations
            if observations is not None:
                seen = set()
                for obs in observations:
                    span, reason = validate(unit, obs)
                    if reason:
                        info["rejected"].append(dict(reason=reason, candidate=obs.model_dump(mode="json")))
                    elif (obs.classification, obs.milestone, span) not in seen:
                        seen.add((obs.classification, obs.milestone, span))
                        accepted.append((obs, span))
                info["state"] = ("NEEDS_REVIEW" if info["rejected"] else
                                 "EXTRACTED" if accepted else "NO_RELEVANT_OBSERVATIONS")
        info["accepted"] = [dict(classification=obs.classification.value, milestone=obs.milestone,
                                 start=unit.text.index(span), quote=span, revised_deadline=obs.revised_deadline)
                            for obs, span in accepted]
        for item in info["accepted"]:
            if item["revised_deadline"]:
                item["revised_deadline"] = item["revised_deadline"].isoformat()
        if dry_run:
            return info
        try:
            with Session(self.writer) as session, session.begin():
                claim = session.get(ExtractionAttempt, claim_id)
                if claim.state != "PROCESSING":
                    return dict(info, state="FAILED", error="CLAIM_EXPIRED", accepted=[])
                if prepare(session, evidence_id) != unit:
                    raise ValueError("SOURCE_CHANGED")
                for item, (obs, span) in zip(info["accepted"], accepted):
                    item["event_id"] = store_event(session, unit, obs, span)
                claim.state = info["state"]
                claim.result = info
                audit(session, claim, len(accepted))
        except (SQLAlchemyError, ValueError, RuntimeError):
            info.update(state="FAILED", error="PERSISTENCE_FAILED", accepted=[])
            with Session(self.writer) as session, session.begin():
                claim = session.get(ExtractionAttempt, claim_id)
                claim.state = "FAILED"
                claim.result = info
                audit(session, claim, 0)
        return info

    async def run(self, ids, **options):
        start = monotonic()
        results = []
        for evidence_id in ids:
            results.append(await self.process(evidence_id, **options))
        accepted = Counter(o["classification"] for r in results for o in r["accepted"])
        skipped = sum(bool(r.get("skipped")) for r in results)
        return dict(selected=len(ids), processed=len(ids)-skipped, skipped=skipped,
                    dispositions=dict(Counter(r["state"] for r in results)), accepted=dict(accepted),
                    rejected=sum(len(r["rejected"]) for r in results),
                    unresolved_associations=sum(o["reason"] == "MILESTONE_UNRESOLVED" for r in results for o in r["rejected"]),
                    model=MODEL, prompt_version=PROMPT_VERSION, schema_version=SCHEMA_VERSION,
                    calls=sum(r["calls"] for r in results), retries=sum(r["retries"] for r in results),
                    observed_prompt_tokens=sum(r.get("prompt_tokens") or 0 for r in results),
                    observed_output_tokens=sum(r.get("output_tokens") or 0 for r in results),
                    elapsed_seconds=round(monotonic()-start, 3), sources=results)

