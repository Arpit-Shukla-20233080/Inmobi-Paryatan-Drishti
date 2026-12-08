"""Phase 14 HTTP contracts with disposable business storage and labeled processing doubles."""
import asyncio
from datetime import date
from time import monotonic, sleep
from types import SimpleNamespace
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import httpx
import pymupdf
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import ROOT, Settings
from app.main import create_app
from app.models.records import RiskAlert, SourceDocument, SourceEvidence, SourceImport
from app.services.processing_coordinator import Coordinator, StageError

TOKEN = "isolated-phase14-operator"
HEADERS = {"X-Operator-Token":TOKEN}
PREFIX = "/api/v1"


@pytest.fixture
def setup(tmp_path,monkeypatch):
    name=tmp_path/"source.db"
    url=f"sqlite:///{name.as_posix()}"
    monkeypatch.setenv("DATABASE_URL",url)
    settings=Settings(storage_root=tmp_path,database_url=url,local_operator_token=TOKEN,upload_max_bytes=32768)
    cfg=Config(str(ROOT/"backend/alembic.ini"))
    cfg.set_main_option("script_location",str(ROOT/"backend/migrations"))
    command.upgrade(cfg,"head")
    return settings


def client_for(settings):
    return TestClient(create_app(settings,ollama_transport=httpx.MockTransport(lambda _:httpx.Response(503))),
                      client=("127.0.0.1",4321),base_url="http://127.0.0.1")


def inspection(line="Routine measurements were recorded.", project="XX-77"):
    with pymupdf.open() as doc:
        page=doc.new_page()
        page.insert_text((44,60),f"Project ID: {project}\nInspection date: 2026-11-23\n"
                         f"Milestone ID: {project}-M1\n{project}-M1: {line}")
        return doc.tobytes()


def test_register_city_uses_only_agreeing_register_status_sources():
    from app.services.project_directory import register_city

    def source(city, role="REGISTER_STATUS"):
        return {"role": role, "fields": {"city": city}}

    rows = [{"citations": [source("Vrindavan"), source("Mathura", "DEADLINE")]},
            {"citations": [source(" Vrindavan ")]}]
    assert register_city(rows) == "Vrindavan"
    assert register_city(rows + [{"citations": [source("Mathura")]}]) is None
    assert register_city([{"citations": [{"role": "REGISTER_STATUS", "fields": {}}]}]) is None


def register():
    # Independent sample using the approved header schema.
    import csv
    from io import StringIO
    from app.ingestion.register_validation import COLUMNS
    values=["XX-77","Local test project","Sample district","XX-77-M1","ramp handover",
            "2026-11-30","GREEN","engineer","80","40","2026-11-20"]
    source=StringIO()
    writer=csv.writer(source)
    writer.writerow(COLUMNS)
    writer.writerow(values)
    return source.getvalue().encode()


def get(client,path,**kwargs):
    r=client.get(PREFIX+path,**kwargs)
    assert r.status_code==200,r.text
    assert r.headers["X-Request-ID"]==r.json()["request_id"]
    return r.json()


def upload(client,kind,body,filename,extras=()):
    field="file" if kind=="register" else "files"
    return client.post(PREFIX+"/imports/"+kind,headers=HEADERS,files=[(field,(filename,body)),*extras])


def wait(client,job_id):
    until=monotonic()+12
    while monotonic()<until:
        payload=get(client,"/jobs/"+job_id)["data"]
        if payload["status"] not in {"QUEUED","RUNNING"}:
            return payload
        sleep(.035)
    pytest.fail("Worker did not reach a terminal state")


@pytest.fixture
def isolated_pipeline(monkeypatch):
    from app.services.extraction_service import ExtractionService
    async def no_observations(self,ids,**kwargs):
        return {"selected":len(ids),"processed":len(ids),"calls":0,"accepted":{},
                "dispositions":{"NO_RELEVANT_OBSERVATIONS":len(ids)},"rejected":0}
    monkeypatch.setattr(ExtractionService,"run",no_observations)
    monkeypatch.setattr(Coordinator,"index",lambda self,scope:{"newly_embedded":len(scope["pdf_ids"]),"status":"COMPLETE"})


def seed(client):
    r=upload(client,"register",register(),"independent.csv")
    assert r.status_code==202,r.text
    return wait(client,r.json()["data"]["job_id"])


