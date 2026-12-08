"""Defensive contracts on disposable storage, with the model transport offline."""
from concurrent.futures import ThreadPoolExecutor
import asyncio
from hashlib import sha256
import os
from types import SimpleNamespace

import pymupdf
import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.stdio import stdio_client

from app.core.config import Settings
from app.api import processing
from app.ingestion.pdf_extractor import validate_inspection
from app.ingestion.inspection_importer import InspectionImporter
from app.main import create_app
from app.mcp.client import local_server
from app.services.processing_coordinator import StageError
from test_business_api import HEADERS, PREFIX, client_for, inspection, setup
from test_report_workflow import approval, draft, href, workspace


@pytest.mark.parametrize("path", [
    "/assistant/warmup", "/assistant/ask", "/imports/register", "/imports/inspections",
    "/jobs/" + "a"*32 + "/retry", "/reports", "/reports/1/revisions/1/approve",
    "/reports/1/revisions/1/revise", "/reports/1/revisions/1/refresh", "/reports/1/revisions/1/pdf",
])
def test_post_origin_policy_precedes_dispatch(setup, path):
    with client_for(setup) as client:
        response = client.post(PREFIX+path, headers={**HEADERS, "Origin":"https://example.invalid"})
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "ORIGIN_NOT_ALLOWED"
        assert client.get(PREFIX+"/reports").json()["data"]["total"] == 0
        assert client.get(PREFIX+"/jobs").json()["data"]["total"] == 0


def test_host_headers_and_browser_response_policy(setup):
    with client_for(setup) as client:
        for host in ("localhost:8000", "127.0.0.1", "[::1]:8000", "example.invalid"):
            response = client.get(PREFIX+"/health/live", headers={"Host":host})
            assert response.status_code == (400 if host=="example.invalid" else 200)
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.headers["referrer-policy"] == "no-referrer"
            assert response.headers["x-frame-options"] == "DENY"
            assert response.headers["x-request-id"]


def test_request_and_file_media_types(setup):
    with client_for(setup) as client:
        response = client.post(PREFIX+"/assistant/ask", content="question", headers={"Content-Type":"text/plain"})
        assert response.status_code == 415
        response = client.post(PREFIX+"/imports/inspections", headers=HEADERS,
                               files={"files":("notes.pdf",inspection(),"image/png")})
        assert response.status_code == 415
        assert client.get(PREFIX+"/jobs").json()["data"]["total"] == 0


def test_default_api_documentation_uses_the_local_schema(setup):
    with client_for(setup) as client:
        for path in ("/docs","/redoc"):
            response = client.get(path)
            assert response.status_code == 200 and response.url.path == "/openapi.json"
            assert PREFIX+"/assistant/ask" in response.json()["paths"]


def test_post_requires_loopback_transport_even_with_a_local_authority(setup):
    with TestClient(create_app(setup), base_url="http://localhost", client=("192.0.2.7",12345)) as client:
        response = client.post(PREFIX+"/assistant/warmup",headers={"Origin":"http://localhost:5173"})
        assert response.status_code == 403 and response.json()["error"]["code"] == "LOCAL_ACCESS_REQUIRED"
        assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_document_text_budget_spans_multiple_pages():
    with pymupdf.open() as doc:
        for _ in range(2):
            doc.new_page().insert_text((36,48),"Routine observation.")
        raw = doc.tobytes()
    assert validate_inspection(raw,"notes.pdf",max_text_chars=42).status == "SUCCEEDED"
    result = validate_inspection(raw,"notes.pdf",max_text_chars=41)
    assert result.status == "REJECTED" and result.errors[0].code == "PDF_TEXT_LIMIT"
    assert not result.pages


@pytest.mark.parametrize("config", [
    {"max_tool_calls":5}, {"llm_context_length":4097}, {"llm_max_concurrent_requests":2},
])
def test_configuration_cannot_raise_inference_ceiling(config):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **config)


@pytest.mark.parametrize("field", ["context","question"])
def test_question_windows_match_rest_limit(setup, field):
    with client_for(setup) as client:
        window = {"risk_window_days":3651}
        body = {"question":"Portfolio summary", **({"context":window} if field=="context" else window)}
        assert client.post(PREFIX+"/assistant/ask",json=body).status_code == 422


