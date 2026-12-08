"""Private-chat polling with transactionally deduplicated inbound commands and an outbox."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import httpx
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.channels.telegram import poll
from app.db.session import create_sqlite_engine
from app.models.operations import Case, CaseEvent, Delivery, DraftOwner, Officer
from app.models.records import ChannelEvent, Project
from app.models.types import utc_now
from app.schemas.operations import NewDraft
from app.services.case_policy import LABEL, MESSAGES, current_events
from app.services.job_service import JobError
from app.services.officer_access import assigned_to_case, authorize_project
from app.services.officer_intake import confirm, owned, propose, view


def inbound(engine, settings, update):
    message = update.get("message") or {}
    chat = message.get("chat") or {}
    raw = message.get("text", "")
    uid = update.get("update_id")
    if (
        not settings.officer_mode
        or type(uid) != int
        or chat.get("type") != "private"
        or not chat.get("id")
        or chat["id"] != (message.get("from") or {}).get("id")
        or not isinstance(raw, str)
    ):
        return
    chat_id = str(chat["id"])
    key = f"update/{uid}"
    read = SimpleNamespace(
        app=SimpleNamespace(engine=engine),
        settings=settings,
        day=settings.review_date,
        window=settings.risk_window_days,
    )
    with Session(engine.execution_options(sqlite_begin_immediate=True)) as session, session.begin():
        actor = session.scalar(select(Officer).filter_by(active=True, telegram_chat=chat_id))
        if not actor or session.scalar(select(Delivery.id).filter_by(key=key)):
            return
        draft_key = None
        try:
            with session.begin_nested():
                args = raw.split(maxsplit=3)
                if len(args) == 4 and args[0] == "/report":
                    body = NewDraft(project=args[1], language=args[2], text=args[3])
                    result = propose(session, actor, body, read, "telegram")
                elif len(args) == 2 and args[0] in {"/review", "/status"}:
                    result = view(session, owned(session, actor, args[1]))
                elif len(args) == 3 and args[0] == "/confirm" and args[2].isascii() and args[2].isdigit():
                    result = confirm(session, actor, owned(session, actor, args[1]), int(args[2]), read)
                else:
                    raise ValueError("unsupported command")
                fields = result["fields"]
                text = " · ".join(
                    str(v)
                    for v in (
                        result["message"],
                        result["draft_id"],
                        result["revision"],
                        fields["form"],
                        fields["milestone"],
                        fields["category"],
                        fields["signal"],
                        fields["effective"],
                        result["case_id"],
                    )
                    if v is not None
                )
                if result["case_id"] is None:
                    text += f"\n/confirm {result['draft_id']} {result['revision']}"
                elif args[0] == "/status":
                    case = session.get(Case, result["case_id"])
                    status = current_events(session, [case.project_id], read.day).get(case.id)
                    if status:
                        text += "\n" + MESSAGES[result["language"]][LABEL[status.state]]
                draft_key = result["draft_id"]
        except (ValueError, ValidationError, JobError) as exc:
            text = f"{MESSAGES[actor.language][1]} {getattr(exc, 'code', 'COMMAND')}\n/report PROJECT en|hi|awa TEXT"
        session.add(Delivery(key=key, officer_id=actor.id, chat=chat_id, text=text))
        session.add(
            ChannelEvent(
                id=f"officer-tg-{uid}",
                channel="telegram",
                simulated=False,
                external_event_id=f"officer/{uid}",
                review_date=read.day,
                reply={"actor": actor.id},
                feed_item=None,
                draft_id=draft_key,
            )
        )


async def deliver_one(engine, settings, client, url):
    if not settings.telegram_delivery_enabled:
        return False
    writer = engine.execution_options(sqlite_begin_immediate=True)
    with Session(writer) as session, session.begin():
        # Telegram has no client idempotency key. A crashed send has an unknown outcome.
        for row in session.scalars(
            select(Delivery).where(Delivery.status == "SENDING", Delivery.due <= utc_now())
        ):
            row.status = "UNKNOWN"
        row = session.scalar(
            select(Delivery)
            .where(Delivery.status == "PENDING", Delivery.due <= utc_now())
            .order_by(Delivery.id)
            .limit(1)
        )
        if not row:
            return False
        actor = session.get(Officer, row.officer_id)
        if not actor.active or actor.telegram_chat != row.chat:
            row.status = "CANCELLED"
            return True
        if session.scalar(select(Project.id).where(~Project.external_id.startswith("SYN-P")).limit(1)):
            row.status = "CANCELLED"
            return True
        if row.key.startswith("update/"):
            source = session.get(ChannelEvent, "officer-tg-" + row.key.split("/")[1])
            if source and source.draft_id:
                draft = session.get(DraftOwner, source.draft_id)
                try:
                    authorize_project(session, actor, draft.project_id)
                except JobError:
                    row.status = "CANCELLED"
                    return True
        if row.key.startswith("case-event/"):
            event = session.get(CaseEvent, int(row.key.split("/")[1]))
            case = session.get(Case, event.case_id)
            try:
                authorize_project(session, actor, case.project_id)
            except JobError:
                row.status = "CANCELLED"
                return True
            latest = session.scalar(
                select(CaseEvent)
                .filter_by(case_id=case.id)
                .order_by(CaseEvent.effective.desc(), CaseEvent.id.desc())
                .limit(1)
            )
            if not assigned_to_case(session, actor, case, latest) or latest.state != event.state:
                row.status = "CANCELLED"
                return True
        row.status, row.due = "SENDING", utc_now() + timedelta(minutes=2)
        row.attempts += 1
        identity, payload, tries = row.id, {"chat_id": row.chat, "text": row.text}, row.attempts
    try:
        response = await client.post(url + "/sendMessage", json=payload)
        if response.status_code == 429:
            status = "PENDING"
        elif response.is_success:
            status = "SENT" if response.json().get("ok") else "FAILED"
        else:
            status = "UNKNOWN" if response.status_code >= 500 else "FAILED"
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
        status = "PENDING"
    except (httpx.HTTPError, ValueError):
        status = "UNKNOWN"
    with Session(writer) as session, session.begin():
        row = session.get(Delivery, identity)
        row.status = "FAILED" if tries >= 3 and status == "PENDING" else status
        row.due = utc_now() + timedelta(seconds=2**tries)
    return True


async def run(settings):
    if settings.telegram_transport_mock:
        raise ValueError("Use the jury transport mock for this synthetic outbox")
    if not settings.telegram_bot_token or not settings.telegram_delivery_enabled or not settings.officer_mode:
        raise ValueError("Configure officer mode, Telegram delivery and the test bot token")
    engine = create_sqlite_engine(settings.sqlite_url)

    async def handle(client, url, update):
        await asyncio.to_thread(inbound, engine, settings, update)

    async def drain(client, url):
        for _ in range(20):
            if not await deliver_one(engine, settings, client, url):
                break

    try:
        await poll(settings.telegram_bot_token.get_secret_value(), handle, drain=drain)
    finally:
        engine.dispose()