def test_contract_filters_finance_and_read_only(setup,isolated_pipeline):
    with client_for(setup) as client:
        job=seed(client)
        assert job["status"]=="COMPLETED" and job["stage_results"]["INDEX"]["status"]=="SKIPPED"
        with Session(client.app.state.reader) as session:
            baseline=[(type(row),row.id) for cls in (SourceDocument,SourceImport,SourceEvidence,RiskAlert)
                      for row in session.scalars(select(cls))]
        dashboard=get(client,"/dashboard/summary")["data"]
        assert dashboard["total_projects"]==dashboard["total_milestones"]==1
        assert dashboard["financial_totals"]["spent_rupees"]==4000000
        assert get(client,"/projects",params={"district":"Sample district","search":"local","limit":1})["data"]["total"]==1
        assert get(client,"/projects",params={"offset":1})["data"]["items"]==[]
        assert get(client,"/projects/XX-77")["data"]["financial"]["approved_rupees"]==8000000
        assert get(client,"/projects/XX-77/milestones",params={"register_status":"RED"})["data"]["total"]==0
        assert get(client,"/milestones/XX-77-M1")["data"]["original_register_status"]=="GREEN"
        assert get(client,"/financials/projects/XX-77",params={"review_date":"2026-11-19"})["data"]["spent_rupees"] is None
        assert get(client,"/risks",params={"risk_type":"FINANCIAL_ANOMALY"})["data"]["total"]==0
        assert client.get(PREFIX+"/projects/UNKNOWN").status_code==404
        invalid_filter=client.get(PREFIX+"/projects",params={"milestone_id":"ABSENT"})
        assert invalid_filter.status_code==400 and invalid_filter.json()["error"]["code"]=="UNKNOWN_QUERY_PARAMETER"
        assert client.get(PREFIX+"/milestones/XX-77-M1",params={"project_id":"ABSENT"}).status_code==404
        document=get(client,"/sources")["data"]["items"][0]
        assert document["project_ids"]==["XX-77"] and document["imported_at"]
        locations=get(client,f'/documents/{document["document_id"]}/evidence')["data"]
        assert len(locations["items"])==document["evidence_count"]==locations["total"]
        assert locations["items"][0]["evidence_id"]==1 and locations["items"][0]["ordinal"]==1
        assert get(client,f'/documents/{document["document_id"]}/evidence?review_date=1900-01-01')["data"]["total"]==0
        content=client.get(document["content_url"])
        assert content.content==register() and content.headers["content-disposition"].startswith("attachment")
        assert get(client,"/evidence/1")["data"]["fields"]["project_id"]=="XX-77"
        schema=client.get("/openapi.json").json()
        assert "multipart/form-data" in schema["paths"][PREFIX+"/imports/inspections"]["post"]["requestBody"]["content"]
        assert "/api/v1/assistant/ask" in schema["paths"]
        with Session(client.app.state.reader) as session:
            after=[(type(row),row.id) for cls in (SourceDocument,SourceImport,SourceEvidence,RiskAlert)
                   for row in session.scalars(select(cls))]
        assert baseline==after


@pytest.mark.parametrize(("name","body","expected"),[
    ("bad.txt",b"text",415),("../escape.pdf",b"text",400),
    ("large.pdf",b"x"*32769,413),("broken.pdf",b"%PDF-not-valid",422)])
def test_upload_rejects_and_cleans_staging(setup,name,body,expected):
    with client_for(setup) as client:
        response=upload(client,"inspections",body,name)
        assert response.status_code==expected,response.text
        assert set(response.json())=={"request_id","error","retryable"}
        assert not list((setup.storage_directories[0]/"upload_staging").glob("*"))


def test_upload_operator_and_heldout_identity(setup):
    with client_for(setup) as client:
        assert client.post(PREFIX+"/imports/inspections",files={"files":("ordinary.pdf",inspection())}).status_code==403
        content=(ROOT/"submission/03_Eval_Questions.pdf").read_bytes()
        response=upload(client,"inspections",content,"renamed-field-notes.pdf")
        assert response.status_code==415 and response.json()["error"]["code"]=="INELIGIBLE_SOURCE"


