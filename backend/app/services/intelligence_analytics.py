"""Dated portfolio projections over the existing risk preview."""
from collections import defaultdict
from datetime import date, timedelta
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.records import MilestoneSnapshot, Project, SourceEvidence, SourceDocument, EvidenceAssociation, Milestone
from app.mcp.read_support import citation
from app.ai.answer_validation import FactBook, release
from app.ai.claim_contracts import Kind
from app.ai.query_contracts import Answer, Context
from app.services.job_service import JobError


THEMES = {
    "Heritage / ASI NOC": r"\b(?:asi|heritage|archaeolog\w*|forest|noc)\b",
    "Utility Shifting": r"\b(?:utilit\w*|electric\w*|cable|pipeline|power line|shifting)\b",
    "Structural QA": r"\b(?:structur\w*|quality|concrete|grout\w*|test|crack\w*|strength|qa)\b",
    "Material & Mobilization": r"\b(?:material\w*|mobilis\w*|mobiliz\w*|supply|labou?r|procurement)\b",
}


def theme(text):
    return next((name for name, pattern in THEMES.items() if re.search(pattern, text, re.I)), None)


def blocker_text(blocker):
    return " ".join([blocker["issue"], *(o["source"]["quotation"] for o in blocker["observations"])])


def portfolio_context(read, preview):
    ids = [d["register_snapshot_id"] for d in preview["decisions"] if d["register_snapshot_id"]]
    with Session(read.app.reader) as session:
        districts = dict(session.execute(select(Project.external_id, Project.district)).all())
        amounts = dict(session.execute(select(MilestoneSnapshot.id, MilestoneSnapshot.approved_rupees)
                                      .where(MilestoneSnapshot.id.in_(ids))).all())
    return districts, amounts


def patterns(read):
    preview = read.preview()
    districts, amounts = portfolio_context(read, preview)
    finances = {p["project_id"]:p for p in preview["projects"]}
    owners, groups = defaultdict(list), defaultdict(list)
    for row in preview["decisions"]:
        if row["responsible_owner_role"]:
            owners[row["responsible_owner_role"]].append(row)
        for blocker in row["blockers"]:
            category = theme(blocker_text(blocker))
            if blocker["state"] == "OPEN" and category:
                groups[category].append((row, blocker["blocker_id"]))

    def exposure(rows):
        bases = {}
        for row in rows:
            pid = row["project_id"]
            amount = amounts.get(row["register_snapshot_id"])
            if amount is not None:
                bases[pid, row["milestone_id"]] = amount
            elif finances[pid]["coverage"] == "COMPLETE":
                bases[pid, None] = finances[pid]["approved_rupees"]
        return sum(v for (p,m),v in bases.items() if m is None or (p,None) not in bases)

    def locations(ids):
        return sorted({districts[p] for p in ids if districts[p]})

    cards, clusters = [], []
    for owner, rows in sorted(owners.items()):
        projects = {r["project_id"] for r in rows}
        hidden = {r["project_id"] for r in rows if r["hidden_green_contradiction"]}
        risky = [r for r in rows if r["overdue_flag"] or r["effective_open_blocker_ids"] or "R4" in r["applicable_rule_ids"]]
        cards.append(dict(entity_name=owner, entity_type="OWNER", projects_count=len(projects),
            hidden_green_count=len(hidden), hidden_green_rate_pct=round(100*len(hidden)/len(projects),2),
            overdue_count=sum(r["overdue_flag"] for r in rows), rupees_at_risk=exposure(risky),
            affected_districts=locations({r["project_id"] for r in risky}),
            risk_tier="CRITICAL" if hidden else "HIGH" if risky else "WATCH"))
    for category, entries in sorted(groups.items()):
        rows = [r for r,_ in entries]
        ids = sorted({r["project_id"] for r in rows})
        clusters.append(dict(category=category, open_blockers=len({b for _,b in entries}), projects_affected=len(ids),
            districts=locations(ids), rupees_stalled=exposure(rows), sample_project_ids=ids[:6]))
    return dict(review_date=read.day, headline_insight=f"{sum(c['open_blockers'] for c in clusters)} open blockers match the four tracked themes.",
                agency_scorecards=cards, bottleneck_clusters=clusters)


