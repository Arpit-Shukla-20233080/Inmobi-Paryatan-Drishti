"""Dated, read-only answers built from scoped case events and verified source records."""
import re

from sqlalchemy import select

from app.mcp.contracts import Failure
from app.mcp.read_support import verify_source
from app.models.operations import Case
from app.models.records import EvidenceAssociation, Milestone, SourceEvidence
from app.services.case_policy import CasePolicy, current_events
from app.services.job_service import JobError
from app.services.officer_access import LEVELS, assignments, geography, permits


def verified_source(session, evidence):
    try:
        verify_source(session, evidence)
    except Failure:
        raise JobError("SOURCE_VERIFICATION_FAILED", 409) from None


def source_rows(session, ids, projects, day, milestone=None):
    """An association outside the investigation disqualifies the entire source."""
    ids = set(ids)
    if not ids:
        return []
    rows = session.execute(select(SourceEvidence, EvidenceAssociation).join(EvidenceAssociation)
                           .where(SourceEvidence.id.in_(ids)).order_by(SourceEvidence.id))
    grouped = {}
    for ev, association in rows:
        grouped.setdefault(ev, []).append(association)
    result = []
    for ev, links in grouped.items():
        if (ev.validation_status != "VERIFIED" or not ev.source_date or ev.source_date > day
                or any(link.project_id not in projects for link in links)
                or not any(link.status == "VERIFIED" and (milestone is None or link.milestone_id == milestone)
                           for link in links)):
            continue
        verified_source(session, ev)
        result.append(dict(evidence_id=ev.id, filename=ev.document.original_filename, ordinal=ev.ordinal,
                           source_type=ev.evidence_type, date=ev.source_date))
    return result


def case_source_ids(event):
    inputs = event.facts.get("inputs", {})
    filing = event.facts.get("filing") or inputs
    refs = [*inputs.get("citations", []), *inputs.get("evidence", [])]
    return {r["evidence_id"] for r in refs if r.get("evidence_id")} | {
        i for i in [filing.get("evidence_id"), *filing.get("reviewed_evidence", [])] if i}


def routing(session, settings, case, event, events):
    policy = CasePolicy(session, settings)
    level = event.facts.get("routing", {}).get("level")
    next_owner, route = (None, {})
    if level in LEVELS[:-1]:
        next_owner, route = policy.route(case, LEVELS.index(level) + 1)
    chain = []
    place = policy.places[case.project_id][1]
    for rank, office_level in enumerate(LEVELS):
        candidate, assignment = policy.route(case, rank)
        chain.append(dict(level=office_level, jurisdiction=place[office_level],
                          eligible=candidate if assignment["level"] == office_level else None))
    utility = case.category == "Utility Shifting" and any(
        (e.facts.get("filing") or e.facts.get("inputs", {})).get("form") == "S11" for e in events)
    referred = any(e.kind == "VERIFICATION_HANDOFF" for e in events)
    return dict(owner=event.recipient, level=level, chain=chain, reason=event.facts.get("routing", {}).get("reason"),
                next_owner=next_owner, next_level=route.get("level"), ack_due=event.facts.get("ack_due"),
                policy=event.facts.get("policy"), referral_policy="synthetic-s11-referral/1" if utility else None,
                can_refer=bool(utility and not referred and next_owner and event.state == "ACKNOWLEDGED"),
                authority=("Under synthetic-s11-referral/1 the assigned officer may refer an acknowledged S11 "
                           "utility issue to the next eligible office for verification. " if utility else "")
                          + "Approval authority for spending or physical work needs verification.")


def observation(ref):
    text = ref.get("quotation", "")
    match = re.search(r"^Observation: (.+?)(?=\nOwner Role:|$)", text, re.M | re.S)
    return " ".join((match[1] if match else text).split())[:480]


def explicit_topic(question):
    topics = [
        ("precedent", r"happened before|seen.*before|precedent|similar|past case|previous case|पहले भी"),
        ("authority", r"authori[sz]|approv(?:e that|al path)|report to|who|whose|escalat|handoff|कौन"),
        ("steps", r"first|precaution|next step|what should|verify next|पहले क्या"),
        ("finance", r"spen[dt]|expenditure|financ|budget|funds?|utili[sz]|overrun|rupees|खर्च|खरच|व्यय|बजट|पइसा|पैसा"),
        ("impact", r"impact|deadline|why.*(?:now|urgent)|when|delay|handover"),
        ("sources", r"source|evidence|inspection|citation|proof"),
        ("finding", r"wrong|happen|cause|problem|issue|explain|what.*risk"),
    ]
    return next((topic for topic, pattern in topics if re.search(pattern, question, re.I)), "unknown")


