"""End-to-end tests for dual OpenAI/Ollama agent engine, governed actions, triage, and Notice PDFs."""
from __future__ import annotations

import asyncio
from datetime import date
from io import BytesIO
import json
from types import SimpleNamespace

import httpx
from pypdf import PdfReader
import pytest
from sqlalchemy.orm import Session

from app.ai.agent_engine import AgentEngine, is_agentic_request
from app.ai.answer_validation import release
from app.ai.llm_provider import AgentLLMClient
from app.ai.ollama_client import OllamaClient
from app.ai.orchestrator import Workflow
from app.ai.query_contracts import Question
from app.ai.query_router import route
from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.main import create_app
from app.models.records import (
    AgentAction,
    AlertEvidence,
    AuditEvent,
    Base,
    Blocker,
    BlockerEvent,
    EvidenceAssociation,
    FollowUpTask,
    Milestone,
    MilestoneSnapshot,
    Project,
    ProjectFinancialSnapshot,
    RiskAlert,
    SourceDocument,
    SourceEvidence,
    SourceImport,
)
from app.services.agent_actions import AgentActionService
from app.services.report_workflow import Reports
from app.services.risk_service import RiskService

HEADERS = {"Host": "localhost:8000", "Origin": "http://localhost:5173"}
PREFIX = "/api/v1"


def _seed_workspace(tmp_path) -> Settings:
    settings = Settings(
        _env_file=None,
        app_env="test",
        storage_root=tmp_path,
        review_date=date(2026, 11, 24),
        risk_window_days=14,
    )
    for directory in settings.storage_directories:
        directory.mkdir(parents=True, exist_ok=True)
    from hashlib import sha256
    doc_bytes = b"%PDF-1.4\n%fake\n"
    csv_bytes = b"project_id,milestone_id,status\nSYN-P0006,SYN-P0006-M02,GREEN\n"
    docs_dir = settings.storage_directories[2]
    (docs_dir / "doc1.pdf").write_bytes(doc_bytes)
    (docs_dir / "reg.csv").write_bytes(csv_bytes)

    from app.db.session import create_sqlite_engine

    engine = create_sqlite_engine(settings.sqlite_url)
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        doc = SourceDocument(
            document_type="INSPECTION_PDF",
            original_filename="SYN-P0006-M02-E02.pdf",
            sha256=sha256(doc_bytes).hexdigest(),
            size_bytes=len(doc_bytes),
            page_count=1,
            storage_ref="doc1.pdf",
            processing_status="SUCCEEDED",
        )
        csv_doc = SourceDocument(
            document_type="REGISTER_CSV",
            original_filename="milestone_register.csv",
            sha256=sha256(csv_bytes).hexdigest(),
            size_bytes=len(csv_bytes),
            page_count=None,
            storage_ref="reg.csv",
            processing_status="SUCCEEDED",
        )
        session.add_all([doc, csv_doc])
        session.flush()

        imp = SourceImport(document_id=csv_doc.id, version=1, status="SUCCEEDED", detail="{}")
        pdf_imp = SourceImport(document_id=doc.id, version=1, status="SUCCEEDED", detail="{}")
        session.add_all([imp, pdf_imp])
        session.flush()

        ev_csv = SourceEvidence(
            document_id=csv_doc.id,
            document_type="REGISTER_CSV",
            evidence_type="CSV_ROW",
            ordinal=1,
            source_date=date(2026, 11, 1),
            validation_status="VERIFIED",
            row_values={"status": "GREEN", "owner_role": "UPSTDC EE"},
        )
        ev_pdf = SourceEvidence(
            document_id=doc.id,
            document_type="INSPECTION_PDF",
            evidence_type="PDF_PAGE",
            ordinal=1,
            source_date=date(2026, 11, 18),
            validation_status="VERIFIED",
            page_text="Inspection S01: Signage retro-reflective sheeting rejected; Avrodh Panjika S11 open hindrance under Clause 44.",
        )
        session.add_all([ev_csv, ev_pdf])
        session.flush()

        proj = Project(external_id="SYN-P0006", name="Heritage Signage Chitrakoot", district="Chitrakoot")
        session.add(proj)
        session.flush()

        ms = Milestone(project_id=proj.id, external_id="SYN-P0006-M02")
        session.add(ms)
        session.flush()

        session.add_all([
            EvidenceAssociation(evidence_id=ev_csv.id, project_id=proj.id, milestone_id=ms.id, status="VERIFIED"),
            EvidenceAssociation(evidence_id=ev_pdf.id, project_id=proj.id, milestone_id=ms.id, status="VERIFIED"),
        ])

        snap = MilestoneSnapshot(
            milestone_id=ms.id,
            import_id=imp.id,
            source_evidence_id=ev_csv.id,
            original_description="Installation of heritage signage",
            milestone_type="HANDOVER",
            planned_due_date=date(2026, 11, 30),
            register_status="GREEN",
            owner_role="UPSTDC Executive Engineer",
            source_effective_date=date(2026, 11, 1),
            approved_rupees=50_00_000,
            spent_rupees=55_00_000,
        )
        fin = ProjectFinancialSnapshot(
            project_id=proj.id,
            import_id=imp.id,
            source_effective_date=date(2026, 11, 1),
            approved_rupees=50_00_000,
            spent_rupees=55_00_000,
        )
        blocker = Blocker(project_id=proj.id, milestone_id=ms.id, description="Retro-reflective sheeting rejected")
        session.add_all([snap, fin, blocker])
        session.flush()

        be = BlockerEvent(
            blocker_id=blocker.id,
            project_id=proj.id,
            milestone_id=ms.id,
            classification="OPEN",
            source_effective_date=date(2026, 11, 18),
            source_evidence_id=ev_pdf.id,
            supporting_excerpt="Signage retro-reflective sheeting rejected.",
            validation_status="VERIFIED",
            association_status="VERIFIED",
        )
        session.add(be)
        session.flush()

        alert = RiskAlert(
            project_id=proj.id,
            milestone_id=ms.id,
            blocker_id=blocker.id,
            register_snapshot_id=snap.id,
            classification="HIDDEN_HANDOVER_RISK",
            severity="HIGH",
            deadline=date(2026, 11, 30),
            days_remaining=6,
            explanation="Register status GREEN contradicts later S01 inspection rejecting retro-reflective sheeting.",
            owner_role="UPSTDC Executive Engineer",
            review_date=date(2026, 11, 24),
            rule_version="v1/w14",
            state="ACTIVE",
            context_key="SYN-P0006:M02:HIDDEN",
            revision=1,
        )
        session.add(alert)
        session.flush()
        session.add(AlertEvidence(alert_id=alert.id, evidence_id=ev_pdf.id, role="BLOCKER_OPEN", excerpt="Signage retro-reflective sheeting rejected."))
    RiskService(engine, settings).evaluate(persist=True)
    engine.dispose()
    return settings