def simulate(read, project, body):
    result = read.preview(project)
    rows = result["decisions"]
    selected = next((r for r in rows if r["milestone_id"] == body.milestone_id), None)
    if selected is None:
        raise JobError("UNKNOWN_MILESTONE_IN_SCOPE",404)
    with Session(read.app.reader) as session:
        base = session.scalar(select(MilestoneSnapshot.approved_rupees).where(
            MilestoneSnapshot.id == selected["register_snapshot_id"]))
    scope = "MILESTONE"
    if base is None:
        finance = result["projects"][0]
        base, scope = finance["approved_rupees"], "PROJECT"
        if base is None or finance["coverage"] != "COMPLETE":
            raise JobError("NO_DATED_FINANCIAL_BASE",422)
    with Session(read.app.reader) as session:
        hindrances = session.scalars(select(SourceEvidence).join(SourceDocument).join(EvidenceAssociation,
            EvidenceAssociation.evidence_id==SourceEvidence.id).join(Milestone,Milestone.id==EvidenceAssociation.milestone_id)
            .where(Milestone.external_id==body.milestone_id,EvidenceAssociation.status=="VERIFIED",
                   SourceEvidence.validation_status=="VERIFIED",SourceEvidence.source_date<=read.day,
                   SourceDocument.original_filename.like("S11-%"),SourceEvidence.evidence_type=="PDF_PAGE")
            .order_by(SourceEvidence.source_date.desc(),SourceEvidence.id.desc()))
        source = next((e for e in hindrances if "EOT Admissibility (314 Cl.24)" in e.page_text),None)
        eot = (f"Review S11 evidence {source.id}, physical page {source.ordinal}, dated {source.source_date}. "
               if source is not None else "No linked dated S11 entry establishes this hindrance. ")
    weeks = (body.delay_days + 6)//7
    cumulative = (base * min(weeks,20) + 100)//200
    cascade = []
    stage = re.fullmatch(re.escape(project) + r"-M(\d+)", body.milestone_id)
    for row in sorted(rows, key=lambda x:x["milestone_id"]):
        other = re.fullmatch(re.escape(project) + r"-M(\d+)", row["milestone_id"])
        if (not stage or not other or int(other[1]) <= int(stage[1]) or not body.delay_days
                or not row["effective_due_date"] or row["completion"] == "VERIFIED_COMPLETE"):
            continue
        original = date.fromisoformat(row["effective_due_date"])
        if body.delay_days > (date.max-original).days:
            raise JobError("PROJECTED_DATE_OUT_OF_RANGE",422)
        cascade.append(dict(milestone_id=row["milestone_id"], original_due_date=original,
            projected_due_date=original+timedelta(days=body.delay_days),
            new_status="BREACHES_HANDOVER" if row["handover"] else "OVERDUE" if original<read.day else "WATCH"))
    return dict(project_id=project,milestone_id=body.milestone_id,delay_days=body.delay_days,commenced_weeks=weeks,
        base_value_rupees=base,base_scope=scope,weekly_ld_rupees=(base+100)//200,cumulative_ld_rupees=cumulative,
        max_statutory_ld_rupees=(base+5)//10,ld_pct_applied=min(weeks,20)/2,cascade_impacts=cascade,
        interventions=[dict(id="clause_44_ld",title="Review Clause 44 LD",recommended_when="Review attributable delay after checking approved extensions.",
            financial_impact_rupees=cumulative,action_type="ESCALATION_NOTICE",rationale="314 01-01-2021.pdf p.119, clause 44.1 refers to the contract data. The displayed 0.5% weekly rate and 10% cap are scenario assumptions."),
            dict(id="clause_24_eot",title="Verify extension of time",recommended_when="Check the S11 hindrance entry and ASI, forest or utility correspondence with the responsible office.",
            financial_impact_rupees=0,action_type="VERIFICATION_TASK",rationale=eot+"The synthetic S11 form labels EoT as Cl.24. The supplied 314 form addresses extension in clause 27 (pp.115–116) and dispute redressal in clause 24 (p.114).")])


def precedents(read, body):
    target = read.preview(body.project_id, body.milestone_id)["decisions"][0]
    categories = {theme(body.issue_query)} if body.issue_query else {theme(blocker_text(b)) for b in target["blockers"] if b["state"] == "OPEN"}
    categories.discard(None)
    preview = read.preview()
    districts, _ = portfolio_context(read, preview)
    matches = []
    answer = Answer(request_id=read.request.state.request_id,resolved_context=Context(review_date=read.day))
    book = FactBook(answer.request_id)
    actions = []
    for row in preview["decisions"]:
        if row["project_id"] == body.project_id:
            continue
        for blocker in row["blockers"]:
            if blocker["state"] != "RESOLVED" or theme(blocker_text(blocker)) not in categories:
                continue
            events = sorted(blocker["observations"], key=lambda o:(o["source"]["effective_date"],o["source"]["evidence_id"]))
            closed = [e["source"] for e in events if e["classification"] == "RESOLVED"]
            if not closed:
                continue
            end = closed[-1]
            prior_close = max((source["effective_date"] for source in closed[:-1]), default="")
            opening = [e["source"] for e in events if e["classification"] == "OPEN" and
                       prior_close < e["source"]["effective_date"] <= end["effective_date"]]
            with Session(read.app.reader) as session:
                evidence = session.get(SourceEvidence,end["evidence_id"])
                quote, start = end["quotation"], end["start"]
                if start is None:
                    continue
                ref = citation(session,evidence,quote=quote,offsets=(start,start+len(quote)),field=end.get("source_field"))
            labels = book.collect(answer,[ref],row["project_id"],row["milestone_id"])
            if not labels:
                continue
            action = f"Review the documented clearance in evidence {ref.evidence_id} before applying it locally."
            book.record(answer,"precedent","resolution_review",Kind.ACTION,action,labels,quote=quote,source_date=evidence.source_date,
                        project=row["project_id"],milestone=row["milestone_id"])
            actions.append((answer.claims[-1].claim_id,action))
            matches.append(dict(source_project_id=row["project_id"],district=districts[row["project_id"]],
                blocker_summary=opening[0]["quotation"] if opening else blocker["issue"],resolution_summary=end["quotation"],
                days_to_resolve=(date.fromisoformat(end["effective_date"])-date.fromisoformat(opening[0]["effective_date"])).days if opening else None,
                evidence_id=end["evidence_id"]))
    meter = None
    released = set()
    if actions:
        release(answer,book)
        released = {c.claim_id for c in answer.claims}
        blocked = [d.reason for d in answer.validation.decisions if d.outcome!="SUPPORTED"]
        meter = dict(verified_claims=answer.validation.supported_claims,stripped_claims=len(blocked),
                     rupee_exact=False,blocked_statements=blocked)
    return dict(project_id=body.project_id, matched_precedents=matches, precautions=["Verify local conditions before applying a precedent."] if matches else [],
                immediate_actions=[dict(priority="IMMEDIATE",action=action,owner=target["responsible_owner_role"] or "Review officer")
                                   for key,action in actions if key in released][:3],
                verification_meter=meter,rendered_language="en")