def comparable(session, case, projects, day):
    events = current_events(session, list(projects), day)
    matches = session.scalars(select(Case).where(Case.project_id.in_(projects), Case.id != case.id,
                                               Case.category == case.category))
    past = [events[c.id] for c in matches if c.id in events and events[c.id].effective < day
            and events[c.id].state == "RESOLVED" and not c.condition.startswith("draft/")]
    results = []
    for event in sorted(past, key=lambda e: (e.effective, e.id), reverse=True):
        refs = source_rows(session, case_source_ids(event), projects, event.effective)
        if refs:
            results.append(dict(case_id=event.case_id, event_id=event.id, date=event.effective,
                                state=event.state, sources=refs))
        if len(results) == 3:
            break
    return results


def evidence_context(session, read, body, places, case, events):

    day = read.day
    event = events[-1] if events else None
    inputs = event.facts.get("inputs", {}) if event else {}
    sources = []
    links = []
    milestone = session.get(Milestone, case.milestone_id) if case and case.milestone_id else None
    if body.milestone_id:
        selected = session.scalar(select(Milestone).filter_by(external_id=body.milestone_id))
        if not selected or selected.project_id not in places or (case and case.milestone_id != selected.id):
            raise JobError("MILESTONE_OUTSIDE_INVESTIGATION", 403)
        milestone = selected
    if body.evidence_id:
        sources = source_rows(session, [body.evidence_id], places, day, milestone.id if milestone else None)
        if not sources:
            raise JobError("EVIDENCE_OUTSIDE_INVESTIGATION", 403)
    if event:
        sources += source_rows(session, case_source_ids(event), places, day)
        links.append(dict(case_id=case.id, event_id=event.id, date=event.effective, state=event.state))
    eligible = {s["evidence_id"] for s in sources}
    observations = sorted((r for r in inputs.get("evidence", []) if r.get("evidence_id") in eligible
                           and r.get("quotation")), key=lambda r: (r.get("effective_date") or "", r["evidence_id"]))
    latest = observations[-1] if observations else None
    return event, inputs, sources, links, milestone, observations, latest


