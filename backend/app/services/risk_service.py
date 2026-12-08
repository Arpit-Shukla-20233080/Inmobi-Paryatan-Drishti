"""Transactional, deterministic Risk Radar evaluation over local SQLite."""
from collections import Counter
from datetime import date
from decimal import Decimal
from time import perf_counter
import json
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.records import (EvidenceAssociation, Milestone, MilestoneSnapshot, MonitoringEvaluation,
                               Project, RiskAlert, SourceEvidence)
from app.repositories.evidence import HistoricalConflict
from app.repositories.monitoring import RiskRepository
from app.repositories.register import FinancialRepository, MilestoneRepository
from app.repositories.reports import AuditRepository
from app.schemas.persistence import AuditEventCreate, RiskAlertCreate
from app.schemas.risk_contracts import PhysicalProgress, CoverageIssue, MilestoneDecision, ProjectFinance
from app.services.financial_analytics import amounts, physical_progress, portfolio_finance
from app.services.risk_engine import is_handover, schedule
from app.services.risk_inputs import citation, load_inputs

RULE = "radar-1"


def elapsed(start):
    return round((perf_counter()-start)*1000, 3)


def source_citation(session, milestone, day, source, role):
    return citation(session, source.evidence_id, milestone.project_id, milestone.id, day, role,
                    quote=source.quotation, field=source.source_field, start=source.start)


def dated_fact(session, milestone, day, eid, value, role):
    """Verify a stored revision/completion assertion using scoped, explicitly labelled source text."""
    ref = citation(session, eid, milestone.project_id, milestone.id, day, role)
    if ref.effective_date is None:
        return None
    row = session.get(SourceEvidence, eid)
    fields = row.row_values or {None: row.page_text}
    label = (r"(?:revised|new|extended)\s+(?:handover\s+)?(?:deadline|date)|(?:deadline|handover date)\s+(?:was\s+)?(?:revised|extended)"
             if role == "DEADLINE" else r"(?:completed|completion date|handed over)")
    for field, text in fields.items():
        explicit_field = re.fullmatch(label, (field or "").replace("_", " "), re.I)
        match = re.search(r"(?:" + label + r")\s*(?:on|to|is|:|=)?\s*" + value.isoformat() + r"\b", text, re.I)
        if explicit_field and text.strip() == value.isoformat():
            match = re.search(value.isoformat(), text)
        if not match:
            continue
        clause = re.split(r"[.!?;\n]", text[:match.start()])[-1]
        if re.search(r"\b(?:not|never|if|unless|proposed|target|expected|possible|may|could|unconfirmed)\b", clause, re.I):
            continue
        if row.page_text:
            refs = session.scalars(select(Milestone.external_id).join(EvidenceAssociation,
                EvidenceAssociation.milestone_id == Milestone.id).filter(EvidenceAssociation.evidence_id == eid,
                EvidenceAssociation.status == "VERIFIED")).all()
            if len(refs) > 1:
                line = text[text.rfind("\n", 0, match.start())+1:match.start()]
                if not re.match(re.escape(milestone.external_id) + r"\s*[:/]", line.strip()):
                    continue
        return ref.model_copy(update={"source_field": field, "start": match.start(), "quotation": match[0]})
    return None


def alert(project, day, version, kind, explanation, action, owner, refs, *, milestone=None, snapshot=None, blocker=None,
          deadline=None, days=None):
    links = {(ref.evidence_id, ref.role): dict(evidence_id=ref.evidence_id, role=ref.role, excerpt=ref.quotation or None)
             for ref in refs}
    return RiskAlertCreate(project_id=project, milestone_id=milestone, register_snapshot_id=snapshot,
        blocker_id=blocker, review_date=day, rule_version=version, classification=kind, explanation=explanation,
        follow_up=action, owner_role=owner, deadline=deadline, days_remaining=days, evidence=list(links.values()))