def test_settings_provider_resolution():
    local = Settings(_env_file=None)
    assert local.resolved_llm_provider == "ollama"
    assert not local.openai_configured

    cloud = Settings(_env_file=None, openai_api_key="sk-test-123456", openai_model="gpt-4o-mini")
    assert cloud.resolved_llm_provider == "openai"
    assert cloud.active_agent_model == "gpt-4o-mini"
    assert cloud.openai_configured is True


def test_agent_actions_stage_approve_task_brief_and_notice_pdf(tmp_path):
    settings = _seed_workspace(tmp_path)
    engine = create_sqlite_engine(settings.sqlite_url)
    svc = AgentActionService(engine, settings, request_id="test-req-1")
    fake_app = SimpleNamespace(
        engine=engine,
        reader=engine,
        settings=settings,
        excluded_sources=set(),
        jobs=SimpleNamespace(freshness=lambda *_a, **_kw: SimpleNamespace(
            monitoring="CURRENT", source_revision=1, monitoring_revision="m1", retrieval_revision="r1", retrieval="CURRENT"
        )),
    )

    try:
        # 1. Cross-document audit detects Hidden GREEN + overrun + S11/Clause 44 signals
        audit = svc.cross_document_audit(project_id="SYN-P0006")
        assert audit["finding_count"] >= 2
        assert audit["critical_count"] >= 1

        # 2. Autonomous triage stages Escalation Notice + Review Brief
        triage = svc.run_autonomous_triage(scope_project_ids=["SYN-P0006"], trigger_source="STAGE7_TRIAGE")
        staged = triage["staged_actions"]
        assert len(staged) >= 2
        escalation = next(item for item in staged if item["action_type"] == "ESCALATION_NOTICE")
        brief = next(item for item in staged if item["action_type"] == "REVIEW_BRIEF_DRAFT")

        # 3. Draft Notice PDF renders cleanly before & after approval
        draft_pdf = svc.render_notice_pdf(escalation["action_id"])
        assert len(PdfReader(BytesIO(draft_pdf)).pages) == 1

        # 4. Approving Escalation Notice creates dispatch reference + follow-up task
        executed = svc.approve_action(
            escalation["action_id"],
            approver_label="DM Chitrakoot",
            note="Immediate show-cause issued",
            app=fake_app,
        )
        assert executed["status"] == "EXECUTED"
        assert executed["result_data"]["dispatch_reference"].startswith("UPTD/ESC/")
        assert executed["result_data"]["follow_up_task_id"] > 0

        # 5. Approving Review Brief Draft creates a real versioned Report brief
        brief_exec = svc.approve_action(
            brief["action_id"],
            approver_label="Tourism Nodal Officer",
            app=fake_app,
        )
        assert brief_exec["status"] == "EXECUTED"
        assert brief_exec["result_data"]["report_id"] >= 1

        # 6. Follow-up task lifecycle
        tasks = svc.list_tasks()
        assert len(tasks) >= 1
        upd = svc.update_task_status(tasks[0]["task_id"], "VERIFIED")
        assert upd["status"] == "VERIFIED"
    finally:
        engine.dispose()


