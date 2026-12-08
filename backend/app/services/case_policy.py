"""The same source-based condition reducer serves filing, publication and scheduled ticks."""

from datetime import date, timedelta
import re
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.operations import Assignment, Case, CaseEvent, Delivery, Officer
from app.models.records import Milestone, Project
from app.services.officer_access import LEVELS, assigned_to_case, geography
from app.services.field_intake import ISSUES
from app.services.risk_service import RiskService

POLICY = "officer-review/1"
MESSAGES = {
    "en": (
        "Review the fields and confirm.",
        "Complete the missing fields.",
        "Confirmed.",
        "Officer review required.",
        "Check this unconfirmed report.",
        "Acknowledged.",
        "Resolved.",
        "Recommendation.",
    ),
    "hi": (
        "विवरण जाँचें और पुष्टि करें।",
        "अधूरे विवरण भरें।",
        "पुष्टि हुई।",
        "अधिकारी की समीक्षा आवश्यक है।",
        "इस अपुष्ट रिपोर्ट की जाँच करें।",
        "प्राप्ति दर्ज हुई।",
        "निस्तारण हुआ।",
        "सुझाव।",
    ),
    "awa": (
        "ब्यौरा जाँचि के पक्का करा।",
        "अधूर ब्यौरा भरा।",
        "रपट पक्की भई।",
        "अफसर रपट जाँचैं।",
        "ई कच्ची रपट जाँचा।",
        "रपट मिलि गइ।",
        "मामला निपट गवा।",
        "सलाह।",
    ),
}
LABEL = {"REVIEW": 3, "VERIFY": 4, "ACKNOWLEDGED": 5, "RESOLVED": 6, "RECOMMEND": 7}


def current_events(session, project_ids, day):
    # Later recorded corrections on an effective day supersede earlier transitions on that day.
    ranked = (
        select(
            CaseEvent.id,
            func.row_number()
            .over(partition_by=CaseEvent.case_id, order_by=(CaseEvent.effective.desc(), CaseEvent.id.desc()))
            .label("position"),
        )
        .join(Case)
        .where(Case.project_id.in_(project_ids), CaseEvent.effective <= day)
        .subquery()
    )
    rows = session.scalars(
        select(CaseEvent)
        .join(ranked, ranked.c.id == CaseEvent.id)
        .where(ranked.c.position == 1)
        .order_by(CaseEvent.case_id)
    )
    return {e.case_id: e for e in rows}


def blocker_work_state(blocker, decision, window):
    if blocker["state"] == "RESOLVED":
        return "RESOLVED"
    if blocker["state"] != "OPEN":
        return "VERIFY"
    if decision["upcoming_handover_flag"] and blocker["blocker_id"] in decision["effective_open_blocker_ids"]:
        return "REVIEW"
    days = decision["days_remaining"]
    if days is None or decision["handover"] is None:
        return "VERIFY"
    if (
        decision["handover"]
        and 0 <= days <= window
        and any(i["pending"] for i in decision["coverage_issues"])
    ):
        return "VERIFY"
    return "RECOMMEND"


