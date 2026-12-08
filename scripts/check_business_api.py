"""Native Phase 14 checks against loopback HTTP and a disposable copy of the runtime."""
import argparse
import asyncio
from contextlib import closing, contextmanager
from hashlib import sha256, file_digest
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter, sleep
from unittest.mock import patch
from uuid import uuid4

import httpx
import pymupdf
import uvicorn
from alembic import command
from alembic.config import Config
from filelock import FileLock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from app.core.config import Settings
from app.main import create_app


def snapshot(settings):
    def digest(path):
        with path.open("rb") as stream:
            return file_digest(stream,"sha256").hexdigest()
    manifest = json.loads((ROOT/"docs/SUBMISSION_SHA256SUMS.json").read_text(encoding="utf-8"))["files"]
    assert len(manifest)==17 and all(digest(ROOT/x["path"])==x["sha256"] for x in manifest)
    with closing(sqlite3.connect(Path(settings.sqlite_url.database).as_uri()+"?mode=ro",uri=True)) as db:
        baseline = {t:db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in
            ("projects","milestones","source_evidence","source_documents","blockers","risk_alerts","monitoring_evaluations")}
        assert db.execute("SELECT count(DISTINCT observation_id) FROM blocker_reconciliations").fetchone()[0]==19
        stored = {name:digest(settings.storage_directories[2]/name) for name, in db.execute("SELECT storage_ref FROM source_documents")}
        checksum = sha256("\n".join(db.iterdump()).encode()).hexdigest()
    assert list(baseline.values())==[12,21,35,13,6,8,33] and len(stored)==13
    index = settings.storage_directories[1]
    with closing(sqlite3.connect((index/"chroma.sqlite3").as_uri()+"?mode=ro",uri=True)) as db:
        assert db.execute("SELECT count(*) FROM embeddings").fetchone()[0]==60
    return checksum,stored,{str(p.relative_to(index)):digest(p) for p in index.rglob("*") if p.is_file()}


def clone(original,path,token):
    dest = path/"data.db"
    with closing(sqlite3.connect(Path(original.sqlite_url.database).as_uri()+"?mode=ro",uri=True)) as source:
        with closing(sqlite3.connect(dest)) as copy:
            source.backup(copy)
    with FileLock(str(original.storage_directories[1])+".lock",timeout=1):
        shutil.copytree(original.storage_directories[1],path/"vector_index")
    shutil.copytree(original.storage_directories[2],path/"documents")
    settings = Settings(storage_root=path,database_url=f"sqlite:///{dest.as_posix()}",
        model_cache_directory=original.storage_directories[4],local_operator_token=token)
    config = Config(str(ROOT/"backend/alembic.ini"))
    config.set_main_option("script_location",str(ROOT/"backend/migrations"))
    with patch.dict(os.environ,{"DATABASE_URL":str(settings.sqlite_url)}):
        command.upgrade(config,"head")
        command.check(config)
    return settings


@contextmanager
def http_server(settings):
    app = create_app(settings)
    listener = socket.socket()
    listener.bind(("127.0.0.1",0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app,log_level="warning",timeout_graceful_shutdown=30,proxy_headers=False))
    thread = Thread(target=lambda: asyncio.run(server.serve(sockets=[listener])),daemon=True)
    start = perf_counter()
    thread.start()
    try:
        while not server.started and thread.is_alive() and perf_counter()-start<15:
            sleep(.03)
        assert server.started
        with httpx.Client(base_url=f"http://127.0.0.1:{port}/api/v1",timeout=195,trust_env=False) as client:
            yield client,round((perf_counter()-start)*1000,2)
    finally:
        server.should_exit = True
        thread.join(30)
        listener.close()
        assert not thread.is_alive()


def pdf(sentence):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((50,70),"Synthetic follow-up inspection\nProject ID: VAR-07\nInspection date: 2026-11-24\n"
                         "Milestone ID: VAR-07-M2\nVAR-07-M2: "+sentence)
        return doc.tobytes()