def test_openai_tool_calling_agent_turn_with_mock_transport(tmp_path):
    settings = _seed_workspace(tmp_path).model_copy(
        update={"openai_api_key": "sk-mock-key-1234", "openai_model": "gpt-4o-mini"}
    )
    engine = create_sqlite_engine(settings.sqlite_url)
    calls = []

    def mock_openai(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        calls.append(body)
        if len(calls) == 1:
            return httpx.Response(
                200,
                json={
                    "model": "gpt-4o-mini",
                    "usage": {"prompt_tokens": 120, "completion_tokens": 45},
                    "choices": [{
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "stage_escalation_notice",
                                        "arguments": json.dumps({"project_id": "SYN-P0006", "priority": "CRITICAL"}),
                                    },
                                },
                                {
                                    "id": "call_2",
                                    "type": "function",
                                    "function": {
                                        "name": "navigate_workspace_view",
                                        "arguments": json.dumps({"route": "/map", "district": "Chitrakoot", "project_id": "SYN-P0006"}),
                                    },
                                },
                            ],
                        }
                    }],
                },
            )
        return httpx.Response(
            200,
            json={
                "model": "gpt-4o-mini",
                "usage": {"prompt_tokens": 220, "completion_tokens": 60},
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": "Focused Chitrakoot on the map and staged a CRITICAL Escalation Notice for SYN-P0006.",
                    }
                }],
            },
        )

    async def run_agent():
        ollama = OllamaClient(settings, transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"models": []})))
        llm = AgentLLMClient(settings, ollama, openai_transport=httpx.MockTransport(mock_openai))
        fake_service = SimpleNamespace(settings=settings, engine=engine, llm_client=llm, app=None, session=None, model=ollama)
        req = Question(question="Investigate SYN-P0006, stage an escalation notice, and show Chitrakoot on the map.")
        flow = Workflow(fake_service, req)
        flow.answer.resolved_context.review_date = settings.review_date
        flow.answer.resolved_context.risk_window_days = settings.risk_window_days
        await AgentEngine(flow, engine=engine, llm_client=llm).run()
        release(flow.answer, flow.book)
        await llm.close()
        await ollama.close()
        return flow.answer

    try:
        ans = asyncio.run(asyncio.wait_for(run_agent(), timeout=5))
        assert ans.llm_provider == "openai"
        assert ans.generation_method == "deterministic_fallback"
        assert any(d.claim_id=="prose" and d.outcome=="UNSUPPORTED" for d in ans.validation.decisions)
        assert ans.validation.validation_status in {"PASSED", "FILTERED"}
        assert len(ans.proposed_actions) == 1
        assert ans.proposed_actions[0]["project_id"] == "SYN-P0006"
        assert ans.ui_command == {"route": "/map", "district": "Chitrakoot", "project_id": "SYN-P0006"}
    finally:
        engine.dispose()


def test_agent_api_http_and_origin_security(tmp_path):
    from fastapi.testclient import TestClient

    settings = _seed_workspace(tmp_path)
    inner_app = create_app(settings, ollama_transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"models": []})))

    async def local_asgi(scope, receive, send):
        if scope.get("type") == "http":
            scope["client"] = ("127.0.0.1", 50000)
        await inner_app(scope, receive, send)

    with TestClient(local_asgi, base_url="http://localhost") as client:
        bad = client.post(f"{PREFIX}/agent/triage", headers={**HEADERS, "Origin": "https://evil.example"}, json={})
        assert bad.status_code == 403
        assert bad.json()["error"]["code"] == "ORIGIN_NOT_ALLOWED"

        triage = client.post(f"{PREFIX}/agent/triage", headers=HEADERS, json={"project_id": "SYN-P0006"})
        assert triage.status_code == 200
        actions = triage.json()["data"]["staged_actions"]
        esc = next(a for a in actions if a["action_type"] == "ESCALATION_NOTICE")

        listed = client.get(f"{PREFIX}/agent/actions", headers=HEADERS)
        assert listed.status_code == 200
        assert listed.json()["data"]["pending_count"] >= 1

        pdf = client.get(f"{PREFIX}/agent/actions/{esc['action_id']}/notice-pdf", headers=HEADERS)
        assert pdf.status_code == 200
        assert pdf.headers["content-type"] == "application/pdf"

        approved = client.post(
            f"{PREFIX}/agent/actions/{esc['action_id']}/approve",
            headers=HEADERS,
            json={"approver_label": "DM Chitrakoot"},
        )
        assert approved.status_code == 200
        assert approved.json()["data"]["status"] == "EXECUTED"
