from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
import re

from sqlalchemy import func, select

from app.models.operations import Case
from app.models.records import EvidenceAssociation, SourceEvidence
from app.services.case_policy import current_events, POLICY
from app.services.officer_access import territory
from app.services.risk_service import RiskService


METRIC_TERMS = {
    "spent_rupees": r"\b(?:spent|spend|spending|expenditure|kharcha)\b|खर्च|खरच|व्यय",
    "approved_rupees": r"\b(?:approved|sanctioned|allocated|appropriation)\b|स्वीकृत|मंजूर|आवंट",
    "open_cases": r"\b(?:open|unresolved|pending) (?:cases|issues)\b|खुले मामले|लंबित मामले|खुला मामला",
    "upcoming_milestones": r"\bupcoming (?:handover|milestone)s?\b|आगामी हस्तांतरण|आगामी मील",
    "hidden_green_milestones": r"\bhidden green\b|ग्रीन विरोधाभास|हरे दर्जे का विरोधाभास",
}


def requested_metric(question):
    if re.search(
        r"\b(?:remaining|average|percent|difference|forecast|unspent)\b|शेष|प्रतिशत|औसत|बाकी|%", question, re.I
    ):
        return None
    keys = [key for key, pattern in METRIC_TERMS.items() if re.search(pattern, question, re.I)]
    return keys[0] if len(keys) == 1 else None


def audit(session, actor, read, level, key, detail=False):
    places = territory(session, actor, level, key)
    ids = list(places)
    risk = RiskService(session.bind, read.settings).evaluate_in_session(
        session, read.day, read.window, project_ids=ids
    )
    events = current_events(session, ids, read.day)
    cases = dict(session.execute(select(Case.id, Case).where(Case.project_id.in_(ids))).all())
    active = [
        event
        for cid, event in events.items()
        if not cases[cid].condition.startswith("draft/") and event.state != "RESOLVED"
    ]
    summary = risk["summary"]
    inspection_pages = select(
        SourceEvidence.document_id, SourceEvidence.id, SourceEvidence.ordinal, SourceEvidence.source_date
    ).join(EvidenceAssociation)
    inspection_pages = inspection_pages.where(
        EvidenceAssociation.project_id.in_(ids),
        EvidenceAssociation.status == "VERIFIED",
        SourceEvidence.document_type == "INSPECTION_PDF",
        SourceEvidence.validation_status == "VERIFIED",
        SourceEvidence.source_date <= read.day,
    ).distinct()
    page_refs = []
    if detail:
        page_refs = [
            dict(document_id=doc, evidence_id=eid, page=ordinal, date=effective)
            for doc, eid, ordinal, effective in session.execute(inspection_pages.order_by(SourceEvidence.id))
        ]
        inspections = len({r["document_id"] for r in page_refs})
    else:
        inspections = session.scalar(
            inspection_pages.with_only_columns(func.count(func.distinct(SourceEvidence.document_id)))
        )
    numerator = summary["upcoming_milestones"]
    denominator = summary["evaluated_milestones"]
    result = dict(
        scope={"level": level, "key": key},
        review_date=read.day,
        rule=risk["rule_version"],
        policy=POLICY,
        projects=[geo for _, geo in places.values()],
        metrics={
            **summary,
            "open_cases": len(active),
            "open_cases_by_state": dict(Counter(e.state for e in active)),
            "inspections": inspections,
            "upcoming_rate": {
                "numerator": numerator,
                "denominator": denominator,
                "percent": str(
                    (Decimal(numerator) * 100 / denominator).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
                )
                if denominator
                else None,
            },
        },
        open_event_ids=sorted(e.id for e in active),
        open_events=[dict(case_id=e.case_id, event_id=e.id, state=e.state,
                          project=places[cases[e.case_id].project_id][1]["project"],
                          category=cases[e.case_id].category, owner=e.recipient,
                          deadline=e.facts.get("inputs", {}).get("deadline"), ack_due=e.facts.get("ack_due"),
                          severity=e.facts.get("severity"))
                     for e in sorted(active, key=lambda e: (e.state != "REVIEW", e.facts.get("ack_due") or "z", e.id))],
        case_ids=sorted(cid for cid in events if not cases[cid].condition.startswith("draft/")),
        provisional_verifications=sum(
            cases[cid].condition.startswith("draft/") and e.state != "RESOLVED" for cid, e in events.items()
        ),
    )
    if detail:
        result.update(
            milestones=risk["decisions"],
            finances=risk["projects"],
            alerts=risk["alerts"],
            inspection_pages=page_refs,
        )
    return result