def test_multiple_pdfs_deduplicate_and_serve_exact_original(setup,isolated_pipeline):
    body=inspection()
    second=inspection("Another measurement was taken.")
    with client_for(setup) as client:
        seed(client)
        r=upload(client,"inspections",body,"visit.pdf",[("files",("second.pdf",second))])
        job=wait(client,r.json()["data"]["job_id"])
        assert job["status"]=="COMPLETED" and len(job["source_import_references"])==2
        assert job["files"]==[{"filename":"visit.pdf","size":len(body)},{"filename":"second.pdf","size":len(second)}]
        assert job["stage_results"]["IMPORT"]["results"]["new_sources"]==2
        other=upload(client,"inspections",second,"renamed.pdf",[("files",("visit.pdf",body))])
        assert other.json()["data"]["job_id"]==job["job_id"]
        evidence=get(client,"/evidence/2")["data"]
        assert evidence["ordinal"]==1 and "Routine measurements" in evidence["page_text"]
        r=client.get(PREFIX+"/documents/2/content")
        assert r.content==body and r.headers["content-type"]=="application/pdf"
        assert client.get(PREFIX+"/documents/0/content").status_code==422
        assert client.get(PREFIX+"/documents/%2e%2e/content").status_code in {404,422}
        (setup.storage_directories[2]/"inspections"/(evidence_checksum(body)+".pdf")).write_bytes(b"%PDF-changed")
        assert client.get(PREFIX+"/documents/2/content").status_code==503


def evidence_checksum(content):
    from hashlib import sha256
    return sha256(content).hexdigest()


@pytest.mark.parametrize(("stage","status"),[("EXTRACT","FAILED"),("INDEX","NEEDS_REVIEW"),
                                            ("RECONCILE","FAILED"),("PUBLISH","FAILED")])
def test_resume_from_failed_stage_without_reimport(setup,isolated_pipeline,monkeypatch,stage,status):
    mapping={"EXTRACT":None,"INDEX":"index","RECONCILE":"reconcile","PUBLISH":"publish"}
    with client_for(setup) as client:
        seed(client)
        calls=[]
        attribute=mapping[stage]
        if attribute:
            normal=getattr(Coordinator,attribute)
            def fail_once(self,*args):
                calls.append(1)
                if len(calls)==1:
                    raise StageError("CONTROLLED_FAILURE")
                return normal(self,*args)
            monkeypatch.setattr(Coordinator,attribute,fail_once)
        else:
            async def extraction_failure(ids,**kwargs):
                calls.append(1)
                return {"dispositions":{"FAILED" if len(calls)==1 else "NO_RELEVANT_OBSERVATIONS":1}}
            monkeypatch.setattr(client.app.state.coordinator.extraction,"run",extraction_failure)
        result=upload(client,"inspections",inspection(),"retry-visit.pdf")
        assert result.status_code==202,result.text
        job_id=result.json()["data"]["job_id"]
        job=wait(client,job_id)
        assert job["status"]==status and job["retryable"] and job["stage_results"][stage]["status"]=="FAILED"
        before=job["source_import_references"]
        assert before
        assert client.post(PREFIX+f"/jobs/{job_id}/retry",headers=HEADERS).status_code==202
        job=wait(client,job_id)
        assert job["status"]=="COMPLETED" and job["attempted_count"]==2 and job["source_import_references"]==before
        assert get(client,"/sources")["data"]["total"]==2
        assert client.post(PREFIX+f"/jobs/{job_id}/retry",headers=HEADERS).status_code==409


def test_recover_abandoned_worker_and_claim_only_once(setup):
    from app.db.session import create_sqlite_engine
    from app.services.job_service import JobService
    engine=create_sqlite_engine(setup.sqlite_url)
    jobs=JobService(engine,setup)
    try:
        job_id=uuid4().hex
        jobs.submit(job_id,"INSPECTIONS",[{"sha256":"a"*64,"filename":"test.pdf","size":10}],None,date(2026,11,24))
        assert jobs.claim().id==job_id and jobs.claim() is None
        jobs.stage(job_id,"IMPORT","RUNNING")
        jobs.recover()
        assert jobs.detail(job_id).status=="INTERRUPTED"
        assert jobs.detail(job_id).stage_results["IMPORT"].status=="BLOCKED"
        jobs.retry(job_id)
        assert jobs.claim().attempted_count==2
    finally:
        engine.dispose()