def run(original,folder):
    token = uuid4().hex
    settings = clone(original,folder,token)
    report = {"checks":{},"timings_ms":{},"examples":{}}
    counts = report["checks"]
    initial = snapshot(settings)
    with http_server(settings) as (http,startup):
        report["timings_ms"]["startup"] = startup

        def call(method,path,*,sample=None,expected=200,**kw):
            start = perf_counter()
            response = http.request(method,path,**kw)
            assert response.status_code==expected,(path,response.status_code,response.text[:280])
            if sample:
                report["timings_ms"][sample] = round((perf_counter()-start)*1000,2)
            return response.json()

        get = lambda path,**kw:call("GET",path,**kw)
        post = lambda path,**kw:call("POST",path,**kw)
        dashboard=get("/dashboard/summary",sample="dashboard")
        report["examples"]["dashboard"]=dashboard
        d=dashboard["data"]
        assert (d["total_projects"],d["total_milestones"],d["upcoming_milestones"])==(12,21,2)
        assert d["decision_counts"]==dict(CONFIRMED_RISK=2,NO_CONFIRMED_RISK=14,INSUFFICIENT_EVIDENCE=5)
        counts["A"]=True
        report["examples"]["project"]=get("/projects/VAR-07",sample="project")
        risks=get("/risks",sample="risks")["data"]["items"]
        hidden=next(r for r in risks if r["classification"]=="HIDDEN_HANDOVER_RISK")
        assert hidden["milestone_id"]=="VAR-07-M2" and hidden["risk_id"]
        assert any(r["milestone_id"]=="VAR-05-M1" and r["days_remaining"]==14 for r in risks)
        report["examples"]["risk"]=get(f'/risks/{hidden["risk_id"]}')
        counts["B"]=True
        f=get("/financials/summary",sample="financial")["data"]
        b=get("/financials/projects/BUN-01")["data"]
        assert (f["approved_rupees"],f["spent_rupees"],f["remaining_rupees"],f["utilization_pct"])==(83200000,58700000,24500000,"70.55")
        assert b["overrun_rupees"]==300000
        counts["C"]=True
        history=get("/blockers",params={"project_id":"VAR-01"})["data"]["items"][0]
        route=f'/blockers/{history["blocker_id"]}/history'
        assert get(route,params={"review_date":"2026-11-22"})["data"]["state"]=="OPEN"
        assert get(route,params={"review_date":"2026-11-23"})["data"]["state"]=="RESOLVED"
        counts["D"]=True
        csv=get("/evidence/7")
        page=get("/evidence/35")
        assert (csv["data"]["ordinal"],page["data"]["ordinal"])==(7,2)
        assert "Stored materials" in page["data"]["page_text"]
        report["examples"]["evidence"]=csv
        asset=http.get("/documents/13/content")
        assert asset.status_code==200 and asset.content.startswith(b"%PDF-")
        counts["E"]=True
        assert get("/review-candidates")["data"]["total"]==6
        counts["F"]=True
        warm=post("/assistant/warmup",sample="warmup")["data"]
        assert warm["bge_ready"] and warm["qwen_ready"],warm
        report["warmup"]=warm
        structured=post("/assistant/ask",json={"question":"What is the portfolio expenditure?"},sample="structured")
        assert structured["data"]["validation"]["validation_status"]=="PASSED"
        hybrid=post("/assistant/ask",json={"question":"Explain VAR-07-M2 using the original inspection page and register."},sample="hybrid")
        a=hybrid["data"]
        assert a["generation_method"]=="local_qwen_extractive" and a["validation"]["validation_status"]=="PASSED",a
        assert a["tool_call_count"]==2 and a["model_call_count"]==1
        counts["G"]=True
        report["examples"]["assistant"]=hybrid
        assert snapshot(settings)==initial
        counts["J"]=True
        try:
            report["gpu_memory_mib_after_hybrid"] = int(subprocess.check_output(
                ["nvidia-smi","--query-gpu=memory.used","--format=csv,noheader,nounits"],text=True).strip())
        except (OSError,ValueError,subprocess.SubprocessError):
            report["gpu_memory_mib_after_hybrid"] = None

        def upload(blob,name,sample=None):
            payload=post("/imports/inspections",files=[("files",(name,blob,"application/pdf"))],
                         headers={"X-Operator-Token":token},expected=202,sample=sample)
            payload["data"].pop("safe_error_message",None)
            return payload

        def poll(job_id):
            start=perf_counter()
            while perf_counter()-start<260:
                item=get(f"/jobs/{job_id}")
                if item["data"]["status"]=="RUNNING":
                    report["examples"].setdefault("running_job",item)
                    summary = http.get("/dashboard/summary")
                    if summary.status_code==409:
                        assert summary.json()["error"]["code"]=="DATA_REVISION_CHANGED"
                    else:
                        assert summary.status_code==200 and summary.json()["freshness_status"] in {
                            "PROCESSING","CURRENT","PARTIAL","STALE"}
                if item["data"]["status"] not in {"QUEUED","RUNNING"}:
                    return item,round((perf_counter()-start)*1000,2)
                sleep(.25)
            raise AssertionError("Job did not finish")

        def run_pdf(blob,name,label):
            accepted=upload(blob,name,label+"_acceptance")
            report["examples"].setdefault("accepted_upload",accepted)
            job,elapsed=poll(accepted["data"]["job_id"])
            report["timings_ms"][label+"_job"] = elapsed
            report[label]=job["data"]
            print(label,json.dumps(job["data"],default=str),file=sys.stderr,flush=True)
            return job["data"]

        resolution=pdf("Stored materials blocker was resolved. The stored materials were removed from the ramp approach.")
        result=run_pdf(resolution,"ramp-followup.pdf","resolution")
        stages=result["stage_results"]
        assert result["status"] in {"COMPLETED","COMPLETED_WITH_WARNINGS"},result
        assert stages["EXTRACT"]["results"]["accepted"].get("RESOLVED")==1
        assert stages["INDEX"]["results"]["newly_embedded"]>0
        assert stages["PUBLISH"]["results"]["persistence"][0]["alerts_closed"]>=1
        assert get(f'/risks/{hidden["risk_id"]}')["data"]["state"]=="CLOSED"
        assert get("/milestones/VAR-07-M2")["data"]["blockers"][0]["state"]=="RESOLVED"
        assert get("/dashboard/summary")["freshness_status"]=="CURRENT"
        answer=post("/assistant/ask",json={"question":"Show the blocker history for VAR-07-M2."})["data"]
        assert "2026-11-24 RESOLVED" in answer["answer_text"]
        search=post("/assistant/ask",json={"question":"Find inspection passages about stored materials removal","selected_project_id":"VAR-07"},
                    sample="snapshot_refresh_search")["data"]
        refresh=[t["scope"]["snapshot_refresh_ms"] for t in search["trace"] if "snapshot_refresh_ms" in t["scope"]]
        assert len(refresh)==1
        report["timings_ms"]["snapshot_refresh"] = refresh[0]
        assert any(e["source"]["source_filename"]=="ramp-followup.pdf" for e in search["citations"]),search
        report["examples"]["completed_job"]=get(f'/jobs/{result["job_id"]}')
        replay=upload(resolution,"same-bytes.pdf")
        assert replay["data"]["job_id"]==result["job_id"]
        counts["I"]=True
        opening=pdf("A broken safety gate blocks the ramp handover.")
        opened=run_pdf(opening,"ramp-gate-inspection.pdf","opening")
        stages=opened["stage_results"]
        assert stages["EXTRACT"]["results"]["accepted"].get("OPEN")==1
        assert stages["RECONCILE"]["results"]["blockers_created"]==1
        assert stages["PUBLISH"]["results"]["persistence"][0]["alerts_created"]>=1
        assert any(r["milestone_id"]=="VAR-07-M2" for r in get("/risks")["data"]["items"]
                   if r["classification"] in {"HIDDEN_HANDOVER_RISK","OTHER_HANDOVER_RISK"})
    offline=settings.model_copy(update={"ollama_base_url":Settings(ollama_base_url="http://127.0.0.1:1").ollama_base_url})
    with http_server(offline) as (http,_):
        assert http.get("/dashboard/summary").status_code==200
        assert not http.get("/system/status").json()["ollama_connected"]
        counts["H"]=True
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    actual=Settings()
    before=snapshot(actual)
    try:
        with TemporaryDirectory(dir=actual.storage_directories[0],prefix="phase14-") as directory:
            output=run(actual,Path(directory))
    finally:
        assert snapshot(actual)==before
    output["original_integrity_equal"]=True
    args.output.write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Phase 14 HTTP and automatic workflow checks passed.")
