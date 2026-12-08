from urllib.parse import quote
from uuid import uuid4
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.query_contracts import Question
from app.models.records import ChannelEvent
from app.models.types import utc_now
from app.schemas.intelligence import Intake, Reply
from app.services.field_intake import save_draft
from app.services.job_service import JobError


def replay(session, body, simulated):
    if body.external_event_id:
        return session.scalar(select(ChannelEvent).filter_by(channel=body.channel,simulated=simulated,
                              external_event_id=body.external_event_id))
    return None


def confirmation(draft):
    officer = draft.target_officer.role if draft.target_officer else "—"
    details = " · ".join([draft.matched_project_id or "—", draft.recommended_form.code, officer])
    text = {"en":"Field report awaits confirmation.", "hi":"क्षेत्र रिपोर्ट पुष्टि की प्रतीक्षा में है।",
            "awa":"मैदानी रपट पुष्टि क इंतजार मा बा।"}[draft.detected_language]
    return text+" "+details


async def inbound(read, body):
    simulated = body.simulated if body.simulated is not None else body.channel!="telegram"
    if not simulated and body.channel!="telegram":
        raise JobError("SIMULATED_CHANNEL_REQUIRED",422)
    async with read.app.channel_lock:
        with Session(read.app.reader) as session:
            prior = replay(session,body,simulated)
            if prior:
                read.day = prior.review_date
                return prior.reply
        raw = body.message_text
        query = raw.rstrip().endswith(("?", "？")) or re.match(r"\s*(what|which|when|how|show|list|summari[sz]e|क्या|कौन|कब|बताओ)\b",raw,re.I)
        lang = body.language_hint if body.language_hint!="auto" else "en"
        if query:
            if read.meta().monitoring in {"PROCESSING","STALE"}:
                raise JobError("MONITORING_NOT_CURRENT",503,retryable=True)
            answer = await read.app.assistant.ask(Question(question=raw,review_date=read.day,language=lang))
            if not answer.validation:
                raise JobError("ANSWER_VALIDATION_UNAVAILABLE",503,retryable=True)
        with Session(read.app.engine.execution_options(sqlite_begin_immediate=True)) as session, session.begin():
            prior = replay(session,body,simulated)
            if prior:
                read.day = prior.review_date
                return prior.reply
            draft = None if query else save_draft(session,Intake(raw_text=raw,source_language=body.language_hint,
                channel=body.channel,reporter_name=body.sender_name),read.day)
            result = Reply(event_id=uuid4().hex,intent="OFFICER_QUERY" if query else "FIELD_REPORT",
                reply_text=answer.answer_text if query else confirmation(draft),
                reply_language=answer.rendered_language if query else draft.detected_language,draft=draft,submission=None,
                confirmation_path="/data?tab=field-intake&draft_id="+quote(draft.draft_id,safe="") if draft else None)
            at = utc_now()
            item = dict(event_id=result.event_id,received_at=at.isoformat(),channel=body.channel,sender_name=body.sender_name,
                        message_text=raw,intent=result.intent,reply_text=result.reply_text,draft_id=draft.draft_id if draft else None,
                        matched_project_id=draft.matched_project_id if draft else None,status="ANSWERED" if query else "DRAFTED",
                        simulated=simulated)
            session.add(ChannelEvent(id=result.event_id,channel=body.channel,simulated=simulated,external_event_id=body.external_event_id,
                received_at=at,review_date=read.day,reply=result.model_dump(mode="json"),feed_item=item,draft_id=item["draft_id"]))
            session.flush()
            old = select(ChannelEvent).where(ChannelEvent.feed_item.is_not(None)).order_by(ChannelEvent.received_at.desc(),
                                                                                           ChannelEvent.id.desc()).offset(100)
            for event in session.scalars(old):
                if event.external_event_id:
                    event.feed_item = None
                else:
                    session.delete(event)
            return result