def evaluate_milestone(session, m, day, window, version, inputs):
    d = MilestoneDecision(project_id=m.project.external_id, milestone_id=m.external_id, review_date=day,
        rule_version=version, coverage_issues=inputs.issues[m.id], blockers=inputs.states[m.id])
    try:
        snapshot = MilestoneRepository(session).as_of(m.id, day)
    except HistoricalConflict:
        snapshot = None
        d.coverage_issues.append(CoverageIssue(reason="CONFLICTING_REGISTER"))
    if snapshot is None and not d.coverage_issues:
        d.coverage_issues.append(CoverageIssue(reason="MISSING_REGISTER"))
    register_refs = []
    if snapshot:
        r = citation(session, snapshot.source_evidence_id, m.project_id, m.id, day, "REGISTER_STATUS", import_id=snapshot.import_id)
        d.register_update = r.effective_date
        d.register_snapshot_id = snapshot.id
        d.original_register_status = snapshot.register_status
        d.milestone_name = snapshot.original_description
        d.handover = is_handover(snapshot.milestone_type, d.milestone_name)
        d.responsible_owner_role = snapshot.owner_role
        d.planned_due_date = d.effective_due_date = snapshot.planned_due_date
        d.physical_progress = physical_progress(d.milestone_name, r)
        register_refs = [r, r.model_copy(update={"role": "DEADLINE"})]
        if snapshot.approved_rupees is not None:
            if r.fields.get("evidence_verified") == "0":
                d.coverage_issues.append(CoverageIssue(reason="UNVERIFIED_REGISTER_EVIDENCE",
                                                       evidence_id=r.evidence_id, pending=True))
            raw = r.fields.get("physical_progress_pct", "")
            if re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]+)?", raw):
                percent = Decimal(raw)
                if percent <= 100:
                    progress_ref = citation(session, r.evidence_id, m.project_id, m.id, day, "SUPPORTING_CONTEXT",
                                            quote=raw, field="physical_progress_pct", start=0)
                    d.physical_progress = PhysicalProgress(percent=percent, scope="MILESTONE", citation=progress_ref)
                    register_refs.append(progress_ref)
                    if percent == 100 and r.fields.get("handover_status") == "Completed" and r.fields.get("evidence_verified") == "1":
                        d.completion = "VERIFIED_COMPLETE"
                        for field in ("handover_status", "evidence_verified"):
                            register_refs.append(citation(session, r.evidence_id, m.project_id, m.id, day,
                                "SUPPORTING_CONTEXT", field=field, quote=r.fields[field], start=0))
            if d.handover is None and d.milestone_name and r.fields.get("handover_status") in {"Completed", "Pending"}:
                # A V2 register row names its deliverable explicitly.
                d.handover = False
        revisions = []
        if snapshot.revised_deadline:
            rev = dated_fact(session, m, day, snapshot.revision_evidence_id, snapshot.revised_deadline, "DEADLINE")
            if rev:
                revisions.append((rev.effective_date, snapshot.revised_deadline, rev))
            else:
                d.coverage_issues.append(CoverageIssue(reason="UNSUPPORTED_REVISION", evidence_id=snapshot.revision_evidence_id))
        for value, source in inputs.revisions[m.id]:
            if source.effective_date < snapshot.source_effective_date:
                continue
            ref = source_citation(session, m, day, source, "DEADLINE")
            revised = date.fromisoformat(value)
            explicit = dated_fact(session, m, day, source.evidence_id, revised, "DEADLINE")
            if explicit and explicit.quotation.casefold() in ref.quotation.casefold():
                revisions.append((ref.effective_date, revised, ref))
        if revisions:
            newest = max(when for when, _, _ in revisions)
            choices = {value for when, value, _ in revisions if when == newest}
            register_refs.extend(ref for when, _, ref in revisions if when == newest)
            if len(choices) == 1:
                d.revised_due_date = d.effective_due_date = choices.pop()
            else:
                d.effective_due_date = None
                d.coverage_issues.append(CoverageIssue(reason="CONFLICTING_REVISIONS"))
        if snapshot.completed_on:
            completed = dated_fact(session, m, day, snapshot.completion_evidence_id, snapshot.completed_on, "SUPPORTING_CONTEXT")
            if completed:
                d.completion = "VERIFIED_COMPLETE"
                register_refs.append(completed)
            else:
                d.coverage_issues.append(CoverageIssue(reason="UNSUPPORTED_COMPLETION", pending=True))
        elif re.search(r"\b(?:verified incomplete|completion status:\s*incomplete)\b", d.milestone_name, re.I):
            d.completion = "VERIFIED_INCOMPLETE"
        if not d.revised_due_date and re.search(r"\breschedul|\brevised (?:date|deadline)", d.milestone_name, re.I):
            d.missing_information.append("A schedule change is mentioned without a verified revised date.")
            d.coverage_issues.append(CoverageIssue(reason="REVISED_DATE_UNKNOWN", evidence_id=r.evidence_id))
    if d.handover is None or d.effective_due_date is None:
        d.coverage_issues.append(CoverageIssue(reason="UNKNOWN_DEADLINE" if not d.effective_due_date else "UNKNOWN_MILESTONE_TYPE"))
    d.citations.extend(register_refs)
    flags = schedule(d, window)
    alerts = []
    if snapshot and None not in (snapshot.approved_rupees, snapshot.spent_rupees) and snapshot.spent_rupees > snapshot.approved_rupees:
        money_ref = r.model_copy(update={"role": "FINANCIAL_VALUE"})
        d.citations.append(money_ref)
        d.applicable_rule_ids.append("R4")
        reason = (f"{m.external_id} expenditure of {snapshot.spent_rupees} rupees exceeds its approved "
                  f"allocation of {snapshot.approved_rupees} rupees.")
        d.reasons.append(reason)
        alerts.append(alert(m.project_id, day, version, "FINANCIAL_ANOMALY", reason,
            "Verify expenditure against the milestone allocation.", d.responsible_owner_role, [money_ref],
            milestone=m.id, snapshot=snapshot.id))
    for blocker in d.blockers:
        evidence = []
        for observation in blocker.observations:
            role = "BLOCKER_OPEN" if observation.classification == "OPEN" else "BLOCKER_RESOLUTION"
            evidence.append(source_citation(session, m, day, observation.source, role))
            for source in observation.supporting_sources:
                ref = source_citation(session, m, day, source, "SUPPORTING_CONTEXT")
                if ref not in evidence:
                    evidence.append(ref)
        d.citations.extend(evidence)
        kind = flags.get(blocker.blocker_id)
        if not kind:
            d.reasons.append(f"{blocker.issue}: {blocker.state} as of {day}.")
            if blocker.state == "OPEN" and d.days_remaining is not None and d.days_remaining > window:
                d.reasons.append(f"The deadline is {d.days_remaining} days away, outside the {window}-day window.")
            continue
        reason = (f"{m.external_id} is due {d.effective_due_date} ({d.days_remaining} days). "
                  f"The {d.register_update or 'undated'} register is {d.original_register_status}. "
                  f"The verified {blocker.issue} blocker is open.")
        if kind == "HIDDEN_HANDOVER_RISK":
            reason += f" Inspection evidence dated {blocker.active_inspection_date} is newer than the GREEN register update."
        d.reasons.append(reason)
        alerts.append(alert(m.project_id, day, version, kind, reason, " ".join(d.suggested_next_actions),
            d.responsible_owner_role, register_refs + evidence, milestone=m.id, snapshot=snapshot.id,
            blocker=blocker.blocker_id, deadline=d.effective_due_date, days=d.days_remaining))
    if d.overdue_flag:
        reason = f"{m.external_id} was due {d.effective_due_date}. Completion status is {d.completion}."
        d.reasons.append(reason)
        alerts.append(alert(m.project_id, day, version, "OVERDUE_MILESTONE", reason,
            "Request a completion update.", d.responsible_owner_role, register_refs, milestone=m.id,
            snapshot=snapshot.id, deadline=d.effective_due_date, days=d.days_remaining))
    if d.coverage_issues:
        reason = "Evidence requires review: " + ", ".join(sorted({i.reason for i in d.coverage_issues})) + "."
        refs = list(register_refs[:1])
        for issue in d.coverage_issues:
            if issue.evidence_id:
                try:
                    ref = citation(session, issue.evidence_id, m.project_id, m.id, day, "SUPPORTING_CONTEXT")
                except ValueError:
                    continue
                if ref not in refs:
                    refs.append(ref)
                    d.citations.append(ref)
        d.reasons.append(reason)
        if refs:
            alerts.append(alert(m.project_id, day, version, "UNVERIFIED_EVIDENCE", reason, "Review source evidence.",
                                d.responsible_owner_role, refs, milestone=m.id, snapshot=d.register_snapshot_id))
    if not d.reasons:
        d.reasons.append("No confirmed upcoming handover or overdue condition on the applicable evidence.")
    return d, alerts


