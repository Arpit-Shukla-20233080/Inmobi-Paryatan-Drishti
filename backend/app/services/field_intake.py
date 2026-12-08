"""Local guided reports. The original transcript and reviewed interpretation stay together."""
from datetime import date
from hashlib import sha256
import json
import re
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.blocker_extractor import INSTRUCTION, Observation, SCHEMA_VERSION, validate
from app.models.records import (ChannelEvent, ExtractionAttempt, FieldDraft, Milestone, Project,
                               SourceDocument, SourceEvidence, SourceImport, EvidenceAssociation)
from app.models.types import EvidenceType
from app.repositories.register import MilestoneRepository
from app.repositories.evidence import HistoricalConflict
from app.schemas.intelligence import GuidedDraft, Intake
from app.schemas.linking_contracts import ReconciliationReport
from app.services.blocker_reconciliation import ReconciliationService, VERSION
from app.services.extraction_service import prepare, store_event
from app.services.job_service import JobError
from app.services.risk_service import RiskService

# A closed phrasebook keeps identifiers and quantities outside translated text.
PHRASES = (
    ("Utility shifting blocks handover.", "बिजली की लाइन हटाने का काम लंबित है।", "बिजली के तार हटे नाहीं, काम रुका बा।"),
    ("Utility shifting blocker was cleared.", "बिजली की लाइन हटाने की बाधा दूर हो गई है।", "बिजली के तार हट गए, बाधा दूर होइ गई।"),
    ("Structural QA blocks handover.", "संरचनात्मक गुणवत्ता जांच लंबित है।", "गुणवत्ता क जांच बाकी बा।"),
    ("Heritage NOC blocks handover.", "पुरातत्व की एनओसी लंबित है।", "पुरातत्व क एनओसी बाकी बा।"),
    ("Budget overrun blocks handover.", "बजट अधिक व्यय के कारण कार्य रुका है।", "खरचा बजट से बढ़ गवा, काम रुका बा।"),
    ("Work is progressing.", "कार्य प्रगति पर है।", "काम चलत बा।"),
)
LANGUAGES = ("en", "hi", "awa")
ISSUES = (
    ("Utility Shifting", r"utilit|pipeline|cable|electric|बिजली|तार|पाइप"),
    ("Structural QA", r"structur|quality|concrete|grout|गुणवत्ता|संरचना"),
    ("Heritage NOC", r"heritage|\basi\b|\bnoc\b|पुरातत्व|एनओसी"),
    ("Budget Overrun", r"budget|overrun|बजट|खरचा"),
)
FORMS = {"S01":"Site Inspection Note","S11":"Avrodh Panjika (Hindrance Register)","S12":"Utilization Certificate"}
# Only a scope/date prefix is copied around a known sentence.
PREFIX = re.compile(r"^(?:(?:[A-Za-z0-9]+(?:[-.][A-Za-z0-9]+)+|[₹\d,]+)\s*[:;,/\-]?\s*)*$")


def translate(text, target):
    for row in PHRASES:
        for phrase in row:
            stripped = text.strip()
            if not stripped.casefold().endswith(phrase.casefold()):
                continue
            offset = text.index(stripped) + len(stripped) - len(phrase)
            if PREFIX.fullmatch(text[:offset].strip()):
                rendered = text[:offset] + row[LANGUAGES.index(target)] + text[offset+len(phrase):]
                invariant = r"(?:[A-Za-z0-9]+(?:[-.][A-Za-z0-9]+)+|(?:₹|INR)\s*[\d,.]+|\d+(?:[,.]\d+)*)"
                if re.findall(invariant,text)==re.findall(invariant,rendered):
                    return rendered, True
    return text, False