def test_two_approvals_share_one_immutable_result(workspace):
    client,_ = workspace
    row = draft(client)
    path = PREFIX+href(row)+"/approve"
    def submit(label):
        response = client.post(path,headers=HEADERS,json=approval(row,label))
        assert response.status_code == 200
        return response.json()["data"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        first,second = pool.map(submit, ("Reviewer A","Reviewer B"))
    assert first["approver_label"] == second["approver_label"]
    assert first["approved_at"] == second["approved_at"]
    assert first["sha256"] == second["sha256"] == row["sha256"]
    assert first["state"] == second["state"] == "APPROVED"


def test_staged_file_must_match_server_assigned_slot(setup):
    with client_for(setup) as client:
        worker = client.app.state.coordinator
        job = SimpleNamespace(id="a"*32,job_type="INSPECTIONS")
        assert worker.staged_part(job,0,{"part":"0.pdf"}) == worker.staging/job.id/"0.pdf"
        with pytest.raises(StageError,match="STAGED_FILE_UNAVAILABLE"):
            worker.staged_part(job,0,{"part":"other.pdf"})


def test_protocol_rejects_unsupported_read_operation(setup):
    async def probe():
        async with stdio_client(local_server(setup)) as streams:
            async with ClientSession(*streams) as session:
                await session.initialize()
                advertised = (await session.list_tools()).tools
                assert {tool.name for tool in advertised} == {"query_project_register","retrieve_inspection_evidence"}
                assert all(tool.annotations.readOnlyHint for tool in advertised)
                response = await session.call_tool("query_project_register",{"request":{"operation":"list_regions"}})
                assert response.isError
    asyncio.run(probe())


def test_excluded_synthetic_identity_never_becomes_a_source(setup):
    raw = inspection("Independent synthetic eligibility marker.")
    with client_for(setup) as client:
        client.app.state.excluded_sources |= {sha256(raw).hexdigest()}
        response = client.post(PREFIX+"/imports/inspections",headers=HEADERS,
                               files={"files":("ordinary.pdf",raw,"application/pdf")})
        assert response.status_code == 415 and response.json()["error"]["code"] == "INELIGIBLE_SOURCE"
        for path in ("/jobs","/sources"):
            assert client.get(PREFIX+path).json()["data"]["total"] == 0


def test_intake_cleans_only_its_own_staging_folder(setup,monkeypatch):
    with client_for(setup) as client:
        key = "b"*32
        shared = client.app.state.coordinator.staging/key
        shared.mkdir(parents=True)
        existing = shared/"reserved.txt"
        existing.write_text("existing",encoding="utf-8")
        monkeypatch.setattr(processing,"uuid4",lambda:SimpleNamespace(hex=key))
        result = client.post(PREFIX+"/imports/inspections",headers=HEADERS,
                             files={"files":("routine.pdf",inspection(),"application/pdf")})
        assert result.status_code == 503 and result.json()["error"]["code"] == "STAGING_UNAVAILABLE"
        assert existing.read_text(encoding="utf-8") == "existing"


def test_unregistered_file_has_no_document_identity(setup):
    marker = b"Independent file outside source storage"
    canary = setup.storage_root/"canary.txt"
    canary.write_bytes(marker)
    with client_for(setup) as client:
        importer = InspectionImporter(client.app.state.engine,setup.storage_directories[2])
        with pytest.raises(OSError,match="Unsafe stored source reference"):
            importer._source_path(canary)
        ordinary = importer.documents/"ordinary"
        ordinary.mkdir()
        alias = importer.documents/"alias"
        if os.name=="nt":
            import _winapi
            _winapi.CreateJunction(str(ordinary),str(alias))
        else:
            alias.symlink_to(ordinary,target_is_directory=True)
        with pytest.raises(OSError,match="Unsafe stored source reference"):
            importer._source_path("alias")
        response = client.get(PREFIX+"/documents/1/content")
        assert response.status_code == 404 and marker not in response.content
        assert client.get(PREFIX+"/sources").json()["data"]["total"] == 0
        assert canary.read_bytes() == marker


def test_damaged_artifact_fails_closed(workspace):
    client,_ = workspace
    row = draft(client)
    path = PREFIX+href(row)
    assert client.post(path+"/approve",headers=HEADERS,json=approval(row)).status_code == 200
    meta = client.post(path+"/pdf",headers=HEADERS).json()["data"]
    files = list(client.app.state.settings.storage_directories[3].rglob("*.pdf"))
    assert len(files)==1 and sha256(files[0].read_bytes()).hexdigest()==meta["sha256"]
    files[0].write_bytes(b"synthetic storage failure")
    response = client.get(path+"/pdf")
    assert response.status_code==503 and response.headers["content-type"].startswith("application/json")
    assert client.get(path).json()["data"]["state"]=="APPROVED"
