"""Real stdio integration with isolated data, plus labelled transport fault doubles."""
import asyncio
from contextlib import asynccontextmanager
import sqlite3

from mcp.types import CallToolResult
import pytest

from app.core.config import Settings
from app.mcp.client import MCPClient, local_server
from app.mcp.contracts import Failure, INSPECTION, REGISTER
from app.services.blocker_reconciliation import ReconciliationService
from app.services.risk_service import RiskService
from test_blocker_reconciliation import GATE, JUNE, one
from test_evidence_indexing import add_page
from test_mcp_tools import fixture, PAGE_TEXT
from test_persistence import database
from test_register_ingestion import importer
from test_risk_engine import local


def snapshot(db):
    with sqlite3.connect(db) as conn:
        return list(conn.iterdump())


def test_real_tool_protocol_and_read_only_replay(local, tmp_path):
    engine, _ = local
    initial = RiskService(engine).evaluate(review_date=JUNE, persist=True)
    assert initial["decisions"][0]["decision_status"] == "NO_CONFIRMED_RISK"
    one(engine, "gate", GATE, JUNE)
    evidence, document = add_page(engine, tmp_path/"docs", "later", PAGE_TEXT, JUNE.replace(day=13))
    ReconciliationService(engine).reconcile_all()
    settings = Settings(database_url=engine.url.render_as_string(hide_password=False),
        model_cache_directory=tmp_path/"no-model", chroma_persist_directory=tmp_path/"no-index")
    before = snapshot(engine.url.database)

    async def verify():
        async with MCPClient(settings) as client:
            init = await client.initialize()
            assert init.serverInfo.name == "ParyatanDrishti AI"
            assert {tool.name for tool in await client.list_tools()} == {REGISTER, INSPECTION}
            for tool in (REGISTER, INSPECTION):
                spec = await client.get_tool_schema(tool)
                assert spec.annotations.readOnlyHint and spec.outputSchema["type"] == "object"
                assert spec.inputSchema["required"] == ["request"]
            with pytest.raises(Failure, match="UNKNOWN_TOOL"):
                await client.call_tool("arbitrary_sql", {"query": "DROP TABLE projects"})
            with pytest.raises(Failure, match="UNKNOWN_OPERATION"):
                await client.call_tool(REGISTER, {"operation":"approve"})
            with pytest.raises(Failure, match="INVALID_ARGUMENTS"):
                await client.call_tool(INSPECTION, {"operation":"semantic_search","query":"x"*1001})
            for _ in range(2):
                r = await client.call_tool(REGISTER, {"operation":"get_milestone_decision",
                    "milestone_id":"T1-1", "review_date":JUNE.isoformat()})
                assert r.data.decision.hidden_green_contradiction
                assert r.freshness_status == "READ_ONLY_PREVIEW"
                assert any(c.quotation == GATE for c in r.citations)
            result = await client.call_tool(INSPECTION, {"operation":"get_page","document_id":document,
                "page_number":1,"review_date":JUNE.replace(day=13).isoformat()})
            assert result.evidence[0].evidence_id == evidence and result.evidence[0].original_passage == PAGE_TEXT
            bad = await client.call_tool(INSPECTION, {"operation":"semantic_search","query":"gate"})
            assert bad.error == "INDEX_UNAVAILABLE" and bad.status == "FAILED"
            missing = await client.call_tool(REGISTER, {"operation":"get_project","project_id":"missing"})
            assert missing.error == "PROJECT_NOT_FOUND"
        assert client._session is None
    asyncio.run(verify())
    assert snapshot(engine.url.database) == before
    assert not settings.chroma_persist_directory.exists()


def test_output_budget_over_protocol(fixture):
    _, settings, _, _, _ = fixture
    limited = settings.model_copy(update={"mcp_max_response_bytes":2048})

    async def verify():
        async with MCPClient(limited) as client:
            r = await client.call_tool(REGISTER, {"operation":"get_milestone","milestone_id":"T1-1",
                "review_date":LATER_FOR_BUDGET})
            assert r.status == "FAILED" and r.error == "RESPONSE_LIMIT_EXCEEDED"
    asyncio.run(verify())


LATER_FOR_BUDGET = "2026-06-12"


def test_timeout_is_structured_over_protocol(fixture):
    _, settings, *_ = fixture
    limited = settings.model_copy(update={"mcp_tool_timeout_seconds":0.0001})

    async def verify():
        async with MCPClient(limited) as client:
            result = await client.call_tool(REGISTER, {"operation":"portfolio_summary"})
            assert result.status == "FAILED" and result.error == "TOOL_TIMEOUT"
    asyncio.run(verify())


def test_client_launch_config_has_no_executable_override():
    params = local_server(Settings())
    assert params.args == ["-m", "app.mcp.server"] and params.cwd.name == "backend"
    with pytest.raises(TypeError):
        MCPClient(command="powershell.exe")


@pytest.mark.parametrize("fault,code", [("schema","PROTOCOL_ERROR"), ("timeout","TOOL_TIMEOUT"),
                                     ("exit","SESSION_UNAVAILABLE")])
def test_fault_doubles_for_call(fault, code):
    class BrokenSession:
        async def call_tool(self, *args, **kwargs):
            if fault == "timeout":
                raise TimeoutError()
            if fault == "exit":
                raise BrokenPipeError()
            return CallToolResult(content=[], structuredContent={"status":"SUCCEEDED"})

    async def verify():
        client = MCPClient()
        client._session = BrokenSession()
        client._init = object()
        client._tools[REGISTER] = object()
        with pytest.raises(Failure, match=code):
            await client.call_tool(REGISTER, {"operation":"portfolio_summary"})
        await client.close()
    asyncio.run(verify())


def test_init_failure_cleans_transport(monkeypatch):
    closed = []

    @asynccontextmanager
    async def transport(_):
        try:
            yield object(), object()
        finally:
            closed.append(True)

    class SilentSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            closed.append(True)

        async def initialize(self):
            await asyncio.sleep(10)

    from app.mcp import client as module
    monkeypatch.setattr(module,"stdio_client",transport)
    monkeypatch.setattr(module,"ClientSession",lambda *a, **k: SilentSession())
    async def verify():
        with pytest.raises(Failure, match="SESSION_UNAVAILABLE"):
            await MCPClient(Settings(mcp_session_init_timeout_seconds=0.01)).initialize()
    asyncio.run(verify())
    assert closed == [True,True]

