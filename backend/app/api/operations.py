"""Loopback officer API. Every resource lookup and mutation checks a persisted assignment."""

import asyncio
from contextlib import contextmanager
from hashlib import sha256
from datetime import timedelta

from fastapi import APIRouter
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import Reading
from app.api.business import allowed_document, stored_document_response
from app.models.operations import Case, CaseEvent, Delivery, DraftOwner
from app.models.records import EvidenceAssociation, ExtractionAttempt, Milestone, Project, Report, ReportRevision, SourceEvidence
from app.repositories.reports import ReportRepository
from app.schemas.operations import (
    InvestigationIntent,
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
from app.schemas.reports import Approve, Configure, Scope, OfficerBriefContext
from app.services.case_policy import CasePolicy, LABEL, MESSAGES, current_events
from app.services.job_service import JobError
from app.services.officer_access import (
    LEVELS,
    check_references,
    referenced_ids,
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
from app.services import officer_investigation as investigation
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


@router.get("/session")
def identity(read: Reading):
    with access(read, allow_contractor=True) as (session, actor):
        return dict(principal=actor.id, role=actor.role, language=actor.language,
                    assignments=[dict(level=a.level, key=a.jurisdiction, category=a.category)
                                 for a in assignments(session, actor)])


@router.get("/drafts")
def my_drafts(read: Reading):
    with access(read, allow_contractor=True) as (session, actor):
        grants = assignments(session, actor)
        places = geography(session)
        return [dict(draft_id=row.draft_id, project=places[row.project_id][0].external_id,
                     revision=row.revision, case_id=row.case_id)
                for row in session.scalars(select(DraftOwner).filter_by(officer_id=actor.id))
                if permits(grants, places[row.project_id][1])]


@router.get("/projects")
def projects(read: Reading):
    with access(read, allow_contractor=True) as (session, actor):
        grants = assignments(session, actor)
        return [dict(**geo, name=p.name) for p, geo in geography(session).values() if permits(grants, geo)]


@router.get("/audits/{level}/{key}")
def dated_audit(level: Level, key: str, read: Reading, detail: bool = False):
    with access(read) as (session, actor):
        result = audit(session, actor, read, level, key, detail)
        if detail:
            check_references(session, actor, referenced_ids(result), read.day)
        return result


@router.post("/assistant")
async def assistant(body: MetricQuestion, read: Reading):
    if body.conversation:
        return await conversation(body, read)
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
                            system=("Classify the question using exactly one metric key. Money spent or expenditure "
                                    "maps to spent_rupees. Sanctioned budget maps to approved_rupees. Unresolved "
                                    "cases map to open_cases. Upcoming handovers map to upcoming_milestones. "
                                    "Hidden green contradictions map to hidden_green_milestones. Return the key in "
                                    "the metric field, or null for an ambiguous or unsupported question. Do not calculate a value."),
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


def investigation_scope(session, actor, read, body):
    places = territory(session, actor, body.level, body.key)
    case, events = case_history(session, actor, body.case_id, read.day) if body.case_id else (None, [])
    if case and (case.project_id not in places or case.condition.startswith("draft/")):
        raise JobError("CASE_OUTSIDE_AUDIT", 403)
    return places, case, events


async def conversation(body, read):
    question = (body.question or "").strip()
    if not question or len(question) > 900:
        raise JobError("QUESTION_REQUIRED", 422)
    with access(read) as (session, actor):
        places, case, events = investigation_scope(session, actor, read, body)
        event, inputs, _, _, milestone, observations, _ = investigation.evidence_context(
            session, read, body, places, case, events)
        packet = {"scope": [body.level, body.key], "date": str(read.day),
                  "milestone": milestone.external_id if milestone else None,
                  "case": case.category if case else None, "state": event.state if event else None,
                  "deadline": inputs.get("deadline"),
                  "observations": [{"id": r["evidence_id"], "quote": investigation.observation(r)[:160]}
                                   for r in observations[-2:]]}
        event_id = event.id if event else None
    topic = investigation.explicit_topic(question)
    inference = {"method": "dated_lookup"}
    try:
        async with asyncio.timeout(min(60, read.settings.assistant_request_timeout_seconds)):
            result = await read.app.ollama.generate_structured(
                f"Investigation records: {packet}. Previous topic: {body.previous_topic or 'none'}. Question: {question}",
                InvestigationIntent, max_output_tokens=40,
                system=("Choose the requested investigation topic. Use the previous topic only for a "
                        "referential follow-up. Authority includes routing and permissions. "
                        "Use unknown for unrelated questions. Return only the topic field."))
        if result.value:
            topic = topic if topic != "unknown" else result.value.topic
            inference = {"method": "local_intent", "model": result.model_used, "load_ms": result.load_duration_ms,
                         "elapsed_ms": result.wall_time_ms, "prompt_tokens": result.prompt_eval_count,
                         "generated_tokens": result.generated_token_count}
        else:
            inference["error_code"] = result.error_code or "INTENT_UNAVAILABLE"
    except TimeoutError:
        inference["error_code"] = "INTENT_TIMEOUT"

    def retrieve():
        with access(read) as (session, actor):
            places, case, events = investigation_scope(session, actor, read, body)
            if (events[-1].id if events else None) != event_id:
                raise JobError("CASE_STATE_CONFLICT", 409, retryable=True)
            return investigation.answer(session, actor, read, body, places, case, events, topic, inference)
    return await run_in_threadpool(retrieve)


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
        check_references(session, actor, referenced_ids(facts), read.day)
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
        investigation.verified_source(session, ev)
        attempt = session.scalar(select(ExtractionAttempt).filter_by(evidence_id=ev.id)
                                 .order_by(ExtractionAttempt.id.desc()).limit(1))
        review = [dict(reason=item["reason"], proposed=item.get("candidate", {}).get("classification"))
                  for item in (attempt.result.get("rejected", []) if attempt else [])]
        return dict(
            review_candidates=review,
            evidence_id=ev.id,
            ordinal=ev.ordinal,
            filename=ev.document.original_filename,
            type=ev.evidence_type,
            date=ev.source_date,
            status=ev.validation_status,
            row=ev.row_values,
            text=ev.page_text,
        )


@router.get("/evidence/{evidence_id}/pdf")
def inspection_pdf(evidence_id: int, read: Reading):
    with access(read) as (session, actor):
        ev = session.get(SourceEvidence, evidence_id)
        if not ev or ev.evidence_type != "PDF_PAGE":
            raise JobError("EVIDENCE_NOT_FOUND", 404)
        doc, _ = allowed_document(session, ev.document_id, read.app)
        pages = list(session.scalars(select(SourceEvidence).filter_by(document_id=doc.id)))
        if not doc.page_count or {p.ordinal for p in pages} != set(range(1, doc.page_count + 1)):
            raise JobError("FULL_DOCUMENT_UNVERIFIED", 403)
        check_references(session, actor, {p.id for p in pages}, read.day)
        for page in pages:
            investigation.verified_source(session, page)
        return stored_document_response(doc, read)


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
    check_references(session, actor, referenced_ids([e.facts for e in events]), day)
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
            dict(**event_view(pending[case.id], actor), project=places[case.project_id]["project"],
                 district=places[case.project_id]["district"], category=case.category)
            for case in session.scalars(select(Case).where(Case.id.in_(list(pending))).order_by(Case.id))
            if (grant := by_id.get(pending[case.id].facts["routing"]["assignment_id"]))
            and owns_category(grant, case, places[case.project_id])
        ]


@router.get("/cases/{case_id}")
def history(case_id: int, read: Reading):
    with access(read) as (session, actor):
        case, events = case_history(session, actor, case_id, read.day)
        result = dict(
            condition=case.condition, category=case.category, project=session.get(Project, case.project_id).external_id,
            actionable=(events[-1].state != "RESOLVED" and assigned_to_case(session, actor, case, events[-1])
                        and events[-1].id == session.scalar(select(CaseEvent.id).filter_by(case_id=case.id)
                            .order_by(CaseEvent.effective.desc(), CaseEvent.id.desc()).limit(1))),
            milestone=session.get(Milestone, case.milestone_id).external_id if case.milestone_id else None,
            routing=investigation.routing(session, read.settings, case, events[-1], events),
            history=[event_view(e, actor) for e in events]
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
        if body.action == "refer":
            handoff = investigation.routing(session, read.settings, case, prior, events)
            if not body.confirmed or not handoff["can_refer"]:
                raise JobError("VERIFICATION_REFERRAL_UNAVAILABLE", 409)
            policy = CasePolicy(session, read.settings)
            owner, route = policy.route(case, LEVELS.index(handoff["level"]) + 1)
            facts = {**prior.facts, "routing": route, "note": body.note, "next_action": "verify_utility_report",
                     "referral_policy": handoff["referral_policy"],
                     "ack_due": str(read.day + timedelta(days=read.settings.officer_ack_days))}
            return event_view(policy.record(case, read.day, actor.id, "VERIFICATION_HANDOFF", "REVIEW",
                                            facts, owner), actor)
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
        prior = events[-1]
        if case.condition.startswith("draft/"):
            raise JobError("CONFIRMED_CASE_REQUIRED", 409)
        revision = create_officer_brief(session, actor, read, "project", project.external_id, case, prior)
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


@router.post("/audits/{level}/{key}/brief")
def audit_brief(level: Level, key: str, read: Reading):
    with access(read, True) as (session, actor):
        return create_officer_brief(session, actor, read, level, key)


def create_officer_brief(session, actor, read, level, key, case=None, event=None):
    places = territory(session, actor, level, key)
    if level == "state":
        scope = Scope(kind="PORTFOLIO")
    elif level == "district":
        scope = Scope(kind="DISTRICT", district=key)
    elif level == "city":
        project_keys = [project.external_id for project, _ in places.values()]
        if len(project_keys) > 20:
            raise JobError("REPORT_SCOPE_TOO_LARGE", 422)
        scope = Scope(kind="PRIORITIES", project_ids=project_keys)
    else:
        scope = Scope(kind="PROJECT", project_ids=[key])
    if case and case.milestone_id:
        scope = Scope(kind="PRIORITIES", milestone_ids=[session.get(Milestone, case.milestone_id).external_id])
    grants = [a for a in assignments(session, actor) if LEVELS.index(a.level) >= LEVELS.index(level)
              and any(place[a.level] == a.jurisdiction for _, place in places.values())]
    covering = next((a for a in grants if all(place[a.level] == a.jurisdiction
                                              for _, place in places.values())), None)
    persona = covering.level if covering else "assigned"
    jurisdiction = covering.jurisdiction if covering else ", ".join(sorted({a.jurisdiction for a in grants}))
    reports = Reports(read.app, read.request.state.request_id)
    snapshot, projects, alerts = reports.create_snapshot(session, Configure(scope=scope, priority_limit=1),
                                                         read.day, read.window)
    if set(projects) != set(places):
        raise JobError("REPORT_OUTSIDE_ASSIGNMENT", 403)
    ids = investigation.case_source_ids(event) if event else set()
    refs = investigation.source_rows(session, ids | {s.evidence_id for s in snapshot.facts.sources}, places, read.day)
    if {r["evidence_id"] for r in refs} != ids | {s.evidence_id for s in snapshot.facts.sources}:
        raise JobError("REPORT_SOURCE_OUTSIDE_ASSIGNMENT", 403)
    snapshot.officer = OfficerBriefContext(principal=actor.id, persona=persona, jurisdiction=jurisdiction,
        level=level, key=key, case_id=case.id if case else None, event_id=event.id if event else None,
        finding=case.category if case else None, owner=event.recipient if event else None,
        next_action=event.facts.get("next_action") if event else None,
        ack_due=event.facts.get("ack_due") if event else None, evidence_ids=sorted(ids))
    report = ReportRepository(session).create(ReportCreate(review_date=read.day))
    revision = reports.write_draft(session, report, snapshot, projects, alerts)
    return revision


@router.get("/briefs/{rid}/preview")
def preview_brief(rid: int, read: Reading):
    with access(read) as (session, actor):
        row = scoped_revision(session, actor, rid)
        return Response(Reports(read.app, read.request.state.request_id).preview(session, row),
                        media_type="application/pdf", headers={"Cache-Control": "no-store"})


def scoped_revision(session, actor, rid):
    row = session.get(ReportRevision, rid)
    if not row or not row.project_links:
        raise JobError("REPORT_NOT_FOUND", 404)
    for link in row.project_links:
        authorize_project(session, actor, link.project_id)
    check_references(session, actor, {link.evidence_id for link in row.evidence_links}, session.get(Report, row.report_id).review_date)
    return row


@router.get("/briefs")
def case_briefs(read: Reading):
    with access(read) as (session, actor):
        grants = assignments(session, actor)
        ids = [pk for pk, (_, geo) in geography(session).items() if permits(grants, geo)]
        rows = session.execute(select(CaseEvent, Case.project_id).join(Case, Case.id == CaseEvent.case_id)
                               .where(Case.project_id.in_(ids), CaseEvent.kind == "BRIEF_CREATED",
                                      CaseEvent.effective == read.day).order_by(CaseEvent.id.desc()))
        items = {e.facts["revision_id"]: dict(case_id=e.case_id, revision_id=e.facts["revision_id"],
                                              date=e.effective) for e, _ in rows}
        officer = func.json_extract(ReportRevision.draft_content, "$.officer")
        revisions = session.scalars(select(ReportRevision).join(Report).where(
            Report.review_date == read.day, func.json_valid(ReportRevision.draft_content), officer.is_not(None)))
        for row in revisions:
            if row.project_links and all(link.project_id in ids for link in row.project_links):
                context = Reports(read.app, read.request.state.request_id).snapshot(row).officer
                items[row.id] = dict(revision_id=row.id, date=read.day, level=context.level,
                                     key=context.key, case_id=context.case_id)
        return sorted(items.values(), key=lambda item: item["revision_id"], reverse=True)


@router.get("/briefs/{rid}")
def read_brief(rid: int, read: Reading):
    with access(read) as (session, actor):
        row = scoped_revision(session, actor, rid)
        return Reports(read.app, read.request.state.request_id).view(session, row)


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
            transport="TEST_MOCK" if read.settings.telegram_transport_mock else "TELEGRAM",
            enrolled=bool(actor.telegram_chat),
            bot_configured=bool(read.settings.telegram_bot_token),
            recent=[dict(id=r.id, status=r.status, attempts=r.attempts,
                         event_id=int(r.key.split("/")[1]) if r.key.startswith("case-event/") else None)
                    for r in rows],
        )
