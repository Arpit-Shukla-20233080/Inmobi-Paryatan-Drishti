"""Independent deterministic monitoring cases. Extraction fixtures are labelled and local."""
from datetime import date, timedelta
from decimal import Decimal
import socket

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.records import MonitoringEvaluation, RiskAlert, SourceEvidence
from app.repositories.reports import AuditRepository
from app.schemas.linking_contracts import Citation, Decision
from app.schemas.risk_contracts import CoverageIssue, MilestoneDecision, ProjectFinance, SourceRef
from app.services.blocker_reconciliation import ReconciliationService
from app.services.financial_analytics import amounts, physical_progress, portfolio_finance
from app.services.risk_engine import blocker_state, is_handover, schedule
from app.services.risk_service import RiskService
from test_blocker_reconciliation import GATE, CLEAR, JUNE, LATER, one, attempt, page
from test_persistence import database
from test_register_ingestion import importer, row, contents


def event(day, kind="OPEN", n=1, bid=1):
    return Decision(observation_id=n, extraction_attempt_id=n, classification=kind, status="LINKED", blocker_id=bid,
        source=Citation(evidence_id=n, document_id=n, filename="independent.pdf", source_type="PDF_PAGE", ordinal=1,
                        effective_date=day, quotation=GATE))


@pytest.mark.parametrize("offset,window,completed,upcoming,overdue", [
    (0,14,False,True,False), (1,14,False,True,False), (14,14,False,True,False), (15,14,False,False,False),
    (15,15,False,True,False), (-1,14,False,False,True), (None,14,False,False,False),
    (-1,14,True,False,False), (1,14,True,False,False)])
def test_calendar_rules(offset, window, completed, upcoming, overdue):
    day = date(2024,2,28)
    state = blocker_state(1, "gate", [event(day)], day)
    d = MilestoneDecision(project_id="ABC", milestone_id="North", review_date=day, rule_version="test",
        effective_due_date=None if offset is None else day+timedelta(days=offset), handover=True,
        completion="VERIFIED_COMPLETE" if completed else "UNVERIFIED", blockers=[state])
    schedule(d, window)
    assert (d.upcoming_handover_flag, d.overdue_flag, d.days_remaining) == (upcoming, overdue, offset)


@pytest.mark.parametrize("status,offset,hidden", [
    ("GREEN",-1,True), ("GREEN",0,False), ("GREEN",1,False), ("GREEN",None,False),
    ("AMBER",-1,False), ("RED",-1,False)])
def test_contradiction_and_independent_blockers(status, offset, hidden):
    states = [blocker_state(i, "independent", [event(JUNE,bid=i)], LATER) for i in [1,2]]
    d = MilestoneDecision(project_id="Q", milestone_id="Q-east", review_date=LATER, rule_version="test",
        handover=True, effective_due_date=LATER, blockers=states, original_register_status=status,
        register_update=JUNE+timedelta(days=offset) if offset is not None else None,
        coverage_issues=[CoverageIssue(reason="REJECTED_UNRELATED", review_candidate=True)])
    flags = schedule(d, 14)
    assert len(flags) == 2 and d.upcoming_handover_flag and d.hidden_green_contradiction is hidden


def test_historical_lifecycle():
    events = [event(LATER,"RESOLVED",2), event(JUNE), event(None,n=5), event(JUNE,"NO_BLOCKER",6)]
    assert blocker_state(1, "gate", events, JUNE).state == "OPEN"
    assert blocker_state(1, "gate", events, LATER).state == "RESOLVED"
    assert blocker_state(2, "drain", events+[event(JUNE,bid=2)], LATER).state == "OPEN"
    assert blocker_state(1, "gate", events+[event(LATER,n=3)], LATER).state == "CONFLICT"
    after = LATER + timedelta(days=1)
    assert blocker_state(1, "gate", events+[event(after,n=4)], after).active_inspection_date == after
    assert blocker_state(1, "gate", [event(None)], LATER).state == "UNKNOWN"
    assert is_handover(None, "Inspection for handover") is None
    assert is_handover("inspection", "Exit handover") is False


@pytest.mark.parametrize("approved,spent,remaining,overrun,pct", [
    (8,3,5,0,"37.50"), (0,7,-7,7,None), (11,12,-1,1,"109.09"), (None,9,None,None,None),
    (19,None,None,None,None), (9007199254740993,9007199254740994,-1,1,"100.00")])
