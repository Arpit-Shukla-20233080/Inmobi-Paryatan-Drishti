"""Plan and publish source-backed blocker relationships."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.records import Blocker, BlockerReconciliation, Milestone, Project
from app.repositories.monitoring import BlockerRepository
from app.repositories.reports import AuditRepository
from app.schemas.linking_contracts import CanonicalHistory, Decision, ReconciliationReport
from app.schemas.persistence import AuditEventCreate, BlockerCreate
from app.services.evidence_linking import applicable, resolve_milestone, resolve_project
from app.services.issue_matching import component_key, opening_issue, resolution_issue

VERSION = "1"


@dataclass(eq=False)
class Issue:
    project_id: int
    milestone_id: int
    label: str
    blocker_id: int | None
    openings: list = field(default_factory=list)


@dataclass
class Plan:
    decision: Decision
    issue: Issue | None = None
    alternatives: list[Issue] = field(default_factory=list)

    def materialize(self):
        return self.decision.model_copy(update={
            "blocker_id": self.issue.blocker_id if self.issue else None,
            "issue": self.issue.label if self.issue else None,
            "candidate_blocker_ids": sorted({c.blocker_id for c in self.alternatives if c.blocker_id is not None}),
            "candidate_issues": sorted({c.label for c in self.alternatives}),
        })


def scoped_plan(session, observations):
    registry = defaultdict(list)
    for blocker in session.scalars(select(Blocker).order_by(Blocker.id)):
        registry[blocker.project_id, blocker.milestone_id, blocker.description].append(
            Issue(blocker.project_id, blocker.milestone_id, blocker.description, blocker.id))
    open_issues = defaultdict(list)
    plans = {}
    for obs in sorted(observations, key=lambda o: (o.citation.effective_date or date.max, o.event.id)):
        event = obs.event
        decision = Decision(observation_id=event.id, extraction_attempt_id=obs.attempt_id,
                            classification=event.classification, project_id=obs.project, milestone_id=obs.milestone,
                            source=obs.citation, status="NEEDS_REVIEW", reason=obs.reason)
        plan = plans[obs.attempt_id, event.id] = Plan(decision)
        if obs.reason:
            continue
        if event.classification not in {"OPEN", "RESOLVED"}:
            decision.status = "CONTEXT_ONLY"
            decision.method = "SOURCE_CONTEXT"
            continue
        if event.classification != "OPEN":
            continue
        label = opening_issue(obs)
        if not label:
            decision.reason = "ISSUE_NOT_SPECIFIC"
            continue
        scope = (event.project_id, event.milestone_id)
        candidates = registry[*scope, label]
        if len(candidates) > 1:
            plan.alternatives = candidates
            decision.reason = "AMBIGUOUS_BLOCKER_IDENTITY"
            continue
        if not candidates:
            candidates.append(Issue(*scope, label, None))
        issue = candidates[0]
        if not issue.openings:
            open_issues[scope].append(issue)
        issue.openings.append(obs)
        plan.issue = issue
        decision.status = "LINKED"
        decision.method = "EXPLICIT_REFERENCE" if label.startswith("issue id ") else "EXACT_NORMALIZED_ISSUE"

    for obs in observations:
        event = obs.event
        if obs.reason or event.classification != "RESOLVED":
            continue
        plan = plans[obs.attempt_id, event.id]
        label, method, detail = resolution_issue(obs)
        if not method:
            plan.decision.reason = "ISSUE_NOT_SPECIFIC"
            continue
        eligible = {}
        for issue in open_issues[event.project_id, event.milestone_id]:
            openings = [source for source in issue.openings if
                        source.citation.effective_date <= obs.citation.effective_date and
                        (method != "EARLIER_BLOCKER" or source.citation.effective_date < obs.citation.effective_date)]
            if openings:
                eligible[issue] = openings[0]
        if method == "EARLIER_BLOCKER":
            matched = list(eligible)
        elif method == "EXPLICIT_REFERENCE":
            matched = [issue for issue in eligible if issue.label == label]
        else:
            matched = [issue for issue in eligible if issue.label == label or component_key(issue.label) == label]
            if len(matched) == 1 and matched[0].label != label:
                method = "EXACT_COMPONENT"
        if len(matched) != 1:
            plan.alternatives = matched
            plan.decision.reason = "AMBIGUOUS_BLOCKER_IDENTITY" if matched else "NO_MATCHING_OPENING"
            continue
        plan.issue = matched[0]
        opening = eligible[plan.issue]
        plan.decision.status = "LINKED"
        plan.decision.method = method
        plan.decision.supporting_observation_ids = [opening.event.id]
        plan.decision.supporting_extraction_attempt_ids = [opening.attempt_id]
        plan.decision.supporting_sources = [opening.citation] + ([detail] if detail else [])

    same_day = defaultdict(list)
    for plan in plans.values():
        if plan.issue:
            same_day[plan.issue, plan.decision.source.effective_date].append(plan)
    for group in same_day.values():
        if len({plan.decision.classification for plan in group}) > 1:
            for plan in group:
                plan.decision.status = "CONFLICT"
                plan.decision.reason = "SAME_DATE_OPPOSING_TRANSITIONS"
    return list(plans.values())


def latest_decisions(session):
    latest = {}
    for row in session.scalars(select(BlockerReconciliation).filter_by(version=VERSION)
                               .order_by(BlockerReconciliation.id)):
        latest[row.extraction_attempt_id, row.observation_id] = row
    return latest


def decision_matches(existing, decision):
    return existing is not None and existing.details == decision.model_dump(mode="json")


class ReconciliationService:
    def __init__(self, engine, *, review_date=None, project_aliases=None, milestone_aliases=None):
        self.engine = engine
        self.writer = engine.execution_options(sqlite_begin_immediate=True)
        self.review_date = review_date or Settings().review_date
        self.project_aliases = project_aliases
        self.milestone_aliases = milestone_aliases or {}

    def _scope(self, session, project, milestone):
        row = resolve_project(session, project, aliases=self.project_aliases) if project else None
        if milestone and row:
            stage = resolve_milestone(session, row, milestone, aliases=self.milestone_aliases.get(row.external_id))
        else:
            stage = session.scalar(select(Milestone).filter_by(external_id=milestone)) if milestone else None
            if milestone and stage is None:
                raise ValueError("UNKNOWN_MILESTONE")
        return (row.id if row else stage.project_id if stage else None, stage.id if stage else None)

    def reconcile_all(self, *, dry_run=False):
        return self._run(dry_run=dry_run)

    def reconcile_project(self, project, *, dry_run=False):
        return self._run(project=project, dry_run=dry_run)

    def reconcile_milestone(self, milestone, *, project=None, dry_run=False):
        return self._run(project=project, milestone=milestone, dry_run=dry_run)

    def reconcile_observation(self, observation_id, *, dry_run=False):
        return self._run(observation_id=observation_id, dry_run=dry_run)

    def _run(self, *, project=None, milestone=None, observation_id=None, dry_run=False):
        start = perf_counter()
        report = ReconciliationReport(status="SUCCEEDED", version=VERSION, dry_run=dry_run)
        try:
            with Session(self.engine if dry_run else self.writer) as session, session.begin():
                self.reconcile_in_session(session, report, project=project, milestone=milestone,
                                          observation_id=observation_id, dry_run=dry_run)
        except (SQLAlchemyError, RuntimeError):
            report = ReconciliationReport(status="FAILED", version=VERSION, dry_run=dry_run,
                                          reason="PERSISTENCE_FAILED")
        report.elapsed_ms = round((perf_counter() - start) * 1000, 3)
        return report

    def reconcile_in_session(self, session, report, *, project=None, milestone=None, observation_id=None, dry_run=False):
        try:
            project_id, milestone_id = self._scope(session, project, milestone)
        except ValueError as exc:
            report.status, report.reason = "FAILED", str(exc)
            return
        observations, reviews, failures = applicable(session, project_id=project_id, milestone_id=milestone_id)
        if observation_id is not None:
            target = next((o for o in observations if o.event.id == observation_id), None)
            if target is None:
                raise ValueError("OBSERVATION_NOT_APPLICABLE")
            observations = [o for o in observations if
                            (o.event.project_id, o.event.milestone_id) ==
                            (target.event.project_id, target.event.milestone_id)]
            source_ids = {o.citation.evidence_id for o in observations}
            reviews = [r for r in reviews if r.evidence_id in source_ids]
            failures = [r for r in failures if r.evidence_id in source_ids]
        plans = scoped_plan(session, observations)
        prior = latest_decisions(session)
        issues = list(dict.fromkeys(p.issue for p in plans if p.issue))
        new = {issue for issue in issues if issue.blocker_id is None}
        report.observations = len(plans)
        report.blockers_created = len(new)
        report.blockers_reused = len(issues) - len(new)
        report.preserved_review_candidates = len(reviews)
        report.failed_extractions = len(failures)
        report.conflicting_histories = len({p.issue for p in plans if p.decision.status == "CONFLICT"})
        if not dry_run:
            for issue in issues:
                if issue in new:
                    issue.blocker_id = BlockerRepository(session).create(BlockerCreate(
                        project_id=issue.project_id, milestone_id=issue.milestone_id, description=issue.label,
                    )).id
        announced = set()
        for plan in plans:
            decision = plan.materialize()
            saved = prior.get((decision.extraction_attempt_id, decision.observation_id))
            unchanged = decision_matches(saved, decision)
            if plan.issue:
                if decision.classification == "OPEN":
                    report.opening_links += 1
                else:
                    report.resolution_links += 1
            elif decision.status == "CONTEXT_ONLY":
                report.context_only += 1
            else:
                report.unresolved += 1
            if unchanged:
                report.unchanged += 1
                decision.status = "ALREADY_RECONCILED"
            else:
                if saved and saved.blocker_id != decision.blocker_id:
                    report.changed_links += 1
                if not dry_run:
                    self._record(session, decision)
                    report.decisions_written += 1
                if plan.issue in new and plan.issue not in announced and decision.status == "LINKED":
                    decision.status = "CREATED"
                    announced.add(plan.issue)
            report.decisions.append(decision)

    @staticmethod
    def _record(session, decision):
        row = BlockerReconciliation(
            observation_id=decision.observation_id, extraction_attempt_id=decision.extraction_attempt_id,
            blocker_id=decision.blocker_id, version=VERSION, status=decision.status,
            details=decision.model_dump(mode="json"),
        )
        session.add(row)
        session.flush()
        AuditRepository(session).record(AuditEventCreate(event_type="BLOCKER_RECONCILIATION",
            entity_type="blocker_reconciliation", entity_identifier=str(row.id), outcome=decision.status,
            details={"code": decision.reason}))

    def list_unresolved_candidates(self, *, project=None, milestone=None):
        with Session(self.engine) as session:
            project_id, milestone_id = self._scope(session, project, milestone)
            observations, reviews, failures = applicable(session, project_id=project_id, milestone_id=milestone_id)
            return {"extraction_candidates": reviews, "failed_extractions": failures,
                    "reconciliation_candidates": [plan.materialize() for plan in scoped_plan(session, observations)
                                                  if plan.decision.status == "NEEDS_REVIEW"]}

    def get_blocker_history(self, blocker_id, *, as_of=None):
        with Session(self.engine) as session:
            row = session.get(Blocker, blocker_id)
            if row is None:
                return None
            return self._history(session, [row], as_of or self.review_date)[0]

    def list_project_blockers(self, project, *, as_of=None):
        return self._list(project=project, as_of=as_of)

    def list_milestone_blockers(self, milestone, *, project=None, as_of=None):
        return self._list(project=project, milestone=milestone, as_of=as_of)

    def _list(self, *, project=None, milestone=None, as_of=None):
        with Session(self.engine) as session:
            project_id, milestone_id = self._scope(session, project, milestone)
            query = select(Blocker).filter_by(project_id=project_id).order_by(Blocker.id)
            if milestone_id is not None:
                query = query.filter_by(milestone_id=milestone_id)
            rows = list(session.scalars(query))
            return [history for history in self._history(session, rows, as_of or self.review_date)
                    if history.observations or history.pending_reconciliation_ids]

    @staticmethod
    def _history(session, rows, cutoff):
        if not rows:
            return []
        milestone_ids = {row.milestone_id for row in rows}
        observations, _, _ = applicable(session, project_id=rows[0].project_id,
                                         milestone_id=rows[0].milestone_id if len(milestone_ids) == 1 else None)
        decisions = [plan.materialize() for plan in scoped_plan(session, observations)]
        prior = latest_decisions(session)
        published = {(d.extraction_attempt_id, d.observation_id) for d in decisions
                     if decision_matches(prior.get((d.extraction_attempt_id, d.observation_id)), d)}
        histories = []
        for row in rows:
            applied, future, undated, unresolved, pending = [], [], [], [], []
            milestone = session.get(Milestone, row.milestone_id)
            for decision in decisions:
                if decision.milestone_id != milestone.external_id:
                    continue
                if decision.blocker_id == row.id:
                    if decision.source.effective_date > cutoff:
                        future.append(decision.observation_id)
                    elif ((decision.extraction_attempt_id, decision.observation_id) not in published
                          or any(key not in published for key in zip(decision.supporting_extraction_attempt_ids,
                                                                     decision.supporting_observation_ids, strict=True))):
                        pending.append(decision.observation_id)
                    else:
                        applied.append(decision)
                elif not decision.source.effective_date:
                    undated.append(decision.observation_id)
                elif decision.status == "NEEDS_REVIEW" and decision.source.effective_date <= cutoff and (
                        row.id in decision.candidate_blocker_ids or not decision.candidate_blocker_ids):
                    unresolved.append(decision.observation_id)
            histories.append(CanonicalHistory(blocker_id=row.id, project_id=session.get(Project, row.project_id).external_id,
                milestone_id=session.get(Milestone, row.milestone_id).external_id, issue=row.description,
                review_date=cutoff, observations=applied, later_observation_ids=future, undated_observation_ids=undated,
                unresolved_observation_ids=unresolved, pending_reconciliation_ids=pending,
                conflicting_observation_ids=[d.observation_id for d in applied if d.status == "CONFLICT"]))
        return histories

