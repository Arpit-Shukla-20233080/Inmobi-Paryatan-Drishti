"""Local application routes. Domain decisions come from the verified services."""
from collections import Counter
from hashlib import sha256
import json

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import (ERRORS, FilterKey, Key, Number, Paging as Paging, PagingParams,
                                  Read as Read, Reading, Search, validate_filters)
from app.ai.query_contracts import Answer, Question
from app.mcp.contracts import DecisionStatus, MilestoneInfo, ReviewInfo
from app.mcp.read_support import citation, linked_citation, verify_source
from app.mcp.register_tool import milestone_info, review_items
from app.models.records import (Blocker, EvidenceAssociation, Milestone, ProcessingJob, Project, RiskAlert,
    SourceDocument, SourceEvidence, SourceImport)
from app.models.types import RegisterStatus, RiskClassification
from app.schemas.business import (AssistantStatus, BlockerHistory, Dashboard, Document, Envelope,
    EvidenceLocation, ExactEvidence, FieldEvidence, Financial, MilestoneDetail, Page, ProjectDetail, Risk)
from app.services.blocker_reconciliation import ReconciliationService
from app.services.job_service import JobError
from app.services.risk_engine import blocker_state
from app.services.risk_service import RiskService
from app.services.project_directory import directory_rows
from app.schemas.intelligence import DirectoryRow, MoneyRow, Summary

router = APIRouter(responses=ERRORS,dependencies=[Depends(validate_filters)])


def finance(value):
    return Financial(**value,financial_anomaly=value["coverage"]=="COMPLETE" and bool(value["overrun_rupees"]))


def identities(session):
    return {p.id:p.external_id for p in session.scalars(select(Project))},{
        m.id:m.external_id for m in session.scalars(select(Milestone))}


@router.get("/dashboard/summary",response_model=Envelope[Dashboard])
def dashboard(read: Reading):
    preview = read.preview()
    with Session(read.app.reader) as session:
        districts = Counter(p.district or "Unrecorded" for p in session.scalars(select(Project)))
    deadlines = Counter(d["effective_due_date"][:7] if d["effective_due_date"] else "Unverified"
                        for d in preview["decisions"])
    return read.respond(Dashboard(**preview["summary"],districts=districts,deadlines=deadlines))


@router.get("/projects",response_model=Envelope[Page[DirectoryRow]])
def projects(read: Reading,paging: PagingParams,district: Search=None,search: Search=None,city: Search=None,
             register_status: RegisterStatus|None=None,decision_status: DecisionStatus|None=None):
    preview = read.preview()
    with Session(read.app.reader) as session:
        items = directory_rows(session, preview, read.window, district=district, search=search, city=city,
                               register_status=register_status, decision_status=decision_status)
    return read.respond(paging.pack(items))


@router.get("/projects/{project_id}",response_model=Envelope[ProjectDetail])
def project(project_id: Key,read: Reading,paging: PagingParams):
    result = read.preview(project_id)
    with Session(read.app.reader) as session:
        p = session.scalar(select(Project).filter_by(external_id=project_id))
        data = ProjectDetail(project_id=project_id,name=p.name,district=p.district,
            milestone_count=len(result["decisions"]),financial=finance(result["projects"][0]),
            milestones=paging.pack([milestone_info(m) for m in result["decisions"]]))
    return read.respond(data,project_id)


@router.get("/projects/{project_id}/milestones",response_model=Envelope[Page[MilestoneInfo]])
def project_milestones(project_id: Key,read: Reading,paging: PagingParams,search: Search=None,
                       register_status: RegisterStatus|None=None,decision_status: DecisionStatus|None=None):
    decisions = read.preview(project_id)["decisions"]
    items = [milestone_info(d) for d in decisions if (not register_status or d["original_register_status"]==register_status)
             and (not decision_status or d["decision_status"]==decision_status)
             and (not search or search.casefold() in f'{d["milestone_id"]} {d["milestone_name"]}'.casefold())]
    return read.respond(paging.pack(items),project_id)


@router.get("/milestones/{milestone_id}",response_model=Envelope[MilestoneDetail])
def milestone(milestone_id: Key,read: Reading,project_id: FilterKey=None):
    preview = read.preview(project_id,milestone_id)
    row = preview["decisions"][0]
    with Session(read.app.reader) as session:
        refs = [linked_citation(session,ref) for ref in row["citations"]]
        ids = identities(session)
        active = current_alerts(session,read.day,preview["rule_version"])
        alerts = [current_risk_payload(session,item,row,ids,preview["rule_version"],active)
                  for item in preview["alerts"]]
    return read.respond(MilestoneDetail(**row,source_citations=refs,alerts=alerts),row["project_id"])


