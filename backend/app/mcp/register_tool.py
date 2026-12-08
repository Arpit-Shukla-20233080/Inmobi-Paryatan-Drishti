"""Read-only register operations backed by the Phase 09 and 10 services."""
from collections import defaultdict
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.mcp.contracts import (
    Failure, MilestoneInfo, ProjectInfo, RegisterData, RegisterOperation as Op, RegisterResult, RiskInfo, ToolError,
)
from app.mcp.read_support import bounded_page, citation, linked_citation, resolve_scope
from app.models.records import Milestone, Project, SourceEvidence
from app.repositories.evidence import SourceRepository
from app.services.blocker_reconciliation import ReconciliationService
from app.services.risk_service import RiskService


def project_info(project, count):
    return ProjectInfo(project_id=project.external_id, name=project.name, district=project.district, milestone_count=count)


def milestone_info(decision):
    return MilestoneInfo.model_validate({name: decision[name] for name in MilestoneInfo.model_fields})


def decision_match(decision, args):
    return ((args.decision_status is None or decision["decision_status"] == args.decision_status)
            and (args.register_status is None or decision["original_register_status"] == args.register_status))


def register_evidence(session, args, day, project, milestone):
    row = (session.get(SourceEvidence, args.evidence_id) if args.evidence_id else
           SourceRepository(session).csv_row(args.document_id, args.register_row))
    if not row or row.evidence_type != "CSV_ROW":
        raise Failure(ToolError.EVIDENCE_NOT_FOUND)
    ref = citation(session, row, version=args.document_version)
    if ref.source_effective_date is None or ref.source_effective_date > day:
        raise Failure(ToolError.NO_ELIGIBLE_EVIDENCE)
    if ((project and ref.project_id != project.external_id)
            or (milestone and milestone.external_id not in ref.applicable_milestone_ids)):
        raise Failure(ToolError.SCOPE_CONFLICT)
    return ref


def review_items(decisions):
    records = {}
    for decision in decisions:
        for issue in decision["coverage_issues"]:
            identity = (issue["evidence_id"], issue["attempt_id"], issue["reason"],
                        json.dumps(issue["candidate"], sort_keys=True))
            if identity not in records:
                records[identity] = {k: issue[k] for k in ("evidence_id", "attempt_id", "reason", "candidate", "pending")}
                records[identity]["milestone_ids"] = []
            records[identity]["milestone_ids"].append(decision["milestone_id"])
    return list(records.values())