def test_exact_finances(approved, spent, remaining, overrun, pct):
    a = amounts(approved, spent)
    assert (a.remaining_rupees,a.overrun_rupees,a.utilization_pct) == (remaining,overrun,Decimal(pct) if pct else None)


def test_weighted_financial_coverage():
    def project(name, a, s, coverage):
        return ProjectFinance(project_id=name, snapshot_id=None, source_date=None, coverage=coverage, **amounts(a,s).model_dump())
    result = portfolio_finance([project("A",20,20,"COMPLETE"), project("B",80,20,"COMPLETE"),
                                project("C",None,None,"MISSING"), project("D",None,None,"CONFLICT")])
    assert (result["utilization_pct"], result["totals_scope"], result["missing_projects"],
            result["conflicting_projects"]) == ("40.00","KNOWN_DATA",1,1)


@pytest.mark.parametrize("label,expected", [("Physical progress: 25%",25),("Project physical progress 99%",99),
    ("Physical progress: 105%",None),("Target physical progress 22%",None),("Budget utilization 25%",None),
    ("Physical progress 25% to 30%",None),("Physical progress 24%, physical progress 27%",None)])
def test_progress(label, expected):
    r = SourceRef(**event(JUNE).source.model_dump(),role="REGISTER_STATUS",fields={"description":label})
    result = physical_progress(label, r)
    if expected is None:
        assert result is None
    else:
        assert result.percent == expected and result.citation.quotation == label
        assert result.scope == ("PROJECT" if label.startswith("Project") else "MILESTONE")


@pytest.fixture
def local(database, importer):
    engine, _ = database
    rows = [row(project_id="T1", project_name="Test Project", district="Central", milestone_id="T1-"+str(i),
                milestone="Gate handover", last_updated="2026-06-09", due_date="2026-06-24") for i in [1,2]]
    assert importer.import_bytes(contents(*rows), "independent.csv").status == "SUCCEEDED"
    with Session(engine) as session, session.begin():
        for record in session.scalars(select(SourceEvidence)):
            attempt(session, record, [])
    return engine, RiskService(engine)


def test_offline_persistence_history_sibling_and_retry(local, monkeypatch):
    engine, service = local
    monkeypatch.setattr(socket.socket, "connect", lambda *args: pytest.fail("unexpected network access"))
    one(engine, "gate", GATE, JUNE)
    ReconciliationService(engine).reconcile_all()
    args = dict(review_date=JUNE)
    preview = service.evaluate(**args)
    assert preview["summary"]["decision_counts"] == {"CONFIRMED_RISK":1,"NO_CONFIRMED_RISK":1}
    assert preview["summary"]["financial_totals"]["approved_rupees"] == 1012500
    hidden, finance = preview["alerts"]
    assert hidden["classification"] == "HIDDEN_HANDOVER_RISK" and finance["classification"] == "FINANCIAL_ANOMALY"
    d = preview["decisions"][0]
    assert {(r["filename"],r["ordinal"]) for r in d["citations"]} == {("gate.pdf",1),("independent.csv",1)}
    assert any(r["quotation"] == GATE for r in d["citations"]) and d["suggested_next_actions"]
    with monkeypatch.context() as patch:
        def fail(*args):
            raise RuntimeError("audit unavailable")
        patch.setattr(AuditRepository, "record", fail)
        with pytest.raises(RuntimeError):
            service.evaluate(**args, persist=True)
    with Session(engine) as session:
        for model in [MonitoringEvaluation,RiskAlert]:
            assert session.scalar(select(func.count()).select_from(model)) == 0
    assert service.evaluate(**args, persist=True)["persistence"]["alerts_created"] == 2
    replay = service.evaluate(**args, persist=True)["persistence"]
    assert (replay["alerts_reused"], replay["evaluations_written"], replay["audit_events"]) == (2,0,0)
    one(engine, "clear", CLEAR, LATER, "RESOLVED")
    scope = dict(review_date=LATER, milestone_id="T1-1")
    assert service.evaluate(**scope)["decisions"][0]["evidence_coverage_status"] == "PENDING"
    ReconciliationService(engine).reconcile_all()
    assert not service.evaluate(**scope, persist=True)["decisions"][0]["upcoming_handover_flag"]
    assert service.evaluate(**args)["decisions"][0]["upcoming_handover_flag"]
    assert len(service.evaluation_history("milestone/T1-1",JUNE)) == 1
    page(engine,"pending","Unprocessed evidence",JUNE,state="FAILED")
    assert not any(a["classification"] == "HIDDEN_HANDOVER_RISK" for a in service.list_alerts(JUNE))
    assert service.evaluate(**args, milestone_id="T1-1", persist=True)["persistence"]["alerts_closed"] == 1
    assert len(service.evaluation_history("milestone/T1-1",JUNE)) == 2
    with Session(engine) as session:
        assert session.scalar(select(RiskAlert.state).filter_by(classification="FINANCIAL_ANOMALY")) == "ACTIVE"

