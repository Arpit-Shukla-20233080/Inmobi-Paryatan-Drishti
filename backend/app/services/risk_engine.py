"""Pure source-effective lifecycle and calendar rules."""
from datetime import date
import re

from app.schemas.risk_contracts import BlockerState


def blocker_state(blocker_id, issue, transitions, review_date):
    applicable = sorted((d for d in transitions if d.status in {"LINKED", "CONFLICT"}
                         and d.blocker_id == blocker_id and d.classification in {"OPEN", "RESOLVED"}
                         and d.source.effective_date and d.source.effective_date <= review_date),
                        key=lambda d: (d.source.effective_date, d.observation_id))
    days = {}
    for decision in applicable:
        days.setdefault(decision.source.effective_date, []).append(decision)
    state = "UNKNOWN"
    inspection = None
    for day, group in days.items():
        classes = {d.classification for d in group}
        if len(classes) > 1 or any(d.status == "CONFLICT" for d in group):
            state, inspection = "CONFLICT", None
        elif classes == {"RESOLVED"}:
            state, inspection = ("RESOLVED" if state != "UNKNOWN" else "UNKNOWN"), None
        else:
            state = "OPEN"
            if any(d.source.source_type in {"PDF_PAGE", "FIELD_TEXT"} for d in group):
                inspection = day
    return BlockerState(blocker_id=blocker_id, issue=issue, state=state,
                        observations=applicable, active_inspection_date=inspection)


def is_handover(kind, description):
    if kind:
        label = kind.strip().casefold()
        return True if label == "handover" else None if label in {"unknown", "ambiguous"} else False
    # Name of the deliverable, excluding explanatory parentheticals.
    name = description.partition("(")[0].strip()
    if re.fullmatch(r"(?:[\w ,\-]+ )?handover|delivery and acceptance", name, re.I) and not re.search(
        r"\b(?:not|non|pre|post|possible|potential|before|after|prepare|preparation|inspection for)\b", name, re.I
    ):
        return True
    return None


def schedule(decision, window):
    due = decision.effective_due_date
    decision.days_remaining = (due - decision.review_date).days if due else None
    decision.effective_open_blocker_ids = [b.blocker_id for b in decision.blockers if b.state == "OPEN"]
    decision.resolved_blocker_ids = [b.blocker_id for b in decision.blockers if b.state == "RESOLVED"]
    incomplete = decision.completion != "VERIFIED_COMPLETE"
    decision.overdue_flag = bool(due and due < decision.review_date and incomplete)
    pending = any(item.pending for item in decision.coverage_issues)
    upcoming = (incomplete and decision.handover is True and due and
                0 <= decision.days_remaining <= window and not pending)
    flags = {}
    if upcoming:
        for blocker in decision.blockers:
            if blocker.state == "OPEN":
                hidden = (decision.original_register_status == "GREEN" and decision.register_update
                          and blocker.active_inspection_date and blocker.active_inspection_date > decision.register_update)
                flags[blocker.blocker_id] = "HIDDEN_HANDOVER_RISK" if hidden else "OTHER_HANDOVER_RISK"
    decision.upcoming_handover_flag = bool(flags)
    decision.hidden_green_contradiction = "HIDDEN_HANDOVER_RISK" in flags.values()
    if flags:
        decision.applicable_rule_ids.append("R1")
        decision.suggested_next_actions.append("Confirm clearance with the recorded owner before handover.")
        if not decision.revised_due_date:
            decision.missing_information.append("No verified revised handover date.")
            decision.suggested_next_actions.append("Request a revised date if the handover schedule has changed.")
    if decision.hidden_green_contradiction:
        decision.applicable_rule_ids.append("R2")
    if decision.overdue_flag:
        decision.applicable_rule_ids.append("R3")
        decision.suggested_next_actions.append("Request a completion update for the past-due milestone.")
    if decision.coverage_issues:
        decision.applicable_rule_ids.append("R5")
        decision.evidence_coverage_status = "PENDING" if pending else "NEEDS_REVIEW"
        decision.suggested_next_actions.append("Review the identified evidence gaps.")
    if flags or decision.overdue_flag:
        decision.decision_status = "CONFIRMED_RISK"
        decision.derived_monitoring_status = ("HIDDEN_HANDOVER_RISK" if decision.hidden_green_contradiction else
                                             "OTHER_HANDOVER_RISK" if flags else "OVERDUE_MILESTONE")
    elif decision.coverage_issues:
        decision.decision_status = "INSUFFICIENT_EVIDENCE"
        decision.derived_monitoring_status = "UNVERIFIED_EVIDENCE"
    return flags