def register_query(engine, settings, args, result: RegisterResult):
    day, op, window = result.review_date, args.operation, result.risk_window_days
    with Session(engine) as session:
        project, milestone = resolve_scope(session, args)
        result.applied_scope = args.model_dump(mode="json", exclude_unset=True, exclude={"operation", "review_date"})
        if project:
            result.applied_scope["project_id"] = project.external_id
        if op == Op.EVIDENCE:
            result.citations = [register_evidence(session, args, day, project, milestone)]
            result.freshness_status, result.result_count = "SOURCE_LOOKUP", 1
            return result
        if op == Op.HISTORY:
            history = ReconciliationService(engine, review_date=day).get_blocker_history(args.blocker_id, as_of=day)
            if history is None:
                raise Failure(ToolError.BLOCKER_NOT_FOUND)
            if ((project and history.project_id != project.external_id)
                    or (milestone and history.milestone_id != milestone.external_id)):
                raise Failure(ToolError.SCOPE_CONFLICT)
            result.data = RegisterData(history=history)
            refs = [source for d in history.observations for source in [d.source, *d.supporting_sources]]
            result.citations = [linked_citation(session, ref.model_dump(mode="json")) for ref in refs]
            result.freshness_status = "PENDING" if history.pending_reconciliation_ids else "SOURCE_LOOKUP"
            result.result_count = len(history.observations)
            if not result.result_count:
                result.status = "EMPTY"
            return result

        preview = RiskService(engine, settings).evaluate(review_date=day, window_days=window,
            project_id=project.external_id if project else None, milestone_id=milestone.external_id if milestone else None)
        summary, decisions = preview["summary"], preview["decisions"]
        result.evidence_coverage = summary["coverage_counts"]
        result.freshness_status = "PENDING" if result.evidence_coverage.get("PENDING") else "READ_ONLY_PREVIEW"
        if result.evidence_coverage.get("NEEDS_REVIEW"):
            result.warnings.append("EVIDENCE_REQUIRES_REVIEW")
        if op == Op.PORTFOLIO:
            result.data, result.result_count = RegisterData(summary=summary), 1
            return result
        if op in {Op.MILESTONE, Op.DECISION}:
            decision = decisions[0]
            result.data = RegisterData(decision={**decision, "citations": []})
            result.citations = [linked_citation(session, ref) for ref in decision["citations"]]
            result.missing_information, result.result_count = decision["missing_information"], 1
            return result
        if op == Op.FINANCIAL:
            def assign(page):
                result.data = RegisterData(financial_totals=summary["financial_totals"], financials=[
                    {**record, "citations": []} for record in page])
                result.citations = [linked_citation(session, ref) for record in page for ref in record["citations"]]
            return bounded_page(result, preview["projects"], args, settings, assign)
        if op == Op.REVIEWS:
            def assign(page):
                result.data = RegisterData(reviews=page)
            return bounded_page(result, review_items(decisions), args, settings, assign)
        if op == Op.RISKS:
            return list_risks(session, settings, args, result, preview)

        if op == Op.PROJECT:
            def assign(page):
                result.data = RegisterData(projects=[project_info(project, len(decisions))],
                                           milestones=[milestone_info(d) for d in page])
            return bounded_page(result, decisions, args, settings, assign)

        by_project = defaultdict(list)
        for decision in decisions:
            by_project[decision["project_id"]].append(decision)
        items = [project_info(p, len(by_project[p.external_id]))
                 for p in session.scalars(select(Project).order_by(Project.external_id))
                 if (args.district is None or (p.district or "").casefold() == args.district.casefold())
                 and ((args.decision_status is None and args.register_status is None)
                      or any(decision_match(d, args) for d in by_project[p.external_id]))]

        def assign(page):
            result.data = RegisterData(projects=page)
        return bounded_page(result, items, args, settings, assign)


def list_risks(session, settings, args, result, preview):
    decisions = {d["milestone_id"]: d for d in preview["decisions"]}
    milestone_ids = dict(session.execute(select(Milestone.id, Milestone.external_id)).all())
    projects = {p.id: p for p in session.scalars(select(Project))}
    items = []
    for alert in preview["alerts"]:
        kind = alert["classification"]
        if args.risk_type is not None and args.risk_type != kind:
            continue
        project = projects[alert["project_id"]]
        if args.district is not None and (project.district or "").casefold() != args.district.casefold():
            continue
        decision = decisions.get(milestone_ids.get(alert["milestone_id"]))
        if args.register_status is not None or args.decision_status is not None:
            if decision is None or not decision_match(decision, args):
                continue
        items.append((alert, project, decision))

    def assign(page):
        risks, refs, matched = [], [], {}
        for alert, project, decision in page:
            if decision:
                matched[decision["milestone_id"]] = milestone_info(decision)
            risks.append(RiskInfo(project_id=project.external_id,
                milestone_id=milestone_ids.get(alert["milestone_id"]),
                evidence_ids=sorted({ref["evidence_id"] for ref in alert["evidence"]}),
                **{k: alert[k] for k in RiskInfo.model_fields if k in alert and k not in {"milestone_id", "project_id"}}))
            for link in alert["evidence"]:
                row = session.get(SourceEvidence, link["evidence_id"])
                qualified = [q for q in (decision["citations"] if decision else []) if
                             q["evidence_id"] == row.id and q["role"] == link["role"] and
                             (q["quotation"] or None) == link["excerpt"]]
                ref = linked_citation(session, qualified[0]) if qualified else citation(session, row, role=link["role"])
                if ref not in refs:
                    refs.append(ref)
        result.data = RegisterData(risks=risks, milestones=list(matched.values()))
        result.citations = refs
    return bounded_page(result, items, args, settings, assign)