def evaluate_finance(session, project, day, decisions, *, has_allocations=None):
    coverage = "MISSING"
    try:
        row = FinancialRepository(session).as_of(project.id, day)
    except HistoricalConflict:
        row, coverage = None, "CONFLICT"
    refs = []
    if row:
        refs = [citation(session, link.evidence_id, project.id, None, day, "FINANCIAL_VALUE", import_id=row.import_id)
                for link in sorted(row.evidence_links, key=lambda link: link.evidence_id)]
        if refs and all(r.effective_date is not None for r in refs) and None not in (row.approved_rupees, row.spent_rupees):
            coverage = "COMPLETE"
    approved = row.approved_rupees if row else None
    spent = row.spent_rupees if row else None
    source_date = row.source_effective_date if row else None
    if has_allocations is None:
        has_allocations = session.scalar(select(MilestoneSnapshot.id).join(Milestone)
            .where(Milestone.project_id==project.id,MilestoneSnapshot.source_effective_date<=day,
                   MilestoneSnapshot.approved_rupees.is_not(None)).limit(1))
    if has_allocations and coverage != "CONFLICT":
        repo = MilestoneRepository(session)
        try:
            snapshots = [repo.as_of(m.id, day) for m in repo.for_project(project.id)]
        except HistoricalConflict:
            snapshots, coverage = [], "CONFLICT"
            approved = spent = None
        allocations = [s for s in snapshots if s and s.approved_rupees is not None]
        if allocations:
            allocation_date = max(s.source_effective_date for s in allocations)
            allocation_refs = [citation(session, s.source_evidence_id, project.id, s.milestone_id, day,
                "FINANCIAL_VALUE", import_id=s.import_id) for s in allocations]
            allocation_approved = sum(s.approved_rupees for s in allocations) if len(allocations)==len(snapshots) else None
            allocation_spent = (sum(s.spent_rupees for s in allocations) if allocation_approved is not None
                                and all(s.spent_rupees is not None for s in allocations) else None)
            if not row or allocation_date > source_date:
                approved, spent, source_date, refs = allocation_approved, allocation_spent, allocation_date, allocation_refs
                coverage = "COMPLETE" if None not in (approved, spent) else "MISSING"
                row = None
            elif source_date==allocation_date and allocation_spent is not None and (
                    approved,spent)!=(allocation_approved,allocation_spent):
                approved = spent = None
                coverage = "CONFLICT"
                refs.extend(allocation_refs)
    roles = {d.responsible_owner_role for d in decisions if d.responsible_owner_role}
    progress = [d.physical_progress for d in decisions if d.physical_progress]
    result = ProjectFinance(project_id=project.external_id, snapshot_id=row.id if row else None,
        source_date=source_date, coverage=coverage, citations=refs,
        physical_progress=progress, responsible_owner_role=next(iter(roles)) if len(roles)==1 else None,
        **amounts(approved, spent).model_dump())
    compatible = {p.percent for p in progress if p.scope=="PROJECT" and p.citation.effective_date == result.source_date}
    if coverage == "COMPLETE" and len(compatible)==1 and result.utilization_pct is not None:
        result.spend_minus_progress_points = result.utilization_pct - compatible.pop()
    return result

