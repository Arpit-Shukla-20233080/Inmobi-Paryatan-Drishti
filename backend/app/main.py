import asyncio
import logging
import re
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import inspect, select
from sqlalchemy.orm import sessionmaker
from starlette.exceptions import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from app.ai.llm_provider import AgentLLMClient
from app.ai.ollama_client import OllamaClient
from app.api.agent import router as agent_router
from app.api.operations import router as officer_router
from app.api.voice import router as voice_router
from app.services.voice import MAX_BYTES as VOICE_MAX_BYTES
from app.api.intelligence import router as intelligence_router
from app.api.system import router
from app.api.business import router as business_router
from app.api.processing import excluded_hashes, router as processing_router
from app.api.reports import router as reports_router
from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.mcp.contracts import Failure, ToolError
from app.models.records import ensure_agent_tables
from app.models.operations import Officer
from app.services.assistant_service import AssistantService
from app.services.job_service import JobError, JobService
from app.services.processing_coordinator import Coordinator

logger = logging.getLogger("paryatandrishti")
LOCAL_AUTHORITY = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?", re.I)


def create_app(settings: Settings | None = None, *, ollama_transport=None, openai_transport=None) -> FastAPI:
    settings = settings or Settings()
    logger.setLevel(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = create_sqlite_engine(settings.sqlite_url)
        app.state.engine = engine
        app.state.reader = create_sqlite_engine(settings.sqlite_url,read_only=True)
        app.state.sessions = sessionmaker(engine)
        try:
            for directory in settings.storage_directories:
                try:
                    directory.mkdir(parents=True, exist_ok=True)
                except OSError:
                    logger.warning("event=storage_directory_unavailable")
            with app.state.sessions() as session:
                installed = inspect(session.connection()).has_table(Officer.__tablename__)
                if settings.officer_mode and not installed:
                    raise RuntimeError("Migrate the officer database to revision 0009")
                if installed and not settings.officer_mode and session.scalar(select(Officer.id).limit(1)):
                    raise RuntimeError("Enrolled database requires OFFICER_MODE=true")
            slots = asyncio.Semaphore(1)
            app.state.officer_intents = {}
            app.state.officer_intent_lock = asyncio.Lock()
            app.state.channel_lock = asyncio.Lock()
            draft_settings = settings.model_copy(update={"max_validation_retries":0})
            ollama_draft = OllamaClient(draft_settings, transport=ollama_transport, slots=slots)
            agent_llm = AgentLLMClient(settings, ollama_draft, openai_transport=openai_transport)
            async with OllamaClient(settings, transport=ollama_transport,slots=slots) as client, AssistantService(
                settings,model=ollama_draft, engine=engine, llm_client=agent_llm, app=app
            ) as assistant:
                app.state.ollama = client
                app.state.agent_llm = agent_llm
                app.state.assistant = assistant
                app.state.jobs = JobService(engine,settings)
                app.state.coordinator = Coordinator(app.state.jobs,client)
                from app.services.report_workflow import Reports
                def seed_demo():
                    if settings.officer_mode:
                        return
                    try:
                        Reports(app.state, "system-demo-seed").seed_demo()
                    except (SQLAlchemyError, JobError) as exc:
                        logger.info("event=demo_seed_deferred reason=%s", getattr(exc, "code", type(exc).__name__))
                app.state.coordinator.after_publish = seed_demo
                app.state.excluded_sources = excluded_hashes()
                await asyncio.to_thread(lambda: engine.connect().close())
                await asyncio.to_thread(ensure_agent_tables, engine)
                try:
                    await app.state.coordinator.start()
                    if settings.auto_warmup_on_startup:
                        assistant.start_warmup()
                    seed = app.state.demo_seed_task = asyncio.create_task(asyncio.to_thread(seed_demo))
                    try:
                        yield
                    finally:
                        await seed
                finally:
                    await app.state.coordinator.close()
        finally:
            app.state.reader.dispose()
            engine.dispose()

    interactive_docs = settings.interactive_api_docs and settings.app_env=="development"
    app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan,
                  docs_url="/docs" if interactive_docs else None, redoc_url="/redoc" if interactive_docs else None)
    if not interactive_docs:
        @app.get("/docs",include_in_schema=False)
        @app.get("/redoc",include_in_schema=False)
        async def local_schema():
            return RedirectResponse(app.openapi_url)
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET","POST"],
        allow_headers=["Accept","Content-Type","X-Operator-Token","Authorization"],expose_headers=["X-Request-ID"]
    )
    app.include_router(router, prefix=settings.api_prefix)
    app.include_router(business_router, prefix=settings.api_prefix)
    app.include_router(processing_router, prefix=settings.api_prefix)
    app.include_router(reports_router, prefix=settings.api_prefix)
    app.include_router(agent_router, prefix=settings.api_prefix)
    app.include_router(intelligence_router, prefix=settings.api_prefix)
    app.include_router(officer_router, prefix=settings.api_prefix)
    app.include_router(voice_router, prefix=settings.api_prefix)

    @app.middleware("http")
    async def track_request(request: Request, call_next):
        request.state.request_id = uuid4().hex
        hosts = request.headers.getlist("host")
        if len(hosts) != 1 or not LOCAL_AUTHORITY.fullmatch(hosts[0]):
            return error(request,400,"INVALID_HOST","Expected a local API host")
        if settings.officer_mode and request.method != "OPTIONS" and not request.url.path.startswith(settings.api_prefix+"/officer/"):
            if request.url.path not in {"/openapi.json", settings.api_prefix+"/health/live", settings.api_prefix+"/health/ready"}:
                from app.api.processing import operator
                try:
                    operator(request, request.headers.get("X-Operator-Token"))
                except JobError:
                    return error(request,403,"OFFICER_SCOPE_REQUIRED","Use the authenticated officer API")
        if request.method=="POST":
            if not request.client or request.client.host not in {"127.0.0.1","::1"}:
                return error(request,403,"LOCAL_ACCESS_REQUIRED","A local connection is required")
            origins = request.headers.getlist("origin")
            if origins and (len(origins) != 1 or origins[0] not in settings.cors_origins):
                return error(request,403,"ORIGIN_NOT_ALLOWED","Browser origin is outside the local allowlist")
            path = request.url.path.rstrip("/")
            batch = settings.upload_max_pdfs if path.endswith("/imports/inspections") else 1
            cap = settings.upload_max_bytes*batch+65536 if "/imports/" in path else 16384
            if path.startswith((settings.api_prefix+"/assistant/voice/", settings.api_prefix+"/officer/voice/")) and path.endswith("/transcribe"):
                cap = VOICE_MAX_BYTES
            original_receive = request.receive
            received = 0

            async def limited_receive():
                nonlocal received
                message = await original_receive()
                received += len(message.get("body",b""))
                if received>cap:
                    from starlette.formparsers import MultiPartException
                    # The multipart parser closes all partially spooled files on this exception.
                    if "/imports/" in path:
                        raise MultiPartException("UPLOAD_TOO_LARGE")
                    raise HTTPException(413)
                return message

            length = request.headers.get("content-length")
            if length and length.isdecimal() and (len(length)>12 or int(length)>cap):
                return error(request,413,"UPLOAD_TOO_LARGE","Request body exceeds its limit")
            media = request.headers.get("content-type","").partition(";")[0].strip().lower()
            if path in {settings.api_prefix+"/imports/register",settings.api_prefix+"/imports/inspections"}:
                if media != "multipart/form-data":
                    return error(request,415,"UNSUPPORTED_MEDIA_TYPE","Expected a multipart upload")
            elif path == settings.api_prefix+"/assistant/ask" or path == settings.api_prefix+"/reports" or (
                path.startswith(settings.api_prefix+"/reports/") and path.endswith(("/revise","/refresh","/approve"))
            ) or path.startswith(tuple(settings.api_prefix+s for s in ("/agent/","/intake/","/translate/","/channels/","/precedents/"))) or (
                path.endswith("/simulate-delay") or path.endswith("/assistant/firewall-demo") and length not in {None,"0"}
            ):
                if media != "application/json":
                    return error(request,415,"UNSUPPORTED_MEDIA_TYPE","Expected a JSON request")
            request._receive = limited_receive
        response = await call_next(request)
        response.headers.update(browser_headers)
        response.headers["X-Request-ID"] = request.state.request_id
        logger.info("event=request request_id=%s status=%d", request.state.request_id, response.status_code)
        return response

    browser_headers = {"X-Content-Type-Options":"nosniff","X-Frame-Options":"DENY",
                       "Referrer-Policy":"no-referrer","Content-Security-Policy":"frame-ancestors 'none'; base-uri 'none'"}

    def error(request: Request, status: int, code: str, message: str, headers=None,retryable=False) -> JSONResponse:
        response_headers = {**(headers or {}), **browser_headers, "X-Request-ID": request.state.request_id}
        origins = request.headers.getlist("origin")
        if len(origins)==1 and origins[0] in settings.cors_origins:
            response_headers.update({"Access-Control-Allow-Origin":origins[0],"Vary":"Origin",
                                     "Access-Control-Expose-Headers":"X-Request-ID"})
        return JSONResponse(
            {"error": {"code": code, "message": message}, "request_id": request.state.request_id,"retryable":retryable},
            status_code=status, headers=response_headers,
        )

    @app.exception_handler(HTTPException)
    async def handle_http_error(request: Request, exc: HTTPException):
        if exc.detail=="UPLOAD_TOO_LARGE" or exc.status_code==413:
            return error(request,413,"UPLOAD_TOO_LARGE","Request body exceeds its limit")
        messages = {404: "Resource not found", 405: "Method not allowed"}
        return error(request, exc.status_code, f"HTTP_{exc.status_code}", messages.get(exc.status_code, "Request failed"), exc.headers)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, _exc: RequestValidationError):
        return error(request, 422, "INVALID_REQUEST", "Invalid request")

    @app.exception_handler(JobError)
    async def handle_business_error(request: Request, exc: JobError):
        return error(request,exc.status,exc.code," ".join(exc.code.lower().split("_")).capitalize(),
                     retryable=exc.retryable)

    @app.exception_handler(Failure)
    async def handle_evidence_error(request: Request, exc: Failure):
        status = 404 if exc.code==ToolError.EVIDENCE_NOT_FOUND else 503
        return error(request,status,exc.code.value,"Source evidence unavailable",retryable=status==503)

    @app.exception_handler(SQLAlchemyError)
    async def handle_storage_error(request: Request, _exc: SQLAlchemyError):
        return error(request,503,"DATABASE_UNAVAILABLE","Database unavailable. Check the configured schema and storage",
                     retryable=True)

    @app.exception_handler(Exception)
    async def handle_internal_error(request: Request, _exc: Exception):
        logger.error("event=request_failed request_id=%s", request.state.request_id)
        return error(request, 500, "INTERNAL_ERROR", "Internal server error")

    return app


app = create_app()
