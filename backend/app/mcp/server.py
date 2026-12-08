"""Private stdio entry point for the two approved business tools."""
from contextlib import asynccontextmanager
import logging
import os
from threading import Event, Lock
from time import perf_counter
from uuid import uuid4

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.mcp.contracts import (
    Failure, InspectionArguments, InspectionResult, RegisterArguments, RegisterResult, ToolError,
)
from app.mcp.inspection_tool import InspectionTool
from app.mcp.read_support import result_bytes
from app.mcp.register_tool import register_query
from app.mcp.windows_stdio import native_stdin

logger = logging.getLogger(__name__)
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


def create_server(settings, engine, cleaned):
    inspections = InspectionTool(engine, settings)
    worker = Lock()

    @asynccontextmanager
    async def lifespan(_server):
        try:
            yield
        finally:
            if worker.acquire(blocking=False):
                try:
                    inspections.close()
                    inspections.encoder = None
                    cleaned.set()
                finally:
                    worker.release()

    server = FastMCP("ParyatanDrishti AI", lifespan=lifespan)

    async def run(tool, request, make_result, invoke, *, timeout):
        start = perf_counter()
        request_id = uuid4().hex[:12]

        def bounded_work():
            # An abandoned native operation owns the slot until it actually exits.
            if not worker.acquire(blocking=False):
                raise Failure(ToolError.TOOL_TIMEOUT)
            try:
                return invoke(make_result())
            finally:
                worker.release()

        error = None
        try:
            request.check(settings)
            with anyio.fail_after(timeout):
                result = await anyio.to_thread.run_sync(bounded_work, abandon_on_cancel=True)
            result.duration_ms = round((perf_counter() - start) * 1000, 3)
            if result_bytes(result) > settings.mcp_max_response_bytes:
                raise Failure(ToolError.RESPONSE_LIMIT_EXCEEDED)
        except Failure as exc:
            error = exc.code
        except TimeoutError:
            error = ToolError.TOOL_TIMEOUT
        except SQLAlchemyError:
            error = ToolError.DATABASE_UNAVAILABLE
        except Exception:
            error = ToolError.INSUFFICIENT_EVIDENCE
        if error is not None:
            result = make_result()
            result.status = "EMPTY" if error == ToolError.NO_ELIGIBLE_EVIDENCE else "FAILED"
            result.error = error
            result.duration_ms = round((perf_counter() - start) * 1000, 3)
            if isinstance(result, InspectionResult) and error in {
                    ToolError.INDEX_UNAVAILABLE, ToolError.INDEX_INCOMPLETE, ToolError.EMBEDDING_UNAVAILABLE}:
                result.index_coverage_status = "INDEX_INCOMPLETE" if error == ToolError.INDEX_INCOMPLETE else "UNAVAILABLE"
        logger.info("tool=%s operation=%s request=%s status=%s ms=%.3f count=%d error=%s",
                    tool, request.operation, request_id, result.status, result.duration_ms,
                    result.result_count, result.error or "-")
        return result

    @server.tool(annotations=READ_ONLY)
    async def query_project_register(request: RegisterArguments) -> RegisterResult:
        """Read monitoring facts, financial totals, risk decisions, blocker history or register citations.
        Supply request.operation and its required identifiers. Dates use source-effective history, defaulting
        to the configured review date. Filter and page supported lists. Review states describe uncertainty.
        """
        args = request
        return await run("query_project_register", args, lambda: RegisterResult(
            status="SUCCEEDED", operation=args.operation, review_date=args.review_date or settings.review_date,
            risk_window_days=settings.risk_window_days if args.risk_window_days is None else args.risk_window_days),
            lambda result: register_query(engine, settings, args, result), timeout=settings.mcp_tool_timeout_seconds)

    @server.tool(annotations=READ_ONLY)
    async def retrieve_inspection_evidence(request: InspectionArguments) -> InspectionResult:
        """Read original inspection evidence. Supply request.operation plus a query for semantic search,
        a stable exact page location, or a project/milestone ID for listings. Use source dates to filter
        history and request sibling context explicitly. Similarity ranks passages and uncertainty remains visible.
        """
        args = request
        timeout = settings.mcp_tool_timeout_seconds
        if args.operation in {"semantic_search","warm_dependencies"} and inspections.retrieval is None:
            timeout = max(timeout, settings.mcp_cold_search_timeout_seconds)
        return await run("retrieve_inspection_evidence", args, lambda: InspectionResult(
            status="SUCCEEDED", operation=args.operation, review_date=args.review_date or settings.review_date),
            lambda result: inspections.run(args, result), timeout=timeout)

    return server


def main():
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
    # A single request owns the CPU worker. Bound native thread pools as well.
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    settings = Settings()
    logging.basicConfig(level=logging.WARNING)
    logger.setLevel(settings.log_level)
    engine = create_sqlite_engine(settings.sqlite_url, read_only=True)
    cleaned = Event()
    try:
        with native_stdin():
            create_server(settings, engine, cleaned).run(transport="stdio")
    finally:
        engine.dispose()
    if cleaned.is_set():
        logger.info("phase=mcp_server status=STOPPED pid=%d", os.getpid())


if __name__ == "__main__":
    main()

