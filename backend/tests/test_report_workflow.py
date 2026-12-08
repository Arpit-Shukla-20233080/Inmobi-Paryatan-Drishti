"""Independent native reports, approval and artifact regression checks."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256

import pymupdf
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion.register_importer import RegisterImporter
from app.models.records import AuditEvent, ReportRevision
from app.schemas.reports import Finding, Snapshot
from app.services import report_workflow
from app.services.job_service import JobError
from app.services.report_pdf import render_pdf
from test_business_api import HEADERS, PREFIX, client_for, get, register, setup


@pytest.fixture
def workspace(setup):
    with client_for(setup) as client:
        importer = RegisterImporter(client.app.state.engine,setup.storage_directories[2])
        assert importer.import_bytes(register(),"independent.csv").status=="SUCCEEDED"
        yield client,importer


def post(client,path,body=None,expected=200,code=None):
    response = client.post(PREFIX+path,headers=HEADERS,json=body or {})
    assert response.status_code==expected,response.text
    if code:
        assert response.json()["error"]["code"]==code
    return response.json().get("data")


def draft(client,body=None):
    return post(client,"/reports",body,201)


def href(row):
    return f"/reports/{row['report_id']}/revisions/{row['revision_id']}"


def approval(row,label="Test officer"):
    return {"expected_sha256":row["sha256"],"confirmed":True,"approver_label":label}


@pytest.mark.parametrize("scope,label",[
    ({"kind":"PORTFOLIO"},"Portfolio"),({"kind":"DISTRICT","district":"sample district"},"Sample district"),
    ({"kind":"PROJECT","project_ids":["XX-77"]},"XX-77"),
    ({"kind":"PRIORITIES","milestone_ids":["XX-77-M1"]},"Selected priorities"),
])
def test_scope_exact_amounts_and_lineage(workspace,scope,label):
    client,_ = workspace
    assert not client.get(PREFIX+"/system/status").json()["ollama_connected"]
    item = draft(client,{"scope":scope})
    facts = item["snapshot"]["facts"]
    assert facts["scope_label"]==label and facts["project_ids"]==["XX-77"]
    assert facts["milestones"]==1 and facts["upcoming"]==0
    assert (facts["totals"]["approved_rupees"],facts["totals"]["spent_rupees"])==(8000000,4000000)
    source = next(ref for ref in facts["sources"] if ref["source_type"]=="CSV_ROW")
    assert (source["evidence_id"],source["ordinal"],source["version"],source["project_id"])==(1,1,1,"XX-77")
    assert source["filename"]=="independent.csv" and source["source_date"]=="2026-11-20"
    assert get(client,"/evidence/1")["data"]["fields"]["owner_role"]=="engineer"


def test_historical_cutoff_and_invalid_configuration(workspace):
    client,_ = workspace
    item = draft(client,{"review_date":"2026-11-18"})
    assert item["review_date"]=="2026-11-18"
    facts = item["snapshot"]["facts"]
    assert (facts["insufficient"],facts["totals"]["approved_rupees"],facts["sources"])==(1,None,[])
    assert any("owner role unverified" in g["reason"] for g in facts["gaps"])
    post(client,href(item)+"/approve",approval(item))
    pdf = client.post(PREFIX+href(item)+"/pdf",headers=HEADERS,json={})
    assert pdf.status_code==200 and pdf.json()["review_date"]==item["review_date"]
    post(client,"/reports",{"scope":{"kind":"DISTRICT","district":"Elsewhere"}},404,"REPORT_SCOPE_NOT_FOUND")
    post(client,"/reports",{"scope":{"kind":"PRIORITIES","risk_ids":[999]}},422,"REPORT_RISK_OUT_OF_SCOPE")
    post(client,"/reports",{"scope":{"kind":"PORTFOLIO","project_ids":["XX-77"]}},422,"INVALID_REQUEST")
    post(client,"/reports",{"approved_rupees":99},422,"INVALID_REQUEST")
    assert client.post(PREFIX+"/reports",headers={"Origin":"http://untrusted.example"},json={}).status_code==403
    assert client.post(PREFIX+"/reports",json={}).status_code==403


def test_revision_approval_immutable_pdf_and_recovery(workspace,monkeypatch):
    client,_ = workspace
    initial = draft(client)
    path = href(initial)
    raw = client.get(PREFIX+path+"/preview")
    with pymupdf.open(stream=raw.content,filetype="pdf") as document:
        assert len(document)==1 and abs(document[0].rect.width-595.276)<.1
        assert abs(document[0].rect.height-841.890)<.1 and "DRAFT" in document[0].get_text()
    assert client.get(PREFIX+path+"/pdf").status_code==409
    revised = post(client,path+"/revise",{"expected_sha256":initial["sha256"],"commentary":"<script>sample</script>"},201)
    latest = href(revised)
    post(client,path+"/approve",approval(initial),409,"REPORT_REVISION_CONFLICT")
    post(client,latest+"/approve",{**approval(revised),"confirmed":False},422,"INVALID_REQUEST")
    approved = post(client,latest+"/approve",approval(revised))
    duplicate = post(client,latest+"/approve",approval(revised,"Different label"))
    assert duplicate==approved and approved["approver_label"]=="Test officer" and not approved["pdf_available"]
    post(client,latest+"/revise",{"expected_sha256":revised["sha256"],"commentary":"replace"},409,"REPORT_REVISION_IMMUTABLE")
    with monkeypatch.context() as scoped:
        def disk_failure(*_args):
            raise JobError("REPORT_ARTIFACT_WRITE_FAILED",503)
        scoped.setattr(report_workflow.Reports,"publish_file",disk_failure)
        post(client,latest+"/pdf",expected=503,code="REPORT_ARTIFACT_WRITE_FAILED")
    assert get(client,latest)["data"]["state"]=="APPROVED"
    metadata = post(client,latest+"/pdf")
    data = client.get(PREFIX+latest+"/pdf")
    assert data.status_code==200 and metadata["sha256"]==sha256(data.content).hexdigest()
    assert post(client,latest+"/pdf")["render_ms"] is None
    with pymupdf.open(stream=data.content,filetype="pdf") as pdf:
        text = pdf[0].get_text()
        assert len(pdf)==1 and "INR 80 lakh" in text and "data row" in text
        assert "<script>sample</script>" in text and not pdf[0].get_links()
        assert "Test officer" in text and "NOT APPROVED" not in text
    with Session(client.app.state.reader) as session:
        row = session.get(ReportRevision,revised["revision_id"])
        artifact = client.app.state.settings.storage_directories[3]/row.artifact_ref
        assert len(list(session.scalars(select(AuditEvent).filter_by(event_type="REPORT_APPROVED"))))==1
    artifact.unlink()
    assert client.get(PREFIX+latest+"/pdf").status_code==503
    assert not get(client,latest)["data"]["pdf_available"]
    assert post(client,latest+"/pdf")["sha256"]==metadata["sha256"]
    refreshed = post(client,latest+"/refresh",{"expected_sha256":revised["sha256"]},201)
    assert refreshed["version"]==3 and refreshed["state"]=="DRAFT"
    assert client.get(PREFIX+latest+"/pdf").content==data.content
    assert get(client,"/reports/"+str(initial["report_id"])+"/revisions")["data"]["total"]==3


def test_safe_approve_revalidation_and_retry(workspace,monkeypatch):
    client,_ = workspace
    item = draft(client)
    endpoint = href(item)+"/approve"
    original = report_workflow.build_facts
    for changes in ("amount","source","owner","deadline"):
        def drift(*args):
            facts,*other = original(*args)
            if changes=="amount":
                facts.totals.spent_rupees += 1
            elif changes=="source":
                facts.sources[0].ordinal += 1
            elif changes=="owner":
                facts.finances[0].owner_role = "Invented role"
            else:
                facts.findings.append(Finding(key="unsupported",project_id="XX-77",milestone_id="XX-77-M1",blocker_id=1,
                    classification="HIDDEN_HANDOVER_RISK",decision_status="CONFIRMED_RISK",issue="Invented blocker",
                    register_status="GREEN",register_date="2026-11-20",inspection_date="2026-11-23",
                    planned_date="2026-11-30",revised_date="2026-12-01",deadline="2026-12-01",days_remaining=7,
                    owner_role="engineer",refs=[1],actions=[]))
            return (facts,*other)
        with monkeypatch.context() as scoped:
            scoped.setattr(report_workflow,"build_facts",drift)
            post(client,endpoint,approval(item),409,"REPORT_FACT_VALIDATION_FAILED")
    with monkeypatch.context() as scoped:
        def overflow(*_args,**_kwargs):
            raise JobError("REPORT_ONE_PAGE_LIMIT",422)
        scoped.setattr(report_workflow,"render_pdf",overflow)
        post(client,endpoint,approval(item),422,"REPORT_ONE_PAGE_LIMIT")
    assert get(client,href(item))["data"]["state"]=="DRAFT"
    assert post(client,endpoint,approval(item))["state"]=="APPROVED"


def test_stale_and_concurrent_expected_revision(workspace):
    client,importer = workspace
    original = draft(client)
    path = href(original)
    later = register().replace(b",40,2026-11-20",b",41,2026-11-24")
    assert importer.import_bytes(later,"later.csv").status=="SUCCEEDED"
    assert get(client,path)["data"]["needs_refresh"]
    post(client,path+"/approve",approval(original),409,"REPORT_DRAFT_STALE")
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(client.post,PREFIX+path+"/refresh",headers=HEADERS,
                              json={"expected_sha256":original["sha256"]}) for _ in range(2)]
        responses = [result.result() for result in pending]
    assert sorted(r.status_code for r in responses)==[201,409]
    refreshed = next(r.json()["data"] for r in responses if r.status_code==201)
    assert refreshed["snapshot"]["facts"]["totals"]["spent_rupees"]==4100000
    assert get(client,path)["data"]["snapshot"]["facts"]["totals"]["spent_rupees"]==4000000


def test_real_pdf_renderer_rejects_overflow(workspace):
    client,_ = workspace
    item = draft(client)
    snapshot = Snapshot.model_validate(item["snapshot"])
    snapshot.facts.scope_label = "Synthetic monitoring scope "*600
    with pytest.raises(JobError,match="REPORT_ONE_PAGE_LIMIT"):
        render_pdf(snapshot,item["report_id"],item["version"])