def persist_results(session, day, version, projects, milestones, include_finance, archives, alerts):
    selected = RiskAlert.milestone_id.in_([m.id for m in milestones])
    if include_finance:
        selected |= RiskAlert.milestone_id.is_(None) & RiskAlert.project_id.in_([p.id for p in projects])
    previous = {a.id: a for a in session.scalars(select(RiskAlert).where(selected).filter_by(
        review_date=day, rule_version=version, state="ACTIVE"))}
    stats = dict(alerts_created=0, alerts_reused=0, alerts_closed=0, evaluations_written=0, audit_events=0)
    repo = RiskRepository(session)
    retained = set()
    for item in alerts:
        stored = repo.store(item)
        retained.add(stored.id)
        stats["alerts_reused" if stored.id in previous else "alerts_created"] += 1
    for aid in previous.keys() - retained:
        if previous[aid].state == "ACTIVE":
            previous[aid].state = "CLOSED"
            stats["alerts_closed"] += 1
    for scope, result in archives.items():
        last = session.scalar(select(MonitoringEvaluation).filter_by(scope=scope, review_date=day,
            rule_version=version).order_by(MonitoringEvaluation.id.desc()).limit(1))
        if last is None or last.result != result:
            session.add(MonitoringEvaluation(scope=scope, review_date=day, rule_version=version, result=result))
            stats["evaluations_written"] += 1
    writes = stats["alerts_created"] + stats["alerts_closed"] + stats["evaluations_written"]
    if writes:
        AuditRepository(session).record(AuditEventCreate(event_type="RISK_EVALUATION", entity_type="monitoring",
            entity_identifier=f"{day}/{version}", outcome="SUCCEEDED", details={"count": writes}))
        stats["audit_events"] = 1
    return stats