@router.get("/financials/summary",response_model=Envelope[Summary])
def financial_summary(read: Reading):
    preview = read.preview()
    projects = [MoneyRow(coverage_status=row["coverage"], **{k: row[k] for k in
        ("project_id", "approved_rupees", "spent_rupees", "remaining_rupees", "utilization_pct")})
        for row in preview["projects"]]
    return read.respond(Summary(**preview["summary"]["financial_totals"], projects=projects))


@router.get("/financials/projects/{project_id}",response_model=Envelope[Financial])
def project_financials(project_id: Key,read: Reading):
    return read.respond(finance(read.preview(project_id)["projects"][0]),project_id)


@router.get("/review-candidates",response_model=Envelope[Page[ReviewInfo]])
def review_candidates(read: Reading,paging: PagingParams,project_id: FilterKey=None,milestone_id: FilterKey=None):
    rows = [ReviewInfo.model_validate(row) for row in review_items(read.preview(project_id,milestone_id)["decisions"])
            if row["candidate"] is not None]
    return read.respond(paging.pack(rows),project_id)


def risk_payload(session, data, decision, ids, version, *, risk_id=None,state="PREVIEW"):
    projects,milestones = ids
    refs = []
    for link in data["evidence"]:
        evidence = session.get(SourceEvidence,link["evidence_id"])
        matching = next((c for c in (decision or {}).get("citations",[]) if c["evidence_id"]==evidence.id
                        and c["role"]==link["role"] and (c["quotation"] or None)==link["excerpt"]),None)
        refs.append(linked_citation(session,matching) if matching else
                    citation(session,evidence,role=link["role"],quote=link["excerpt"]))
    return Risk(risk_id=risk_id,project_id=projects[data["project_id"]],milestone_id=milestones.get(data["milestone_id"]),
        blocker_id=data["blocker_id"],classification=data["classification"],deadline=data["deadline"],
        days_remaining=data["days_remaining"],explanation=data["explanation"],owner_role=data["owner_role"],
        suggested_next_actions=(decision or {}).get("suggested_next_actions",[]) or ([data["follow_up"]] if data["follow_up"] else []),
        review_date=data["review_date"],rule_version=version,state=state,citations=refs,
        original_register_status=(decision or {}).get("original_register_status"),
        decision_status=(decision or {}).get("decision_status"),coverage=(decision or {}).get("evidence_coverage_status"))


def risk_key(data):
    return data["project_id"],data["milestone_id"],data["blocker_id"],data["classification"]


def current_alerts(session,day,version):
    rows = session.scalars(select(RiskAlert).filter_by(state="ACTIVE",review_date=day,rule_version=version))
    return {(row.project_id,row.milestone_id,row.blocker_id,row.classification):row for row in rows}


def current_risk_payload(session,item,decision,ids,version,active):
    match = active.get(risk_key(item))
    matches = match and match.explanation==item["explanation"] and {
        (link.evidence_id,link.role,link.excerpt) for link in match.evidence_links
    }=={(link["evidence_id"],link["role"],link["excerpt"]) for link in item["evidence"]}
    return risk_payload(session,item,decision,ids,version,risk_id=match.id if matches else None,
                        state="ACTIVE" if matches else "PREVIEW")


@router.get("/risks",response_model=Envelope[Page[Risk]])
def risks(read: Reading,paging: PagingParams,project_id: FilterKey=None,milestone_id: FilterKey=None,
          risk_type: RiskClassification|None=None,register_status: RegisterStatus|None=None,
          decision_status: DecisionStatus|None=None,district: Search=None):
    result = read.preview(project_id,milestone_id)
    decisions = {d["milestone_id"]:d for d in result["decisions"]}
    alerts = []
    with Session(read.app.reader) as session:
        ids = identities(session)
        active = current_alerts(session,read.day,result["rule_version"])
        districts = {p.id:(p.district or "").casefold() for p in session.scalars(select(Project))}
        for item in result["alerts"]:
            d = decisions.get(ids[1].get(item["milestone_id"])) or {}
            if ((risk_type and item["classification"]!=risk_type) or (district and districts[item["project_id"]]!=district.casefold())
                or (register_status and d.get("original_register_status")!=register_status)
                or (decision_status and d.get("decision_status")!=decision_status)):
                continue
            alerts.append((item,d))
        alerts.sort(key=lambda x:(ids[0][x[0]["project_id"]],ids[1].get(x[0]["milestone_id"],""),x[0]["classification"],x[0]["blocker_id"] or 0))
        chosen = alerts[paging.offset:paging.offset+paging.limit]
        rows = [current_risk_payload(session,item,d,ids,result["rule_version"],active) for item,d in chosen]
    return read.respond(paging.pack(rows,len(alerts)),project_id)