def answer(session, actor, read, body, places, case, events, topic, inference):
    from app.services.officer_audits import audit
    day = read.day
    event, inputs, sources, links, milestone, observations, latest = evidence_context(
        session, read, body, places, case, events)
    notes = []
    rendered_language = "en"
    overview = None
    if topic == "finance" or not case:
        overview = audit(session, actor, read, body.level, body.key, detail=topic == "finance")
    if topic == "finance":
        totals = overview["metrics"]["financial_totals"]
        def amount(key):
            value = totals.get(key)
            return "unavailable" if value is None else f"₹{value:,}"
        message = (f"{body.key} has {amount('approved_rupees')} approved, {amount('spent_rupees')} spent "
                   f"and {amount('remaining_rupees')} remaining. Utilization: {totals['utilization_pct']}%."
                   if totals.get("utilization_pct") is not None else
                   f"Approved {amount('approved_rupees')}, expenditure {amount('spent_rupees')}, remaining "
                   f"{amount('remaining_rupees')}. Utilization needs comparable approved and spent amounts.")
        notes.append(f"Register overrun: {amount('overrun_rupees')}. Coverage: {totals['totals_scope']}.")
        if body.language in {"hi", "awa"}:
            rendered_language = body.language
            approved, spent, remaining = (amount(k) for k in ("approved_rupees", "spent_rupees", "remaining_rupees"))
            missing = "अनुपलब्ध" if body.language == "hi" else "नाहीं मिला"
            approved, spent, remaining = [missing if value == "unavailable" else value for value in (approved, spent, remaining)]
            message = (f"{body.key} में स्वीकृत राशि {approved}, खर्च {spent} और शेष राशि {remaining} है।"
                       if body.language == "hi" else f"{body.key} मा मंजूर रकम {approved}, खरचा {spent} अउर बाकी रकम {remaining} बा।")
            if totals.get("utilization_pct") is not None:
                message += f" उपयोग {totals['utilization_pct']}%।"
            else:
                message += " उपयोग प्रतिशत उपलब्ध नहीं है।" if body.language == "hi" else " उपयोग क प्रतिशत नाहीं मिला।"
        refs = [r["evidence_id"] for f in overview["finances"] for r in f["citations"]]
        # Every input to released totals must belong to the investigation.
        finance_sources = source_rows(session, refs, places, day)
        if len(finance_sources) != len(set(refs)):
            raise JobError("FINANCE_SOURCE_OUTSIDE_INVESTIGATION", 403)
        sources = finance_sources + sources
        filing = event and event.facts.get("filing", {})
        if filing and filing.get("reported_amount_rupees") is not None:
            notes.append(f"Contractor-reported estimate: ₹{filing['reported_amount_rupees']:,}.")
    elif not event:
        decisions = overview["open_events"]
        if milestone:
            cases = set(session.scalars(select(Case.id).filter_by(milestone_id=milestone.id)))
            decisions = [d for d in decisions if d["case_id"] in cases]
        message = f"{len(decisions)} open decisions in {milestone.external_id if milestone else body.key} on {day}."
        if body.language in {"hi", "awa"}:
            rendered_language = body.language
            scope = milestone.external_id if milestone else body.key
            message = (f"{day} को {scope} में {len(decisions)} निर्णय लंबित हैं।" if body.language == "hi"
                       else f"{day} का {scope} मा {len(decisions)} फैसला बाकी बा।")
        links = decisions[:5]
        notes.append("Open a decision to investigate its cause, owner and deadline.")
    elif topic == "authority":
        path = routing(session, read.settings, case, event, events)
        message = (f"{event.recipient or 'Vacant office'} owns this case under {path['policy']} "
                   f"({path['reason']}). {path['authority']}")
        notes.append(f"Next eligible escalation: {path['next_owner'] or 'no higher eligible assignment'}.")
    elif topic == "precedent":
        grants = assignments(session, actor)
        authorized = [pid for pid, (_, geo) in geography(session).items() if permits(grants, geo)]
        prior = comparable(session, case, authorized, day)
        message = (f"{len(prior)} earlier resolved case(s) share the category {case.category} in your assigned jurisdictions."
                   if prior else f"No verified earlier resolved {case.category} case in your assigned jurisdictions through {day}.")
        links += prior
        sources.extend(ref for item in prior for ref in item["sources"])
    elif topic == "steps":
        actions = inputs.get("next_action") or []
        if inputs.get("follow_up"):
            actions = [inputs["follow_up"], *actions]
        first = actions[0] if actions else event.facts["next_action"].replace("_", " ").capitalize()
        message = f"{first.rstrip('.')}. Responsible office: {event.recipient or 'vacant'}."
        notes.append(f"Recorded review step under {event.facts['policy']}: {event.facts['next_action'].replace('_', ' ')}.")
        if latest:
            notes.append(f"Advisory: verify whether this observation still applies before clearing the milestone: "
                         f"“{observation(latest)}” (evidence #{latest['evidence_id']}).")
        notes.extend("Then: " + step for step in actions[1:3])
    elif topic in {"finding", "sources", "impact"}:
        message = inputs.get("explanation") or (
            f"{milestone.external_id if milestone else body.key}: {observation(latest)} "
            f"(evidence #{latest['evidence_id']}, {latest.get('effective_date')})." if latest else
            f"{case.category} is recorded as {event.state.lower()} at event {event.id}.")
        if inputs.get("classification") == "HIDDEN_HANDOVER_RISK":
            notes.append(f"The register shows GREEN while an open blocker affects the same handover "
                         f"inside the {inputs['window_days']}-day review window.")
        if inputs.get("deadline"):
            notes.append(f"Milestone deadline {inputs['deadline']} ({inputs.get('days_remaining')} days from review).")
        if inputs.get("blocker_state") == "OPEN":
            notes.append("No verified closure through this review date.")
        if not sources:
            notes.append("The event has no verified source location on this review date.")
    else:
        message = f"Case {case.id} is {event.state.lower()} with {event.recipient or 'a vacant assignment'}. Please specify the finding, deadline, finances, authority or precedent to investigate."
    if event and event.facts.get("ack_due") and topic in {"finding", "impact", "steps", "authority"}:
        notes.append(f"Acknowledgement due {event.facts['ack_due']}.")
    unique = {s["evidence_id"]: s for s in sources}
    return dict(topic=topic, message=message, rendered_language=rendered_language, notes=notes, sources=list(unique.values())[:24],
                source_count=len(unique), events=links, inference=inference,
                milestone=milestone.external_id if milestone else None)