def make_draft(session, body, day, draft_id):
    raw = body.raw_text
    if not raw.strip():
        raise JobError("EMPTY_TRANSCRIPT",422)
    language = body.source_language
    if language == "auto":
        language = ("awa" if re.search("बा[। ,]|नाहीं|होइ|गवा|चलत",raw) else
                    "hi" if re.search("[\u0900-\u097f]",raw) else "en")
    english, available = translate(raw, "en")
    canonical = raw if language == "en" and not re.search("[\u0900-\u097f]",raw) else english if available else None
    # Recover scope only from explicit complete IDs and unique, full project names.
    tokens = {t.casefold() for t in re.findall(r"[\w]+(?:[-.][\w]+)+",raw)}
    milestones = [m for m in session.scalars(select(Milestone)) if m.external_id.casefold() in tokens]
    projects = [p for p in session.scalars(select(Project)) if p.external_id.casefold() in tokens
                or re.search(r"(?<!\w)" + re.escape(p.name) + r"(?!\w)",raw,re.I)]
    project_ids = {p.id for p in projects} | {m.project_id for m in milestones}
    project = session.get(Project,next(iter(project_ids))) if len(project_ids)==1 else None
    milestone = milestones[0] if len(milestones)==1 and project else None
    mentioned = {k for k in tokens if re.search(r"-m\d+$",k)}
    if mentioned - {m.external_id.casefold() for m in milestones} or re.search(INSTRUCTION,raw,re.I):
        project = milestone = None
    supplied_dates = set(re.findall(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)",raw))
    effective = day
    if supplied_dates:
        try:
            effective = date.fromisoformat(next(iter(supplied_dates)))
        except ValueError:
            milestone = None
        if len(supplied_dates)!=1 or effective>day:
            milestone = None
    try:
        snap = MilestoneRepository(session).as_of(milestone.id,effective) if milestone else None
    except HistoricalConflict:
        snap = None
    if not snap:
        milestone = None
    kinds = [name for name,pattern in ISSUES if re.search(pattern,canonical or raw,re.I)]
    issue = kinds[0] if len(kinds)==1 else "Progress Update"
    resolved = re.search(r"\b(?:cleared|resolved|removed)\b|दूर हो", canonical or raw,re.I)
    signal = "PROGRESS" if not kinds else "RESOLVED" if resolved else "OPEN_BLOCKER"
    if len(kinds)>1 or (not kinds and not re.search(r"progress|completed|work is progressing|प्रगति|चलत|काम पूरा",raw,re.I)):
        milestone = None
    code = "S01" if signal=="PROGRESS" or issue=="Structural QA" else "S12" if issue=="Budget Overrun" else "S11"
    return GuidedDraft(draft_id=draft_id,detected_language=language,original_text=raw,english_canonical=canonical,
        matched_project_id=project.external_id if project else None,matched_milestone_id=milestone.external_id if milestone else None,
        confidence=1 if milestone else 0.5 if project else 0,detected_issue_type=issue,
        recommended_form=dict(code=code,name=FORMS[code]),target_officer=dict(role=snap.owner_role,district=project.district)
        if project and snap and snap.owner_role else None,prefilled_fields=dict(status_signal=signal,
        severity="HIGH" if signal=="OPEN_BLOCKER" else "MEDIUM",effective_date=effective,summary=raw.strip()[:240]),
        contradicts_green_register=bool(snap and snap.register_status=="GREEN" and signal=="OPEN_BLOCKER"))


def save_draft(session, body, day):
    draft = make_draft(session,body,day,uuid4().hex)
    session.add(FieldDraft(id=draft.draft_id,review_date=day,request=body.model_dump(mode="json"),draft=draft.model_dump(mode="json")))
    session.flush()
    return draft


def stored(session, key):
    row = session.get(FieldDraft,key)
    if row is None:
        raise JobError("DRAFT_NOT_FOUND",404)
    return row


def file_report(read, body):
    engine = read.app.engine
    with Session(engine.execution_options(sqlite_begin_immediate=True)) as session, session.begin():
        if read.settings.officer_mode:
            from app.models.operations import DraftOwner
            if session.get(DraftOwner,body.draft.draft_id):
                raise JobError("OFFICER_DRAFT_CONFIRMATION_REQUIRED",409)
        outcomes = [] if read.settings.officer_mode else None
        filing = file_in_session(session, read, body, evaluations=outcomes)
        if outcomes:
            from app.services.case_policy import CasePolicy
            pid = session.scalar(select(Project.id).filter_by(external_id=body.draft.matched_project_id))
            CasePolicy(session,read.settings).evaluate(read.day,[pid],"legacy-operator",outcomes[0])
        return filing


def file_in_session(session, read, body, *, reviewed=False, reported_amount_rupees=None, evaluations=None):
    record = stored(session,body.draft.draft_id)
    read.day = record.review_date
    draft = body.draft
    if record.draft != draft.model_dump(mode="json"):
        raise JobError("DRAFT_CHANGED",409)
    if not body.confirm_ingest or not draft.matched_milestone_id or not draft.matched_project_id:
        raise JobError("CONFIRMED_SCOPE_REQUIRED",422)
    if record.filing:
        return record.filing
    if not reviewed and make_draft(session,Intake.model_validate(record.request),read.day,record.id) != draft:
        raise JobError("DRAFT_SOURCE_CHANGED",409)
    pid, mid = draft.matched_project_id, draft.matched_milestone_id
    service = RiskService(read.app.engine,read.settings)
    def alert_key(alert):
        return (alert["project_id"],alert["milestone_id"],alert["blocker_id"],alert["classification"])
    prior = service.evaluate_in_session(session,read.day,read.window,project_id=pid)
    existing = {alert_key(alert) for alert in prior["alerts"]}
    raw, canonical = draft.original_text, draft.english_canonical
    if not canonical:
        raise JobError("UNVERIFIED_INTERPRETATION",422)
    text = f"Field report {record.id}\n{raw}"
    if raw != canonical and not (reviewed and canonical in raw):
        label = "Confirmed form fields" if reviewed else "Confirmed English rendering"
        text += f"\n\n{label}\n{canonical}"
    if reviewed and reported_amount_rupees is not None:
        text += f"\nConfirmed reported amount (INR): {reported_amount_rupees}"
    encoded = text.encode()
    unique = sha256(encoded).hexdigest()
    doc = SourceDocument(document_type="FIELD_REPORT",original_filename=f"field-{record.id}.txt",storage_ref=f"database/{record.id}",
        sha256=unique,size_bytes=len(encoded),processing_status="SUCCEEDED")
    session.add(doc)
    session.flush()
    provenance = dict(draft_id=record.id, channel=record.request["channel"],reporter=record.request["reporter_name"],
                      original=raw, english_canonical=canonical,language=draft.detected_language)
    if reviewed and reported_amount_rupees is not None:
        provenance["reported_amount_rupees"] = reported_amount_rupees
    session.add(SourceImport(document_id=doc.id,version=1,status="SUCCEEDED",detail=json.dumps(provenance,ensure_ascii=False)))
    ev = SourceEvidence(document_id=doc.id,document_type=doc.document_type,evidence_type=EvidenceType.FIELD_TEXT,ordinal=1,page_text=text,
        source_date=draft.prefilled_fields.effective_date,content_sha256=sha256(encoded).hexdigest(),validation_status="VERIFIED")
    session.add(ev)
    session.flush()
    milestone = session.scalar(select(Milestone).where(Milestone.external_id==mid))
    for key in (None,milestone.id):
        session.add(EvidenceAssociation(evidence_id=ev.id,project_id=milestone.project_id,milestone_id=key,status="VERIFIED"))
    session.flush()
    unit = prepare(session,ev.id)
    signal = draft.prefilled_fields.status_signal
    accepted = []
    if signal!="PROGRESS":
        # Validate the complete canonical clause, including negation. Keep its exact source offset.
        quote = re.sub(r"^\s*(?:" + re.escape(pid) + r"\s*[,/: -]\s*)?" + re.escape(mid) + r"\s*[:,-]?\s*", "", canonical).strip()
        obs = Observation(milestone=mid,classification="OPEN" if signal=="OPEN_BLOCKER" else "RESOLVED",quote=quote)
        span, reason = validate(unit,obs)
        if reason:
            raise JobError("UNVERIFIED_BLOCKER_TRANSITION",422)
        accepted.append(dict(classification=obs.classification.value,milestone=mid,start=text.index(span),
            quote=span,revised_deadline=None,event_id=store_event(session,unit,obs,span)))
    session.add(ExtractionAttempt(evidence_id=ev.id,model="confirmed-field-report",prompt_version="field-confirmed-1",
        schema_version=SCHEMA_VERSION,state="EXTRACTED" if accepted else "NO_RELEVANT_OBSERVATIONS",
        result=dict(evidence_id=ev.id,document_id=doc.id,filename=doc.original_filename,ordinal=1,effective_date=str(ev.source_date),
                    source_field=None,accepted=accepted,rejected=[])))
    session.flush()
    if accepted:
        reconciliation = ReconciliationReport(status="SUCCEEDED",version=VERSION,dry_run=False)
        ReconciliationService(read.app.engine,review_date=read.day).reconcile_in_session(session,reconciliation,project=pid,milestone=mid)
        decision = next((d for d in reconciliation.decisions if d.source.evidence_id==ev.id),None)
        if not decision or decision.status not in {"LINKED","CREATED","ALREADY_RECONCILED"}:
            raise JobError("BLOCKER_IDENTITY_REQUIRES_REVIEW",422)
    risk = service.evaluate_in_session(session,read.day,read.window,project_id=pid,persist=True)
    if evaluations is not None:
        evaluations.append(risk)
    filing = dict(status="INGESTED",evidence_id=ev.id,risk_recomputed=risk["status"]=="SUCCEEDED",
                  new_alert_triggered=bool(risk["persistence"]["alerts_created"] and any(
                      alert_key(alert) not in existing and any(link["evidence_id"]==ev.id for link in alert["evidence"])
                      for alert in risk["alerts"])))
    record.filing = filing
    for event in session.scalars(select(ChannelEvent).filter_by(draft_id=record.id)):
        if event.feed_item:
            event.feed_item = {**event.feed_item,"status":"SUBMITTED"}
    return filing