@router.get("/risks/{risk_id}",response_model=Envelope[Risk])
def risk_detail(risk_id: Number,read: Reading):
    with Session(read.app.reader) as session:
        row = session.get(RiskAlert,risk_id)
        if row is None:
            raise JobError("RISK_NOT_FOUND",404)
        version_window = int(row.rule_version.rsplit("/w",1)[1])
        if ("review_date" in read.request.query_params and read.day!=row.review_date or
                "risk_window_days" in read.request.query_params and read.window!=version_window):
            raise JobError("RISK_REVISION_FILTER_CONFLICT",409)
        ids = identities(session)
        read.day = row.review_date
        scope = ids[0][row.project_id]
        read.window = version_window
        history = RiskService(read.app.reader,read.settings).evaluation_history(
            f"milestone/{ids[1][row.milestone_id]}" if row.milestone_id else f"project/{scope}",row.review_date,read.window)
        referenced = {link.evidence_id for link in row.evidence_links}
        matching = [entry for entry in history if (decision := entry["result"].get("decision")) and
                    decision["register_snapshot_id"]==row.register_snapshot_id and
                    referenced <= {ref["evidence_id"] for ref in decision["citations"]}]
        prior = [entry for entry in matching if entry["recorded_at"]<=row.evaluated_at.isoformat()]
        # The publisher writes the archive after inserting the alert in the same transaction.
        linked = prior[-1] if prior else (matching[0] if matching else None)
        d = linked["result"]["decision"] if linked else {}
        if row.register_snapshot is not None and not d:
            d["original_register_status"] = row.register_snapshot.register_status
        data = {k:getattr(row,k) for k in ("project_id","milestone_id","blocker_id","classification","deadline",
            "days_remaining","explanation","owner_role","follow_up","review_date")}
        data["evidence"] = [{"evidence_id":l.evidence_id,"role":l.role,"excerpt":l.excerpt} for l in row.evidence_links]
        payload = risk_payload(session,data,d,ids,row.rule_version,risk_id=row.id,state=row.state)
    return read.respond(payload,scope)


def history_payload(history,day):
    state = blocker_state(history.blocker_id,history.issue,history.observations,day)
    return BlockerHistory(**history.model_dump(),state=state.state)


@router.get("/blockers",response_model=Envelope[Page[BlockerHistory]])
def blockers(read: Reading,paging: PagingParams,project_id: FilterKey=None,milestone_id: FilterKey=None):
    read.preview(project_id,milestone_id)
    service = ReconciliationService(read.app.reader,review_date=read.day)
    if milestone_id:
        rows = service.list_milestone_blockers(milestone_id,project=project_id)
    elif project_id:
        rows = service.list_project_blockers(project_id)
    else:
        with Session(read.app.reader) as session:
            projects_with_blockers = list(session.scalars(select(Project.external_id).where(
                exists(select(Blocker.id).where(Blocker.project_id==Project.id))).order_by(Project.external_id)))
        rows = [h for project_key in projects_with_blockers for h in service.list_project_blockers(project_key)]
    return read.respond(paging.pack([history_payload(row,read.day) for row in rows]),project_id)


@router.get("/blockers/{blocker_id}/history",response_model=Envelope[BlockerHistory])
def blocker_history(blocker_id: Number,read: Reading):
    row = ReconciliationService(read.app.reader,review_date=read.day).get_blocker_history(blocker_id)
    if row is None:
        raise JobError("BLOCKER_NOT_FOUND",404)
    return read.respond(history_payload(row,read.day),row.project_id)


def allowed_document(session,document_id,state):
    found = session.execute(select(SourceDocument,SourceImport).join(SourceImport).where(
        SourceDocument.id==document_id,SourceDocument.processing_status=="SUCCEEDED",
        SourceImport.status=="SUCCEEDED").order_by(SourceImport.version)).first()
    if not found or found[0].sha256 in state.excluded_sources:
        raise JobError("DOCUMENT_NOT_FOUND",404)
    return found


def visible_evidence(day):
    return (SourceEvidence.validation_status=="VERIFIED",
            or_(SourceEvidence.source_date.is_(None),SourceEvidence.source_date<=day))