def monitoring_summary(decisions, finances):
    candidates = {(i.attempt_id, i.evidence_id, i.reason, json.dumps(i.candidate, sort_keys=True))
                  for d in decisions for i in d.coverage_issues if i.review_candidate}
    return dict(total_projects=len(finances), total_milestones=len(decisions),
        evaluated_milestones=sum(d.register_snapshot_id is not None for d in decisions),
        unevaluated_milestones=sum(d.register_snapshot_id is None for d in decisions),
        decision_counts=dict(Counter(d.decision_status for d in decisions)),
        coverage_counts=dict(Counter(d.evidence_coverage_status for d in decisions)),
        upcoming_milestones=sum(d.upcoming_handover_flag for d in decisions),
        hidden_green_milestones=sum(d.hidden_green_contradiction for d in decisions),
        other_upcoming_milestones=sum(d.upcoming_handover_flag and not d.hidden_green_contradiction for d in decisions),
        qualifying_open_blockers=sum(len(d.effective_open_blocker_ids) for d in decisions if d.upcoming_handover_flag),
        open_blockers=sum(len(d.effective_open_blocker_ids) for d in decisions),
        resolved_blockers=sum(len(d.resolved_blocker_ids) for d in decisions),
        overdue_milestones=sum(d.overdue_flag for d in decisions),
        financial_anomalies=sum(f.coverage == "COMPLETE" and bool(f.overrun_rupees) for f in finances),
        review_candidates=len(candidates), financial_totals=portfolio_finance(finances))