class CasePolicy:
    def __init__(self, session, settings):
        self.session, self.settings = session, settings
        self.places = geography(session)
        self.grants = list(
            session.execute(
                select(Assignment, Officer)
                .join(Officer)
                .where(Assignment.active.is_(True), Officer.active.is_(True), Officer.role == "officer")
                .order_by(Officer.id, Assignment.id)
            )
        )
        self.cases = {}
        self.loaded_projects = set()

    def condition(self, key, project, milestone, category):
        if key not in self.cases:
            row = (
                None
                if project in self.loaded_projects
                else self.session.scalar(select(Case).filter_by(condition=key))
            )
            if row is None:
                row = Case(condition=key, project_id=project, milestone_id=milestone, category=category)
                self.session.add(row)
                self.session.flush()
            self.cases[key] = row
        return self.cases[key]

    def record(self, case, day, actor, kind, state, facts, recipient=None, *, notify=True):
        if state == "RESOLVED":
            facts = {**facts, "severity": "CLEARED", "next_action": "retain_history", "ack_due": None}
        elif state == "ACKNOWLEDGED":
            facts = {**facts, "next_action": "investigate", "ack_due": None}
        event = CaseEvent(
            case_id=case.id,
            effective=day,
            actor=actor,
            kind=kind,
            state=state,
            facts=facts,
            recipient=recipient,
        )
        self.session.add(event)
        self.session.flush()
        if notify and recipient and state in {"REVIEW", "VERIFY"} and self.settings.telegram_delivery_enabled:
            officer = self.session.get(Officer, recipient)
            if officer.telegram_chat:
                self.session.add(
                    Delivery(
                        key=f"case-event/{event.id}",
                        officer_id=recipient,
                        chat=officer.telegram_chat,
                        text=f"{MESSAGES[officer.language][LABEL[state]]} #{case.id} · {self.places[case.project_id][0].external_id} · {day}",
                    )
                )
        return event

    def route(self, case, minimum=0):
        geo = self.places[case.project_id][1]
        for rank, level in enumerate(LEVELS[minimum:], minimum):
            for assignment, officer in self.grants:
                if (
                    assignment.level == level
                    and assignment.jurisdiction == geo[level]
                    and assignment.category in {"*", case.category}
                ):
                    return officer.id, dict(
                        level=level,
                        fallback=rank > 0,
                        assignment_id=assignment.id,
                        reason="lowest eligible active assignment",
                        minimum_level=LEVELS[minimum],
                    )
        return None, dict(level=None, fallback=True, reason="vacancy", minimum_level=LEVELS[minimum])

    def decide(self, case, prior, day, actor, state, inputs, signature):
        same = prior and prior.facts.get("signature") == signature
        same = (
            same
            and prior.facts.get("policy") == POLICY
            and prior.facts.get("ack_days") == self.settings.officer_ack_days
        )
        rank = 0
        due = prior.facts.get("ack_due") if prior else None
        if same:
            if prior.state in {"RESOLVED", "ACKNOWLEDGED"} and prior.kind != "CONDITION_CLEARED":
                return prior
            route = prior.facts["routing"]
            rank = LEVELS.index(route["minimum_level"])
            if due and date.fromisoformat(due) <= day and route["level"]:
                rank = min(LEVELS.index(route["level"]) + 1, LEVELS.index("state"))
        recipient, routing = self.route(case, rank)
        if recipient is None and rank:
            incumbent = self.session.get(Officer, prior.recipient) if prior.recipient else None
            if incumbent and incumbent.active and assigned_to_case(self.session, incumbent, case, prior):
                recipient = incumbent.id
                routing = {**prior.facts["routing"], "reason": "higher office vacant, incumbent retained"}
            else:
                recipient, routing = self.route(case, 0)
            routing["escalation_vacancy"] = True
            routing["minimum_level"] = LEVELS[rank]
        if (
            same
            and prior.state == state
            and recipient == prior.recipient
            and routing == prior.facts["routing"]
        ):
            return prior
        facts = dict(
            policy=POLICY,
            signature=signature,
            inputs=inputs,
            routing=routing,
            severity={
                "REVIEW": "HIGH",
                "VERIFY": "UNVERIFIED",
                "RECOMMEND": "ROUTINE",
                "RESOLVED": "CLEARED",
            }[state],
            next_action={
                "REVIEW": "officer_review",
                "VERIFY": "verify_source",
                "RECOMMEND": "monitor",
                "RESOLVED": "retain_history",
            }[state],
            ack_days=self.settings.officer_ack_days,
            ack_due=str(day + timedelta(days=self.settings.officer_ack_days))
            if state in {"REVIEW", "VERIFY"}
            else None,
        )
        return self.record(case, day, actor, "ROUTED" if same else "EVALUATED", state, facts, recipient)

    def evaluate(self, day, project_ids, actor, result=None):
        result = result or RiskService(self.session.bind, self.settings).evaluate_in_session(
            self.session, day, self.settings.risk_window_days, project_ids=project_ids
        )
        milestones = dict(
            self.session.execute(
                select(Milestone.external_id, Milestone.id).where(Milestone.project_id.in_(project_ids))
            ).all()
        )
        before = current_events(self.session, project_ids, day)
        existing = {
            case.id: case
            for case in self.session.scalars(select(Case).where(Case.project_id.in_(project_ids)))
        }
        self.cases.update({case.condition: case for case in existing.values()})
        self.loaded_projects.update(project_ids)
        ids = {p.external_id: pk for pk, (p, _) in self.places.items()}
        finances = {ids[f["project_id"]]: f for f in result["projects"]}
        decisions = {milestones[d["milestone_id"]]: d for d in result["decisions"]}
        seen = set()
        by_source = {}

        def apply(key, pid, mid, category, state, inputs, signature):
            case = self.condition(key, pid, mid, category)
            seen.add(case.id)
            self.decide(case, before.get(case.id), day, actor, state, inputs, signature)
            return case

        for mid, d in decisions.items():
            for b in d["blockers"]:
                refs = [o["source"] for o in b["observations"]]
                classification = blocker_work_state(b, d, self.settings.risk_window_days)
                inputs = dict(
                    review_date=str(day),
                    rule=d["rule_version"],
                    handover=d["handover"],
                    window_days=self.settings.risk_window_days,
                    days_remaining=d["days_remaining"],
                    deadline=d["effective_due_date"],
                    classification=d["derived_monitoring_status"],
                    blocker_state=b["state"],
                    evidence=refs,
                    citations=d["citations"],
                    next_action=d["suggested_next_actions"],
                )
                sig = [
                    classification,
                    d["effective_due_date"],
                    d["hidden_green_contradiction"],
                    self.settings.risk_window_days,
                    d["register_snapshot_id"],
                    [r["evidence_id"] for r in refs],
                ]
                description = " ".join([b["issue"], *(ref["quotation"] for ref in refs)])
                categories = [name for name, pattern in ISSUES if re.search(pattern, description, re.I)]
                category = categories[0] if len(categories) == 1 else b["issue"]
                case = apply(
                    f"blocker/{b['blocker_id']}",
                    ids[d["project_id"]],
                    mid,
                    category,
                    classification,
                    inputs,
                    sig,
                )
                by_source.update({ref["evidence_id"]: case for ref in refs})

        for a in result["alerts"]:
            if a["blocker_id"] is not None:
                continue
            pid, mid, category = a["project_id"], a["milestone_id"], a["classification"]
            state = "VERIFY" if category == "UNVERIFIED_EVIDENCE" else "REVIEW"
            signature = [category, a["deadline"], sorted(ref["evidence_id"] for ref in a["evidence"])]
            refs = decisions[mid]["citations"] if mid is not None else finances[pid]["citations"]
            evidence_ids = set(signature[-1])
            apply(
                f"risk/{pid}/{mid}/{category}",
                pid,
                mid,
                category,
                state,
                {
                    **a,
                    "review_date": str(day),
                    "citations": [r for r in refs if r["evidence_id"] in evidence_ids],
                },
                signature,
            )
        for event in before.values():
            case = existing[event.case_id]
            if (
                case.condition.startswith(("risk/", "blocker/"))
                and case.id not in seen
                and event.state != "RESOLVED"
            ):
                self.record(case, day, actor, "CONDITION_CLEARED", "RESOLVED", event.facts, event.recipient)
            elif case.condition.startswith(("draft/", "filing/")) and event.state in {"RECOMMEND", "VERIFY"}:
                self.decide(
                    case, event, day, actor, event.state, event.facts["inputs"], event.facts["signature"]
                )
        return by_source


def tick(engine, settings, day):
    with Session(engine) as session:
        project_ids = list(session.scalars(select(Project.id).order_by(Project.id)))
    # Limit writer-lock duration. A subsequent tick can replay any committed batch.
    for start in range(0, len(project_ids), 5):
        with Session(engine.execution_options(sqlite_begin_immediate=True)) as session, session.begin():
            policy = CasePolicy(session, settings)
            policy.evaluate(day, project_ids[start : start + 5], "scheduler")