def document_payloads(read,session,rows):
    ids = {doc.id for doc,_ in rows}
    if not ids:
        return []
    visible = visible_evidence(read.day)
    recorded = {key:(count,start,end) for key,count,start,end in session.execute(select(
        SourceEvidence.document_id,func.count(),func.min(SourceEvidence.source_date),func.max(SourceEvidence.source_date))
        .where(SourceEvidence.document_id.in_(ids),*visible).group_by(SourceEvidence.document_id))}
    scopes = {key:[] for key in ids}
    for key,project in session.execute(select(SourceEvidence.document_id,Project.external_id).join(
            EvidenceAssociation,EvidenceAssociation.evidence_id==SourceEvidence.id).join(Project).where(
            SourceEvidence.document_id.in_(ids),EvidenceAssociation.status=="VERIFIED",*visible)
            .distinct().order_by(Project.external_id)):
        scopes[key].append(project)
    jobs = {}
    for job in session.scalars(select(ProcessingJob).order_by(ProcessingJob.updated_at.desc(),ProcessingJob.id)):
        for key in job.stage_results.get("IMPORT",{}).get("results",{}).get("documents",[]):
            if key in ids:
                jobs.setdefault(key,job)
        if ids==jobs.keys():
            break
    items = []
    for doc,source_import in rows:
        count,start,end = recorded.get(doc.id,(0,None,None))
        job = jobs.get(doc.id)
        items.append(Document(document_id=doc.id,filename=doc.original_filename,document_type=doc.document_type,
            size_bytes=doc.size_bytes,page_count=doc.page_count,version=source_import.version,
            content_url=f"{read.settings.api_prefix}/documents/{doc.id}/content",imported_at=source_import.imported_at,
            evidence_count=count,first_source_date=start,last_source_date=end,project_ids=scopes[doc.id],
            processing_status=job.status if job else doc.processing_status,processing_warning=job.error_code if job else None,
            job_id=job.id if job else None))
    return items


@router.get("/sources",response_model=Envelope[Page[Document]])
def sources(read: Reading,paging: PagingParams):
    with Session(read.app.reader) as session:
        rows = session.execute(select(SourceDocument,SourceImport).join(SourceImport).where(
            SourceDocument.processing_status=="SUCCEEDED",SourceImport.status=="SUCCEEDED").order_by(
            SourceDocument.id,SourceImport.version))
        items = {}
        for doc,source_import in rows:
            if doc.sha256 not in read.app.excluded_sources:
                items.setdefault(doc.id,(doc,source_import))
        records = list(items.values())[paging.offset:paging.offset+paging.limit]
        return read.respond(paging.pack(document_payloads(read,session,records),len(items)))


@router.get("/documents/{document_id}",response_model=Envelope[Document])
def document(document_id: Number,read: Reading):
    with Session(read.app.reader) as session:
        record = allowed_document(session,document_id,read.app)
        return read.respond(document_payloads(read,session,[record])[0])


@router.get("/documents/{document_id}/evidence",response_model=Envelope[Page[EvidenceLocation]])
def document_evidence(document_id: Number,read: Reading,paging: PagingParams):
    with Session(read.app.reader) as session:
        allowed_document(session,document_id,read.app)
        query = select(SourceEvidence).where(SourceEvidence.document_id==document_id,*visible_evidence(read.day))
        total = session.scalar(select(func.count()).select_from(query.subquery()))
        rows = session.scalars(query.order_by(SourceEvidence.ordinal).offset(paging.offset).limit(paging.limit))
        return read.respond(paging.pack([EvidenceLocation(evidence_id=row.id,ordinal=row.ordinal,
            source_effective_date=row.source_date) for row in rows],total))


@router.get("/documents/{document_id}/content",response_class=Response,responses={200:{"content":{
    "application/pdf":{},"text/csv":{},"text/plain":{}}}})
def document_content(document_id: Number,read: Reading):
    with Session(read.app.reader) as session:
        doc,_ = allowed_document(session,document_id,read.app)
        if doc.document_type == "FIELD_REPORT":
            row = session.scalar(select(SourceEvidence).where(SourceEvidence.document_id==doc.id, *visible_evidence(read.day)))
            if row is None:
                raise JobError("EVIDENCE_OUTSIDE_CUTOFF",404)
            verify_source(session,row)
            return Response(row.page_text, media_type="text/plain", headers={"Cache-Control":"no-store"})
        return stored_document_response(doc, read)


