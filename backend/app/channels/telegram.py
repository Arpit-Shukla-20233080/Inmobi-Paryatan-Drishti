"""Loopback officer adapter. A Telegram update ID is the backend replay key."""
import asyncio
import logging
import os
import sys
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values

from app.core.config import ROOT


def config():
    values = {**dotenv_values(ROOT/".env"), **os.environ}
    token, operator = values.get("TELEGRAM_BOT_TOKEN"), values.get("LOCAL_OPERATOR_TOKEN")
    backend = values.get("BACKEND_URL","http://127.0.0.1:8000").rstrip("/")
    frontend = values.get("FRONTEND_BASE_URL","http://localhost:5173").rstrip("/")
    for origin in (frontend,backend):
        url = urlsplit(origin)
        if (url.scheme not in {"http","https"} or url.hostname not in {"localhost","127.0.0.1","::1"} or
                url.username or url.password or url.path or url.query or url.fragment):
            raise ValueError("Expected a loopback origin")
    if not token or not operator:
        raise ValueError("Telegram and local operator credentials are required")
    chats = {s.strip() for s in values.get("TELEGRAM_ALLOWED_CHAT_IDS","").split(",") if s.strip()}
    return token,operator,backend,frontend,chats


async def dispatch(client, telegram, update, operator, backend, frontend, chats):
    message = update.get("message",{})
    chat = str(message.get("chat",{}).get("id",""))
    raw = message.get("text")
    if not chat or not raw or (chats and chat not in chats):
        return
    user = message.get("from",{})
    if len(raw)>900:
        reply = "Please send a field report of 900 characters or fewer."
    else:
        result = await client.post(backend+"/api/v1/channels/inbound",headers={"X-Operator-Token":operator},
            json=dict(channel="telegram",sender_id=str(user.get("id",chat)),sender_name=(user.get("first_name") or "Telegram")[:120],
                      message_text=raw,language_hint="auto",external_event_id=str(update["update_id"]),simulated=False))
        if result.status_code==422:
            reply = "The report needs a shorter, unambiguous description."
        else:
            result.raise_for_status()
            data = result.json()["data"]
            reply = data["reply_text"][:3500]
            if data["confirmation_path"]:
                reply += "\n"+frontend+data["confirmation_path"]
    sent = await client.post(telegram+"/sendMessage",json={"chat_id":chat,"text":reply})
    sent.raise_for_status()
    if not sent.json().get("ok"):
        raise RuntimeError("Telegram did not acknowledge the reply")


async def run():
    token,operator,backend,frontend,chats = config()
    # Telegram requires its bot token in the API path. Suppress URL-level diagnostics.
    for name in ("httpx","httpcore"):
        logging.getLogger(name).setLevel(logging.CRITICAL)
    telegram = "https://api.telegram.org/bot"+token
    offset, backoff = 0, 1
    async with httpx.AsyncClient(timeout=httpx.Timeout(35,connect=5),trust_env=False,follow_redirects=False) as client:
        while True:
            try:
                response = await client.post(telegram+"/getUpdates",json={"offset":offset,"timeout":25,"limit":20,"allowed_updates":["message"]})
                response.raise_for_status()
                batch = response.json()
                if not batch.get("ok"):
                    raise RuntimeError("Polling failed")
                for update in batch["result"]:
                    await dispatch(client,telegram,update,operator,backend,frontend,chats)
                    offset = update["update_id"]+1
                backoff = 1
            except (httpx.HTTPError, RuntimeError, KeyError, ValueError):
                print("Telegram adapter temporarily unavailable. Retrying.",file=sys.stderr)
                await asyncio.sleep(backoff)
                backoff = min(30,backoff*2)
