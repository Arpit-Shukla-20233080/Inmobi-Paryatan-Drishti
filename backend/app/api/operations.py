"""Loopback officer API. Every resource lookup and mutation checks a persisted assignment."""

import asyncio
from contextlib import contextmanager
from hashlib import sha256

from fastapi import APIRouter
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import Reading
from app.models.operations import Case, CaseEvent, Delivery, DraftOwner
from app.models.records import EvidenceAssociation, ReportRevision, SourceEvidence
from app.repositories.reports import ReportRepository
from app.schemas.operations import (
    OfficerApproval,
    Confirm,
    Correction,
    Level,
    MetricIntent,
    MetricQuestion,
    NewDraft,
    Transition,
)
from app.schemas.persistence import ReportCreate
from app.schemas.reports import Approve, Configure, Scope
from app.services.case_policy import CasePolicy, LABEL, MESSAGES, current_events
from app.services.job_service import JobError
from app.services.officer_access import (
    assigned_to_case,
    assignments,
    authenticate,
    authorize_project,
    geography,
    owns_category,
    permits,
    territory,
)
from app.services.officer_audits import audit, requested_metric
from app.services.officer_intake import confirm, correct, owned, propose, view
from app.services.report_workflow import Reports


@contextmanager
def access(read, write=False, *, allow_contractor=False):
    if not read.settings.officer_mode:
        raise JobError("OFFICER_MODE_REQUIRED", 404)
    if read.window != read.settings.risk_window_days:
        raise JobError("CONFIGURED_POLICY_WINDOW_REQUIRED", 422)
    engine = read.app.engine.execution_options(sqlite_begin_immediate=True) if write else read.app.reader
    with Session(engine) as session, session.begin():
        actor = authenticate(session, read.request.headers.get("authorization"))
        if actor.role != "officer" and not (allow_contractor and actor.role == "contractor"):
            raise JobError("OFFICER_ROLE_REQUIRED", 403)
        yield session, actor


router = APIRouter(prefix="/officer", tags=["Officer operations"])


@router.get("/projects")
def projects(read: Reading):
    with access(read, allow_contractor=True) as (session, actor):
        grants = assignments(session, actor)
        return [dict(**geo, name=p.name) for p, geo in geography(session).values() if permits(grants, geo)]


@router.get("/audits/{level}/{key}")
def dated_audit(level: Level, key: str, read: Reading, detail: bool = False):
    with access(read) as (session, actor):
        return audit(session, actor, read, level, key, detail)


@router.post("/assistant")
async def assistant(body: MetricQuestion, read: Reading):
    metric, inference = body.metric, None
    if metric is None and body.question:
        with access(read) as (session, actor):
            territory(session, actor, body.level, body.key)
            key = (actor.id, body.language, sha256(body.question.encode()).digest())
        try:
            async with asyncio.timeout(read.settings.assistant_request_timeout_seconds):
                async with read.app.officer_intent_lock:
                    cache = read.app.officer_intents
                    if key in cache:
                        metric = cache[key]
                        inference = {"cache_hit": True, "attempt_count": 0}
                    else:
                        result = await read.app.ollama.generate_structured(
                            body.question,
                            MetricIntent,
                            max_output_tokens=64,
                            system="Select the requested metric key. Return null for an ambiguous or unsupported question. Never supply values.",
                        )
                        proposed = result.value.metric if result.value else None
                        metric = requested_metric(body.question) if proposed else None
                        inference = result.model_dump(exclude={"value"})
                        inference.update(
                            model_selected_metric=proposed,
                            validated_metric=metric,
                            intent_basis="model_and_terms"
                            if metric and metric == proposed
                            else "explicit_terms"
                            if metric
                            else "clarification_required",
                        )
                        if metric:
                            if len(cache) >= 128:
                                del cache[next(iter(cache))]
                            cache[key] = metric
        except TimeoutError:
            inference = {"error_code": "INTENT_TIMEOUT", "validated_metric": None}
    return await run_in_threadpool(metric_answer, body, read, metric, inference)


