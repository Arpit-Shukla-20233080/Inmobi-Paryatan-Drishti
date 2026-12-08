"""Reusable SDK client for the fixed local MCP subprocess."""
from contextlib import AsyncExitStack
from datetime import timedelta
from pathlib import Path
import sys
from time import perf_counter

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError
from pydantic import ValidationError

from app.core.config import ROOT, Settings
from app.mcp.contracts import Failure, INPUTS, INSPECTION, OUTPUTS, ToolError, validate_arguments
from app.mcp.read_support import result_bytes

BACKEND = ROOT / "backend"


def local_server(settings):
    # Explicitly forward only business storage and the settings this process needs.
    names = ("review_date", "risk_window_days", "storage_root", "database_url", "chroma_persist_directory",
             "document_storage_directory", "model_cache_directory", "embedding_model", "embedding_device",
             "embedding_batch_size", "embedding_dimension", "embedding_normalize", "chunk_max_tokens",
             "chunk_overlap_tokens", "chunking_version", "chroma_collection_name", "chroma_distance_metric",
             "retrieval_top_k", "retrieval_max_top_k", "log_level")
    forwarded = settings.model_dump(mode="json", exclude_none=True)
    env = {key.upper(): str(value) for key, value in forwarded.items() if key in names or key.startswith("mcp_")}
    env.update(PYTHONUTF8="1")
    return StdioServerParameters(command=str(Path(sys.executable).absolute()), args=["-m", "app.mcp.server"],
                                 cwd=BACKEND, env=env)


class MCPClient:
    """One transport owned by the task that opens and closes it. Calls are serialized."""

    def __init__(self, settings=None):
        self.settings = settings or Settings()
        self._stack = AsyncExitStack()
        self._session = None
        self._init = None
        self._tools = {}
        self._call_lock = anyio.Lock()
        self.timings_ms = {}

    async def start(self):
        if self._session is not None:
            return
        start = perf_counter()
        try:
            streams = await self._stack.enter_async_context(stdio_client(local_server(self.settings)))
            self._session = await self._stack.enter_async_context(ClientSession(*streams, read_timeout_seconds=timedelta(
                seconds=self.settings.mcp_session_init_timeout_seconds)))
        except BaseException as exc:
            await self.close()
            if not isinstance(exc, Exception):
                raise
            raise Failure(ToolError.SESSION_UNAVAILABLE) from None
        self.timings_ms["transport_start"] = round((perf_counter() - start) * 1000, 3)

    async def initialize(self):
        if self._init is not None:
            return self._init
        if self._session is None:
            await self.start()
        start = perf_counter()
        try:
            with anyio.fail_after(self.settings.mcp_session_init_timeout_seconds):
                self._init = await self._session.initialize()
        except BaseException as exc:
            await self.close()
            if not isinstance(exc, Exception):
                raise
            raise Failure(ToolError.SESSION_UNAVAILABLE) from None
        self.timings_ms["initialization"] = round((perf_counter() - start) * 1000, 3)
        return self._init

    async def list_tools(self):
        await self.initialize()
        if not self._tools:
            start = perf_counter()
            try:
                page = await self._session.list_tools()
            except Exception as exc:
                raise self._transport_failure(exc) from None
            tools = {tool.name: tool for tool in page.tools}
            if (page.nextCursor is not None or len(page.tools) != len(INPUTS) or tools.keys() != INPUTS.keys()
                    or any(not t.annotations or not t.annotations.readOnlyHint or not t.outputSchema
                           or "request" not in t.inputSchema.get("properties", {}) for t in tools.values())):
                raise Failure(ToolError.PROTOCOL_ERROR)
            self._tools = tools
            self.timings_ms["discovery"] = round((perf_counter() - start) * 1000, 3)
        return list(self._tools.values())

    async def get_tool_schema(self, name):
        if name not in INPUTS:
            raise Failure(ToolError.UNKNOWN_TOOL)
        await self.list_tools()
        return self._tools[name]

    async def call_tool(self, name, arguments):
        args = validate_arguments(name, arguments, self.settings)
        async with self._call_lock:
            await self.get_tool_schema(name)
            timeout = self.settings.mcp_tool_timeout_seconds
            if name == INSPECTION and args.operation in {"semantic_search","warm_dependencies"}:
                timeout = max(timeout, self.settings.mcp_cold_search_timeout_seconds)
            try:
                reply = await self._session.call_tool(
                    name, {"request": args.model_dump(mode="json", exclude_unset=True)},
                    read_timeout_seconds=timedelta(seconds=timeout + 2),
                )
            except Exception as exc:
                raise self._transport_failure(exc) from None
            if reply.isError or reply.structuredContent is None:
                raise Failure(ToolError.PROTOCOL_ERROR)
            try:
                result = OUTPUTS[name].model_validate(reply.structuredContent)
                if (result.operation != args.operation
                        or result.review_date != (args.review_date or self.settings.review_date)
                        or not result.matches_request(args, self.settings)):
                    raise ValueError("Unexpected response context")
            except (ValidationError, ValueError):
                raise Failure(ToolError.PROTOCOL_ERROR) from None
            if result_bytes(result) > self.settings.mcp_max_response_bytes:
                raise Failure(ToolError.RESPONSE_LIMIT_EXCEEDED)
            return result

    @staticmethod
    def _transport_failure(exc):
        if isinstance(exc, TimeoutError) or (isinstance(exc, McpError) and exc.error.code == 408):
            return Failure(ToolError.TOOL_TIMEOUT)
        if isinstance(exc, McpError) and exc.error.message != "Connection closed":
            return Failure(ToolError.PROTOCOL_ERROR)
        return Failure(ToolError.SESSION_UNAVAILABLE)

    async def close(self):
        try:
            await self._stack.aclose()
        except* (OSError, anyio.ClosedResourceError, anyio.BrokenResourceError):
            # The transport can already be gone after an unexpected exit.
            pass
        finally:
            self._session = self._init = None
            self._tools.clear()

    async def __aenter__(self):
        await self.initialize()
        return self

    async def __aexit__(self, *exc):
        await self.close()