@pytest.mark.parametrize("text,verified", [
    ("Gate handover (revised deadline: 2026-06-21. Completed on 2026-06-11.)", True),
    ("Gate handover (rescheduled. Proposed revised deadline: 2026-06-21. Not completed on 2026-06-11.)", False),
])
def test_sourced_revision_and_completion(local, text, verified):
    from app.schemas.persistence import MilestoneSnapshotCreate
    from test_persistence import Records
    engine, service = local
    with Session(engine) as session, session.begin():
        fixture = Records(session)
        doc = fixture.document("changed-register")
        imp = fixture.import_register(doc)
        source = fixture.source(doc,fixture.first,1,LATER,row_values={"milestone":text})
        fixture.milestones.store_snapshot(MilestoneSnapshotCreate(milestone_id=fixture.first.id,
            source_evidence_id=source.id, import_id=imp.id, source_effective_date=LATER, original_description=text,
            planned_due_date=JUNE, revised_deadline=date(2026,6,21), revision_evidence_id=source.id,
            completed_on=date(2026,6,11), completion_evidence_id=source.id))
        attempt(session,source,[])
    d = service.evaluate(review_date=LATER,milestone_id="T1-1")["decisions"][0]
    assert (d["completion"] == "VERIFIED_COMPLETE") is verified
    assert d["planned_due_date"] == JUNE.isoformat()
    assert d["revised_due_date"] == ("2026-06-21" if verified else None)
    if not verified:
        assert d["missing_information"] and d["evidence_coverage_status"] == "PENDING"


def test_financial_and_register_conflict(local):
    from app.repositories.register import FinancialRepository
    from app.schemas.persistence import FinancialSnapshotCreate
    from test_persistence import Records
    engine, service = local
    with Session(engine) as session, session.begin():
        fixture = Records(session)
        for i in [1,2]:
            snap = fixture.snapshot(f"changed-{i}", effective=LATER, planned_due_date=date(2026,6,20+i))
            FinancialRepository(session).store_snapshot(FinancialSnapshotCreate(project_id=fixture.project.id,
                import_id=snap.import_id, source_effective_date=LATER, approved_rupees=100, spent_rupees=i,
                evidence_ids=(snap.source_evidence_id,)))
    result = service.evaluate(review_date=LATER,project_id="T1")
    assert result["summary"]["financial_totals"]["conflicting_projects"] == 1
    assert result["projects"][0]["spent_rupees"] is None
    assert result["decisions"][0]["decision_status"] == "INSUFFICIENT_EVIDENCE"
    assert not result["decisions"][0]["upcoming_handover_flag"]
    assert service.financial_summary(JUNE)["totals"]["valid_projects"] == 1


def test_context_and_superseded_attempt(local):
    engine, service = local
    one(engine,"opened",GATE,JUNE)
    page(engine,"passive","No handover blocker was found.",LATER,
         [("NO_BLOCKER","T1-1","No handover blocker was found.")],rejected=[
             dict(reason="INTERPRETATION_REVIEW",candidate={"milestone":"T1-1","classification":"OPEN"})])
    reconciliation = ReconciliationService(engine)
    reconciliation.reconcile_all()
    assert service.evaluate(review_date=LATER)["decisions"][0]["upcoming_handover_flag"]
    with Session(engine) as session, session.begin():
        source = session.scalar(select(SourceEvidence).filter_by(page_text=GATE))
        attempt(session,source,[])
    result = service.evaluate(review_date=LATER)
    assert result["summary"]["review_candidates"] == 1 and result["summary"]["upcoming_milestones"] == 0
    assert result["decisions"][0]["decision_status"] == "INSUFFICIENT_EVIDENCE"




def test_v2_final_deliverables_and_qualifiers():
    from app.services.risk_engine import is_handover
    for name in ("Signage, access audit and handover", "Delivery and acceptance"):
        assert is_handover(None, name) is True
        for prefix in ("not", "non", "pre", "post", "possible", "potential", "before", "after",
                       "prepare", "preparation", "inspection for"):
            assert is_handover(None, f"{prefix} {name}") is None