def metric_answer(body, read, metric, inference):
    with access(read) as (session, actor):
        facts = audit(session, actor, read, body.level, body.key, detail=True)
        if body.case_id is not None:
            if body.case_id not in facts["case_ids"]:
                raise JobError("CASE_OUTSIDE_AUDIT", 403)
            _, history = case_history(session, actor, body.case_id, read.day)
            facts["case_context"] = dict(
                current=event_view(history[-1], actor), history=[event_view(e, actor) for e in history]
            )
        metrics = facts["metrics"]
        value = metrics.get(metric, metrics["financial_totals"].get(metric))
        missing = metric is None or value is None
        labels = {"en": "Verified value", "hi": "सत्यापित मान", "awa": "जाँचा मान"}
        unknown = {"en": "Value unavailable", "hi": "मान उपलब्ध नहीं", "awa": "मान नाहीं मिला"}
        return dict(
            metric=metric,
            value=value,
            message=unknown[body.language] if missing else f"{labels[body.language]} · {metric} = {value}",
            facts=facts,
            inference=inference,
        )


@router.get("/evidence/{evidence_id}")
def evidence(evidence_id: int, read: Reading):
    with access(read) as (session, actor):
        ev = session.get(SourceEvidence, evidence_id)
        links = list(session.scalars(select(EvidenceAssociation).filter_by(evidence_id=evidence_id)))
        if (
            not any(link.status == "VERIFIED" for link in links)
            or not ev
            or not ev.source_date
            or ev.source_date > read.day
        ):
            raise JobError("EVIDENCE_NOT_FOUND", 404)
        for pid in {link.project_id for link in links}:
            authorize_project(session, actor, pid)
        return dict(
            evidence_id=ev.id,
            ordinal=ev.ordinal,
            filename=ev.document.original_filename,
            type=ev.evidence_type,
            date=ev.source_date,
            status=ev.validation_status,
            row=ev.row_values,
            text=ev.page_text,
        )


@router.post("/drafts", status_code=201)
def new_draft(body: NewDraft, read: Reading):
    with access(read, True, allow_contractor=True) as (session, actor):
        return propose(session, actor, body, read)


@router.get("/drafts/{key}")
def get_draft(key: str, read: Reading):
    with access(read, allow_contractor=True) as (session, actor):
        row = owned(session, actor, key)
        result = view(session, row)
        if row.case_id:
            event = current_events(session, [row.project_id], read.day).get(row.case_id)
            if event:
                result["status"] = {
                    "state": event.state,
                    "effective": event.effective,
                    "message": MESSAGES[result["language"]][LABEL[event.state]],
                }
        return result


@router.post("/drafts/{key}/correct")
def edit(key: str, body: Correction, read: Reading):
    with access(read, True, allow_contractor=True) as (session, actor):
        return correct(session, owned(session, actor, key), body)


@router.post("/drafts/{key}/confirm")
def file(key: str, body: Confirm, read: Reading):
    with access(read, True, allow_contractor=True) as (session, actor):
        return confirm(session, actor, owned(session, actor, key), body.revision, read)


def event_view(event, actor):
    return dict(
        event_id=event.id,
        case_id=event.case_id,
        kind=event.kind,
        state=event.state,
        recipient=event.recipient,
        effective=event.effective,
        recorded=event.recorded,
        actor=event.actor,
        facts=event.facts,
        message=MESSAGES[actor.language][LABEL[event.state]],
    )


def case_history(session, actor, case_id, day):
    case = session.get(Case, case_id)
    if not case:
        raise JobError("CASE_NOT_FOUND", 404)
    authorize_project(session, actor, case.project_id)
    events = list(
        session.scalars(
            select(CaseEvent)
            .filter_by(case_id=case_id)
            .where(CaseEvent.effective <= day)
            .order_by(CaseEvent.effective, CaseEvent.id)
        )
    )
    if not events:
        raise JobError("CASE_NOT_FOUND", 404)
    return case, events


@router.get("/inbox")
def inbox(read: Reading):
    with access(read) as (session, actor):
        grants = assignments(session, actor)
        by_id = {a.id: a for a in grants}
        places = {pk: geo for pk, (_, geo) in geography(session).items() if permits(grants, geo)}
        pending = {
            cid: e
            for cid, e in current_events(session, list(places), read.day).items()
            if e.recipient == actor.id and e.state != "RESOLVED"
        }
        return [
            event_view(pending[case.id], actor)
            for case in session.scalars(select(Case).where(Case.id.in_(list(pending))).order_by(Case.id))
            if (grant := by_id.get(pending[case.id].facts["routing"]["assignment_id"]))
            and owns_category(grant, case, places[case.project_id])
        ]