class RiskService:
    def __init__(self, engine, settings=None):
        self.engine = engine
        self.writer = engine.execution_options(sqlite_begin_immediate=True)
        self.settings = settings or Settings()

    def evaluate(self, *, review_date=None, window_days=None, project_id=None, milestone_id=None, persist=False):
        """External identifiers select the scope. Read-only unless persistence is explicitly requested."""
        day = self.settings.review_date if review_date is None else review_date
        window = self.settings.risk_window_days if window_days is None else window_days
        with Session(self.writer if persist else self.engine) as session, session.begin():
            return self.evaluate_in_session(session, day, window, project_id=project_id,
                                            milestone_id=milestone_id, persist=persist)

    def evaluate_in_session(self, session, day, window, *, project_id=None, milestone_id=None,
                            project_ids=None, persist=False):
        """Assemble decisions inside a caller-owned database snapshot."""
        if type(day) is not date or type(window) is not int or window < 0:
            raise ValueError("INVALID_REVIEW_CONTEXT")
        version = f"{RULE}/w{window}"
        start = perf_counter()
        pq = select(Project).order_by(Project.external_id)
        if project_id is not None:
            pq = pq.filter_by(external_id=project_id)
        if project_ids is not None:
            pq = pq.where(Project.id.in_(project_ids))
        projects = list(session.scalars(pq))
        if project_id is not None and not projects:
            raise ValueError("UNKNOWN_PROJECT")
        mq = select(Milestone).where(Milestone.project_id.in_([p.id for p in projects])).order_by(Milestone.external_id)
        if milestone_id is not None:
            mq = mq.filter_by(external_id=milestone_id)
        milestones = list(session.scalars(mq))
        if milestone_id is not None:
            if not milestones:
                raise ValueError("UNKNOWN_MILESTONE_IN_SCOPE")
            projects = [milestones[0].project]
        timer = perf_counter()
        inputs = load_inputs(session, milestones, day)
        lifecycle_ms = elapsed(timer)
        decisions, alerts, archives = [], [], {}
        for m in milestones:
            decision, generated = evaluate_milestone(session, m, day, window, version, inputs)
            decisions.append(decision)
            alerts.extend(generated)
            archives[f"milestone/{m.external_id}"] = dict(decision=decision.model_dump(mode="json"),
                applicable_extraction_attempt_ids=sorted(inputs.versions[m.id]),
                applicable_reconciliation_ids=sorted(inputs.reconciliation_ids[m.id]))
        timer = perf_counter()
        finances = []
        allocated_projects = set(session.scalars(select(Milestone.project_id).join(MilestoneSnapshot)
            .where(Milestone.project_id.in_([p.id for p in projects]), MilestoneSnapshot.source_effective_date <= day,
                   MilestoneSnapshot.approved_rupees.is_not(None)).distinct()))
        by_project = {}
        for decision in decisions:
            by_project.setdefault(decision.project_id, []).append(decision)
        for p in projects:
            financial = evaluate_finance(session, p, day, by_project.get(p.external_id, []),
                                         has_allocations=p.id in allocated_projects)
            finances.append(financial)
            if milestone_id is not None:
                continue
            archives[f"project/{p.external_id}"] = financial.model_dump(mode="json")
            if financial.coverage == "COMPLETE" and financial.overrun_rupees:
                pct = (f"{financial.utilization_pct}%" if financial.utilization_pct is not None else "undefined")
                reason = (f"{p.external_id} expenditure of {financial.spent_rupees} rupees exceeds the approved "
                          f"{financial.approved_rupees} rupees by {financial.overrun_rupees} rupees. Utilization is {pct}.")
                alerts.append(alert(p.id, day, version, "FINANCIAL_ANOMALY", reason,
                    "Verify expenditure against the approved budget.", financial.responsible_owner_role, financial.citations))
        summary = monitoring_summary(decisions, finances)
        financial_ms = elapsed(timer)
        evaluation_ms = elapsed(start)
        result = dict(status="SUCCEEDED", review_date=day.isoformat(), rule_version=version, dry_run=not persist,
            summary=summary, decisions=[d.model_dump(mode="json") for d in decisions],
            projects=[f.model_dump(mode="json") for f in finances], alerts=[a.model_dump(mode="json") for a in alerts])
        timer = perf_counter()
        result["persistence"] = (persist_results(session, day, version, projects, milestones, milestone_id is None,
                                                 archives, alerts) if persist else {})
        result["timings_ms"] = dict(lifecycle=lifecycle_ms, financial=financial_ms, evaluation=evaluation_ms,
            persistence=elapsed(timer) if persist else 0, total=elapsed(start))
        return result

    def list_alerts(self, review_date, *, project_id=None, milestone_id=None, window_days=None):
        return self.evaluate(review_date=review_date, project_id=project_id, milestone_id=milestone_id,
                             window_days=window_days)["alerts"]

    def financial_summary(self, review_date, project_id=None):
        result = self.evaluate(review_date=review_date, project_id=project_id)
        return dict(projects=result["projects"], totals=result["summary"]["financial_totals"])

    def evaluation_history(self, scope, review_date, window_days=None):
        window = self.settings.risk_window_days if window_days is None else window_days
        with Session(self.engine) as session:
            rows = session.scalars(select(MonitoringEvaluation).filter_by(scope=scope, review_date=review_date,
                rule_version=f"{RULE}/w{window}").order_by(MonitoringEvaluation.id))
            return [dict(id=row.id, recorded_at=row.recorded_at.isoformat(), result=row.result) for row in rows]