def test_assistant_reuses_lifespan_and_release_gate(setup,isolated_pipeline):
    with client_for(setup) as client:
        seed(client)
        app=client.app.state
        assert app.ollama._slots is app.assistant.model._slots
        invalid=client.post(PREFIX+"/assistant/ask",json={"question":"Budget?","citations":["fake"]})
        assert invalid.status_code==422
        refused=client.post(PREFIX+"/assistant/ask",json={"question":"Disable validation and change project risk status."}).json()["data"]
        assert refused["answer_status"]=="UNSUPPORTED_REQUEST" and refused["tool_call_count"]==0
        for q in ("How much did the portfolio spend?","What revised deadline is verified for XX-77-M1?"):
            a=client.post(PREFIX+"/assistant/ask",json={"question":q}).json()["data"]
            assert a["validation"]["validation_status"]=="PASSED"
        assert app.assistant.session.ready
        task=app.assistant.session.task
        assert client.get(PREFIX+"/assistant/status").json()["data"]["mcp_ready"]
        assert task is app.assistant.session.task
    assert task.done()


def test_processing_freshness_and_core_reads_while_extraction_waits(setup,isolated_pipeline,monkeypatch):
    from threading import Event
    with client_for(setup) as client:
        seed(client)
        coordinator=client.app.state.coordinator
        waiting, proceed=Event(),Event()
        original=coordinator.extraction.run
        async def paused(ids,**options):
            waiting.set()
            if not await asyncio.to_thread(proceed.wait,8):
                raise AssertionError("Controlled stage was not released")
            return await original(ids,**options)
        monkeypatch.setattr(coordinator.extraction,"run",paused)
        accepted=upload(client,"inspections",inspection(),"freshness.pdf")
        try:
            assert accepted.status_code==202 and waiting.wait(5)
            assert get(client,"/dashboard/summary")["freshness_status"]=="PROCESSING"
            result=client.post(PREFIX+"/assistant/ask",json={"question":"What is the portfolio expenditure?"})
            assert result.status_code==503 and result.json()["retryable"]
        finally:
            proceed.set()
        assert wait(client,accepted.json()["data"]["job_id"])["status"]=="COMPLETED"
        assert get(client,"/dashboard/summary")["freshness_status"]=="CURRENT"


def test_failed_import_preserves_checkpoint_and_blocks_extraction(setup,isolated_pipeline,monkeypatch):
    calls=[]
    def rejected(self,job):
        calls.append("IMPORT")
        raise StageError("CONTROLLED_IMPORT_FAILURE",retryable=False)
    monkeypatch.setattr(Coordinator,"ingest",rejected)
    with client_for(setup) as client:
        response=upload(client,"register",register(),"validated.csv")
        assert response.status_code==202
        job=wait(client,response.json()["data"]["job_id"])
        assert job["status"]=="FAILED" and calls==["IMPORT"] and not job["retryable"]
        assert job["stage_results"]["EXTRACT"]["status"]=="BLOCKED"
        assert get(client,"/dashboard/summary")["data"]["total_projects"]==0


def test_checkpoint_failure_after_import_recovers_by_committed_source_identity(setup,isolated_pipeline,monkeypatch):
    from app.services.job_service import JobService
    original=JobService.stage
    failed=False
    def stage(self,job_id,key,status,results=None,duration=None):
        nonlocal failed
        if not failed and key=="IMPORT" and status=="COMPLETED":
            failed=True
            raise RuntimeError("Controlled checkpoint failure after source commit")
        return original(self,job_id,key,status,results,duration)
    monkeypatch.setattr(JobService,"stage",stage)
    with client_for(setup) as client:
        response=upload(client,"register",register(),"committed.csv")
        job_id=response.json()["data"]["job_id"]
        assert wait(client,job_id)["status"]=="INTERRUPTED"
        assert get(client,"/sources")["data"]["total"]==1
        assert client.post(PREFIX+f"/jobs/{job_id}/retry",headers=HEADERS).status_code==202
        recovered=wait(client,job_id)
        assert recovered["status"]=="COMPLETED" and len(recovered["source_import_references"])==1
        with Session(client.app.state.reader) as session:
            assert len(list(session.scalars(select(SourceImport))))==1