def stored_document_response(doc, read):
    root = read.settings.storage_directories[2]
    path = root/doc.storage_ref
    try:
        if path.resolve()!=path or root not in path.parents or not path.is_file() or doc.size_bytes>32*1024*1024:
            raise OSError
        with path.open("rb") as stream:
            body = stream.read(doc.size_bytes+1)
        if len(body)!=doc.size_bytes or sha256(body).hexdigest()!=doc.sha256:
            raise OSError
    except OSError:
        raise JobError("SOURCE_STORAGE_UNAVAILABLE",503,retryable=True) from None
    pdf = doc.document_type=="INSPECTION_PDF"
    return Response(body,media_type="application/pdf" if pdf else "text/csv",headers={
        "Content-Disposition":f'{"inline" if pdf else "attachment"}; filename="source-{doc.id}.{"pdf" if pdf else "csv"}"',
        "X-Content-Type-Options":"nosniff","Cache-Control":"no-store"})


@router.get("/evidence/{evidence_id}",response_model=Envelope[FieldEvidence | ExactEvidence])
def evidence(evidence_id: Number,read: Reading):
    with Session(read.app.reader) as session:
        row = session.get(SourceEvidence,evidence_id)
        if row is None:
            raise JobError("EVIDENCE_NOT_FOUND",404)
        _, source_import = allowed_document(session,row.document_id,read.app)
        if row.source_date and row.source_date>read.day:
            raise JobError("EVIDENCE_OUTSIDE_CUTOFF",404)
        verify_source(session,row)
        text = row.page_text
        ref = citation(session,row,quote=text,offsets=(0,len(text)) if text else None)
        content_url = f"{read.settings.api_prefix}/documents/{row.document_id}/content"
        if text and row.evidence_type == "PDF_PAGE":
            content_url += f"#page={row.ordinal}"
        if row.evidence_type=="FIELD_TEXT":
            return read.respond(FieldEvidence(**ref.model_dump(),page_text=text,content_url=content_url,
                                field_report=json.loads(source_import.detail)),ref.project_id)
        return read.respond(ExactEvidence(**ref.model_dump(),page_text=text,content_url=content_url),ref.project_id)


def assistant_status_model(app, warm=None):
    state = warm or getattr(app.assistant, "last_warmup", None) or app.assistant.warm or {}
    task = getattr(app.assistant, "warm_task", None)
    if task and not task.done():
        state = {**state, "state": "warming"}
    settings = app.settings
    return AssistantStatus(
        mcp_ready=app.assistant.session.ready,
        bge_ready=bool(state.get("bge_ready")),
        qwen_ready=bool(state.get("qwen_ready")),
        busy=app.assistant.lock.locked(),
        warmup={k:v for k,v in state.items() if k!="session"} or None,
        provider=settings.resolved_llm_provider,
        active_model=settings.active_agent_model,
        openai_configured=settings.openai_configured,
        action_tools_ready=True,
    )


@router.get("/assistant/status",response_model=Envelope[AssistantStatus])
async def assistant_status(read: Reading):
    settings = read.app.settings
    status = assistant_status_model(read.app)
    if settings.resolved_llm_provider == "openai":
        status.qwen_ready = settings.openai_configured
    else:
        current = await read.app.ollama.get_model_status()
        status.qwen_ready = current.installed is True and current.loaded is True
    return await run_in_threadpool(read.respond,status)


@router.post("/assistant/warmup",response_model=Envelope[AssistantStatus])
async def assistant_warmup(read: Reading):
    if read.app.assistant.lock.locked() and read.app.assistant.pending:
        raise JobError("ASSISTANT_BUSY",429,retryable=True)
    warm = await read.app.assistant.warm_up()
    warm = {k:v for k,v in warm.items() if k!="session"}
    return await run_in_threadpool(read.respond,assistant_status_model(read.app,warm))


@router.post("/assistant/ask",response_model=Envelope[Answer])
async def assistant_ask(question: Question,read: Reading):
    if read.app.assistant.pending>=2:
        raise JobError("ASSISTANT_BUSY",429,retryable=True)
    if {"review_date","risk_window_days"} & read.request.query_params.keys():
        raise JobError("ASSISTANT_REVIEW_CONTEXT_IN_BODY",400)
    before = await run_in_threadpool(read.meta)
    if before.monitoring in {"PROCESSING","STALE"}:
        raise JobError("MONITORING_NOT_CURRENT",503,retryable=True)
    question = question.model_copy(update={"request_id":read.request.state.request_id})
    answer = await read.app.assistant.ask(question)
    after = await run_in_threadpool(read.meta)
    if before!=after:
        raise JobError("DATA_REVISION_CHANGED",409,retryable=True)
    if answer.validation is None:
        raise JobError("ANSWER_VALIDATION_UNAVAILABLE",503,retryable=True)
    if answer.resolved_context.review_date:
        read.day = answer.resolved_context.review_date
    warnings = [] if after.retrieval=="CURRENT" else ["RETRIEVAL_FRESHNESS_"+after.retrieval]
    return read.respond(answer,meta=after,warnings=warnings)
