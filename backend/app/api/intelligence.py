from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.processing import operator
from app.schemas.intelligence import Firewall, Wire
from app.services.firewall_demo import demonstrate
from app.models.records import ChannelEvent
from app.services.field_intake import save_draft, stored, file_report, translate
from app.services.channel_intake import inbound
from app.schemas.intelligence import GuidedDraft, Intake, Submit, Filing, Translate, Translation, Inbound, Reply, Feed

from app.api.dependencies import ERRORS, Key, Reading, validate_filters
from app.schemas.business import Envelope
from app.schemas.intelligence import Advice, AdviceQuery, Delay, Patterns, Simulation
from app.services.intelligence_analytics import patterns, precedents, simulate

router = APIRouter(responses=ERRORS, dependencies=[Depends(validate_filters)])


@router.post("/assistant/firewall-demo",response_model=Envelope[Firewall])
def firewall(read: Reading, body: Wire | None=None):
    return read.respond(demonstrate())


@router.get("/analytics/systemic-patterns", response_model=Envelope[Patterns])
def systemic_patterns(read: Reading):
    return read.respond(patterns(read), warnings=["Unknown monetary bases contribute no amount to exposure sums."])


@router.post("/projects/{project_id}/simulate-delay", response_model=Envelope[Simulation])
def simulate_delay(project_id: Key, body: Delay, read: Reading):
    read.day = body.review_date or read.day
    return read.respond(simulate(read, project_id, body), project_id)


@router.post("/precedents/advise", response_model=Envelope[Advice])
def advise(body: AdviceQuery, read: Reading):
    read.day = body.review_date or read.day
    return read.respond(precedents(read, body))


@router.post("/intake/guided-draft",response_model=Envelope[GuidedDraft])
def guided(body: Intake,read: Reading):
    read.day = body.review_date or read.day
    with Session(read.app.engine.execution_options(sqlite_begin_immediate=True)) as session, session.begin():
        draft = save_draft(session,body,read.day)
    return read.respond(draft)


@router.get("/intake/drafts/{draft_id}",response_model=Envelope[GuidedDraft],dependencies=[Depends(operator)])
def reopen(draft_id: Key,read: Reading):
    with Session(read.app.reader) as session:
        row = stored(session,draft_id)
        read.day = row.review_date
        return read.respond(row.draft)


@router.post("/intake/submit",response_model=Envelope[Filing],dependencies=[Depends(operator)])
def submit(body: Submit,read: Reading):
    return read.respond(file_report(read,body))


@router.post("/translate/view",response_model=Envelope[Translation])
def translation(body: Translate,read: Reading):
    result, available = translate(body.text, body.target_language)
    return read.respond(Translation(target_language=body.target_language,translated_text=result,
                                   translation_available=available,numbers_preserved=True))


@router.post("/channels/inbound",response_model=Envelope[Reply],dependencies=[Depends(operator)])
async def channel_inbound(body: Inbound, read: Reading):
    read.day = body.review_date or read.day
    return read.respond(await inbound(read,body))


@router.get("/channels/feed",response_model=Envelope[Feed],dependencies=[Depends(operator)])
def feed(read: Reading,limit: int=Query(50,ge=1,le=100)):
    with Session(read.app.reader) as session:
        rows = session.scalars(select(ChannelEvent.feed_item).where(ChannelEvent.feed_item.is_not(None))
            .order_by(ChannelEvent.received_at.desc(),ChannelEvent.id.desc()).limit(limit))
        return read.respond(Feed(items=list(rows)))
