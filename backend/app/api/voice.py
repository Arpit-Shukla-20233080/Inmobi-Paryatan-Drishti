from typing import Literal

from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import Reading
from app.api.operations import access
from app.services import voice
from app.services.job_service import JobError

router = APIRouter(tags=["Assistant voice"])
Language = Literal["en", "hi", "awa"]


def authorize_voice(read):
    if "/officer/" in read.request.url.path:
        with access(read):
            pass


@router.post("/assistant/voice/{language}/transcribe")
@router.post("/officer/voice/{language}/transcribe")
async def transcribe(language: Language, read: Reading):
    authorize_voice(read)
    if read.request.headers.get("content-type", "").split(";")[0] != "application/octet-stream":
        raise JobError("EXPECTED_PCM_AUDIO", 415)
    return await run_in_threadpool(voice.transcribe, await read.request.body(), language)


class Speech(BaseModel):
    text: str = Field(min_length=1, max_length=700)


@router.post("/assistant/voice/{language}/speak")
@router.post("/officer/voice/{language}/speak")
def speak(language: Language, body: Speech, read: Reading):
    authorize_voice(read)
    return Response(voice.synthesize(body.text, language), media_type="audio/wav",
                    headers={"Cache-Control": "no-store"})
