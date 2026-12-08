import asyncio
from importlib.util import find_spec
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

router = APIRouter()


def storage_ready(request: Request) -> bool:
    try:
        root, _, documents, reports, _, database = request.app.state.settings.storage_directories
        if not all(directory.is_dir() for directory in (root, documents, reports, database)):
            return False
        with request.app.state.engine.connect() as connection:
            return connection.exec_driver_sql("SELECT 1").scalar() == 1
    except (OSError, SQLAlchemyError):
        return False


async def model_status(request: Request) -> dict:
    settings = request.app.state.settings
    if settings.resolved_llm_provider == "openai":
        agent_llm = getattr(request.app.state, "agent_llm", None)
        oa = await agent_llm.openai.get_model_status() if agent_llm else None
        ready = bool(oa and oa.loaded) if oa else settings.openai_configured
        return {
            "ollama_connected": False,
            "primary_model": settings.openai_model,
            "active_model": settings.openai_model if ready else None,
            "ai_available": ready,
            "model_installed": ready,
            "model_loaded": ready,
            "inference_operational": ready,
            "ai_error_code": oa.error_code if oa else None,
            "llm_provider": "openai",
            "openai_configured": settings.openai_configured,
        }
    status = await request.app.state.ollama.get_model_status()
    return {
        "ollama_connected": status.reachable,
        "primary_model": status.model_requested,
        "active_model": status.model_requested if status.loaded else None,
        "ai_available": status.installed is True,
        "model_installed": status.installed,
        "model_loaded": status.loaded,
        "inference_operational": status.inference_operational,
        "ai_error_code": status.error_code,
        "llm_provider": "ollama",
        "openai_configured": settings.openai_configured,
    }


@router.get("/health/live")
async def live() -> dict[str, Literal["live"]]:
    return {"status": "live"}


@router.get("/health/ready")
async def ready(request: Request) -> JSONResponse:
    core, ai = await asyncio.gather(run_in_threadpool(storage_ready, request), model_status(request))
    return JSONResponse(
        {"status": "ready" if core else "unready", "core_ready": core, "ai_available": ai["ai_available"]},
        status_code=200 if core else 503,
    )


@router.get("/system/status")
async def system_status(request: Request) -> dict:
    settings = request.app.state.settings
    core, ai = await asyncio.gather(run_in_threadpool(storage_ready, request), model_status(request))
    return {
        "application": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
        "review_date": settings.review_date,
        "storage_ready": core,
        "embedding_dependencies_installed": all(find_spec(name) is not None for name in ("sentence_transformers", "torch")),
        **ai,
    }