@router.get("/cases/{case_id}")
def history(case_id: int, read: Reading):
    with access(read) as (session, actor):
        case, events = case_history(session, actor, case_id, read.day)
        result = dict(
            condition=case.condition, category=case.category, history=[event_view(e, actor) for e in events]
        )
        if case.condition.startswith("draft/"):
            owner = session.get(DraftOwner, case.condition.split("/", 1)[1])
            # The report was provisional on this timeline. Later edits are available only to its author.
            result["original_report"] = view(session, owner)["original"]
            result["source_status"] = "UNCONFIRMED_AT_REPORT"
        return result


@router.post("/cases/{case_id}/action")
def action(case_id: int, body: Transition, read: Reading):
    with access(read, True) as (session, actor):
        case, events = case_history(session, actor, case_id, read.day)
        prior = events[-1]
        latest = session.scalar(
            select(CaseEvent.id)
            .filter_by(case_id=case_id)
            .order_by(CaseEvent.effective.desc(), CaseEvent.id.desc())
            .limit(1)
        )
        if not assigned_to_case(session, actor, case, prior):
            raise JobError("ASSIGNED_RECIPIENT_REQUIRED", 403)
        if latest != body.expected_event or prior.id != latest or prior.state == "RESOLVED":
            raise JobError("CASE_STATE_CONFLICT", 409)
        state = "RESOLVED" if body.action == "resolve" else "ACKNOWLEDGED"
        return event_view(
            CasePolicy(session, read.settings).record(
                case,
                read.day,
                actor.id,
                "OFFICER_ACTION",
                state,
                {**prior.facts, "note": body.note},
                actor.id,
            ),
            actor,
        )


@router.post("/cases/{case_id}/brief")
def brief(case_id: int, read: Reading):
    with access(read, True) as (session, actor):
        case, events = case_history(session, actor, case_id, read.day)
        project = authorize_project(session, actor, case.project_id)
        reports = Reports(read.app, read.request.state.request_id)
        config = Configure(scope=Scope(kind="PROJECT", project_ids=[project.external_id]), priority_limit=1)
        prior = events[-1]
        comment = (
            f"Case {case.id}, event {prior.id}, {prior.state}, recipient {prior.recipient or 'vacant'}."
        )
        snapshot, projects, alerts = reports.create_snapshot(
            session, config, read.day, read.window, commentary=comment
        )
        report = ReportRepository(session).create(ReportCreate(review_date=read.day))
        revision = reports.write_draft(session, report, snapshot, projects, alerts)
        CasePolicy(session, read.settings).record(
            case,
            read.day,
            actor.id,
            "BRIEF_CREATED",
            prior.state,
            {**prior.facts, "revision_id": revision.revision_id, "reviewed_event": prior.id},
            prior.recipient,
            notify=False,
        )
        return revision


def scoped_revision(session, actor, rid):
    row = session.get(ReportRevision, rid)
    if not row or not row.project_links:
        raise JobError("REPORT_NOT_FOUND", 404)
    for link in row.project_links:
        authorize_project(session, actor, link.project_id)
    return row


@router.post("/briefs/{rid}/approve")
def approve(rid: int, body: OfficerApproval, read: Reading):
    with access(read, True) as (session, actor):
        reports = Reports(read.app, read.request.state.request_id)
        row = scoped_revision(session, actor, rid)
        return reports._approve(
            session, row.report_id, row.id, Approve(**body.model_dump(), approver_label=actor.id)
        )


@router.post("/briefs/{rid}/export")
def export(rid: int, read: Reading):
    with access(read, True) as (session, actor):
        reports = Reports(read.app, read.request.state.request_id)
        row = scoped_revision(session, actor, rid)
        reports.export_in_session(session, row)
        return Response(
            reports.artifact_bytes(row), media_type="application/pdf", headers={"Cache-Control": "no-store"}
        )


@router.get("/delivery")
def delivery(read: Reading):
    with access(read) as (session, actor):
        rows = session.scalars(
            select(Delivery).filter_by(officer_id=actor.id).order_by(Delivery.id.desc()).limit(100)
        )
        return dict(
            enabled=read.settings.telegram_delivery_enabled,
            enrolled=bool(actor.telegram_chat),
            bot_configured=bool(read.settings.telegram_bot_token),
            recent=[dict(id=r.id, status=r.status, attempts=r.attempts) for r in rows],
        )
