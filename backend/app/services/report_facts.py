"""Project authoritative monitoring records into an evidence-indexed weekly brief."""
from hashlib import file_digest
from time import perf_counter

from sqlalchemy import select

from app.mcp.read_support import linked_citation
from app.models.records import Milestone, Project, RiskAlert, SourceEvidence
from app.schemas.reports import (Action, BriefFacts, Finance, Finding, Gap, Progress,
                                 Resolution, Source)
from app.schemas.risk_contracts import Amounts, MilestoneDecision, ProjectFinance
from app.services.job_service import JobError
from app.services.risk_service import RULE, RiskService, monitoring_summary

HANDOVER = {"HIDDEN_HANDOVER_RISK", "OTHER_HANDOVER_RISK"}


def selected_scope(session, configuration, day, window):
    scope = configuration.scope
    projects = list(session.scalars(select(Project).order_by(Project.external_id)))
    by_id = {p.id:p for p in projects}
    by_key = {p.external_id:p for p in projects}
    if scope.kind=="PORTFOLIO":
        return projects, [], "Portfolio"
    if scope.kind=="DISTRICT":
        district = scope.district.casefold()
        matching = [p for p in projects if p.district and p.district.casefold()==district]
        return matching, [], matching[0].district if matching else scope.district
    if scope.kind=="PROJECT":
        project = by_key.get(scope.project_ids[0])
        return ([project] if project else []), [], scope.project_ids[0]

    selected = set()
    milestones = set(scope.milestone_ids)
    for key in scope.project_ids:
        if key not in by_key:
            raise JobError("REPORT_SCOPE_NOT_FOUND",404)
        selected.add(by_key[key].id)
    for risk_id in scope.risk_ids:
        alert = session.get(RiskAlert,risk_id)
        if (alert is None or alert.review_date!=day or alert.rule_version!=f"{RULE}/w{window}"
                or alert.classification not in HANDOVER):
            raise JobError("REPORT_RISK_OUT_OF_SCOPE",422)
        milestones.add(session.get(Milestone,alert.milestone_id).external_id)
    records = list(session.scalars(select(Milestone).where(Milestone.external_id.in_(milestones))))
    if len(records)!=len(milestones):
        raise JobError("REPORT_SCOPE_NOT_FOUND",404)
    return [by_id[key] for key in sorted(selected|{m.project_id for m in records})], \
        sorted(milestones), "Selected priorities"


class Sources:
    def __init__(self,session,root,excluded,day):
        self.session,self.root,self.excluded,self.day = session,root,excluded,day
        self.items = {}
        self.documents = set()

    def verify_document(self,document):
        if document.id in self.documents:
            return
        if document.document_type=="FIELD_REPORT":
            evidence = self.session.scalar(select(SourceEvidence).filter_by(document_id=document.id,ordinal=1))
            if not evidence or evidence.content_sha256!=document.sha256:
                raise JobError("REPORT_SOURCE_UNAVAILABLE",503)
            self.documents.add(document.id)
            return
        path = self.root/document.storage_ref
        try:
            if (document.sha256 in self.excluded or path.resolve()!=path or self.root not in path.parents
                    or document.size_bytes>32*1024*1024 or path.stat().st_size!=document.size_bytes):
                raise OSError
            with path.open("rb") as stream:
                if file_digest(stream,"sha256").hexdigest()!=document.sha256:
                    raise OSError
        except OSError:
            raise JobError("REPORT_SOURCE_UNAVAILABLE",503,retryable=True) from None
        self.documents.add(document.id)

    def references(self,refs,project,milestone=None):
        numbers = []
        for ref in refs:
            quote = ref.get("quotation") or None
            key = (ref["evidence_id"],quote,ref.get("source_field"),ref.get("start"))
            existing = self.items.get(key)
            if existing:
                self.check_scope(existing.project_id,existing.milestone_ids,existing.source_date,project,milestone)
                if ref["role"] not in existing.roles:
                    existing.roles.append(ref["role"])
            else:
                verified = linked_citation(self.session,ref)
                self.check_scope(verified.project_id,verified.applicable_milestone_ids,
                                 verified.source_effective_date,project,milestone)
                self.verify_document(self.session.get(SourceEvidence,verified.evidence_id).document)
                existing = Source(number=len(self.items)+1,evidence_id=verified.evidence_id,
                    document_id=verified.document_id,filename=verified.source_filename,source_type=verified.source_type,
                    ordinal=verified.ordinal,version=verified.document_version,source_date=verified.source_effective_date,
                    project_id=project,milestone_ids=verified.applicable_milestone_ids,roles=[ref["role"]],
                    quotation=verified.quotation,source_field=verified.source_field,offsets=verified.original_source_offsets)
                self.items[key] = existing
            if existing.number not in numbers:
                numbers.append(existing.number)
        return numbers

    def check_scope(self,source_project,milestones,source_date,project,milestone):
        if source_project!=project or (milestone and milestone not in milestones) or (source_date and source_date>self.day):
            raise JobError("REPORT_CITATION_SCOPE_MISMATCH",409)


def actions_for(key,texts):
    return [Action(key=f"{key}/{index+1}",text=text) for index,text in enumerate(texts)]


def selected_decision(configuration,milestones,decision):
    select_milestones = configuration.scope.kind=="PRIORITIES" and bool(milestones)
    return (not select_milestones or decision["milestone_id"] in milestones
            or decision["project_id"] in configuration.scope.project_ids)


def matching_alerts(session,alerts,day,rule):
    payloads = {(a["project_id"],a["milestone_id"],a["blocker_id"],a["classification"]):a for a in alerts}
    matched = []
    for row in session.scalars(select(RiskAlert).filter_by(review_date=day,rule_version=rule,state="ACTIVE")):
        item = payloads.get((row.project_id,row.milestone_id,row.blocker_id,row.classification))
        if item and row.explanation==item["explanation"] and {
                (link.evidence_id,link.role,link.excerpt) for link in row.evidence_links}=={
                (link["evidence_id"],link["role"],link["excerpt"]) for link in item["evidence"]}:
            matched.append(row.id)
    return sorted(matched)


def build_facts(session,app,configuration,day,window):
    started = perf_counter()
    projects,milestones,label = selected_scope(session,configuration,day,window)
    if not projects:
        raise JobError("REPORT_SCOPE_NOT_FOUND",404)
    if len(projects)>100:
        raise JobError("REPORT_SCOPE_TOO_LARGE",422)
    project_ids = [p.id for p in projects]
    state = app.jobs.freshness(session,day=day)
    if state.monitoring!="CURRENT":
        raise JobError("REPORT_MONITORING_NOT_CURRENT",409,retryable=True)
    evaluation = RiskService(app.reader,app.settings).evaluate_in_session(session,day,window,project_ids=project_ids)
    decisions = [d for d in evaluation["decisions"] if selected_decision(configuration,milestones,d)]
    if len(decisions)>500:
        raise JobError("REPORT_SCOPE_TOO_LARGE",422)
    by_milestone = {d["milestone_id"]:d for d in decisions}
    milestone_keys = dict(session.execute(select(Milestone.id,Milestone.external_id).where(
        Milestone.project_id.in_(project_ids))).all())
    alerts = [a for a in evaluation["alerts"] if a["milestone_id"] is None or
              milestone_keys[a["milestone_id"]] in by_milestone]
    sources = Sources(session,app.settings.storage_directories[2],app.excluded_sources,day)
    findings,gaps,resolutions = [],[],[]
    priority_alerts = sorted((a for a in alerts if a["classification"] in HANDOVER),
        key=lambda a:(a["classification"]!="HIDDEN_HANDOVER_RISK",a["days_remaining"],
                      milestone_keys[a["milestone_id"]],a["blocker_id"]))
    for alert in priority_alerts:
        decision = by_milestone[milestone_keys[alert["milestone_id"]]]
        project,milestone = decision["project_id"],decision["milestone_id"]
        blocker = next(b for b in decision["blockers"] if b["blocker_id"]==alert["blocker_id"])
        matches = {(ref["evidence_id"],ref["role"],ref["excerpt"] or "") for ref in alert["evidence"]}
        citations = [ref for ref in decision["citations"] if (ref["evidence_id"],ref["role"],ref["quotation"]) in matches]
        roles = {item["role"] for item in citations}
        if not {"REGISTER_STATUS","BLOCKER_OPEN"} <= roles:
            raise JobError("REPORT_CITATIONS_INCOMPLETE",409)
        citations.extend({**item,"role":"RESPONSIBLE_OWNER"} for item in citations[:]
                         if item["role"]=="REGISTER_STATUS" and decision["responsible_owner_role"])
        refs = sources.references(citations,project,milestone)
        key = f"{milestone}/{blocker['blocker_id']}"
        findings.append(Finding(key=key,project_id=project,milestone_id=milestone,blocker_id=blocker["blocker_id"],
            classification=alert["classification"],decision_status=decision["decision_status"],issue=blocker["issue"],
            register_status=decision["original_register_status"],register_date=decision["register_update"],
            inspection_date=blocker["active_inspection_date"],planned_date=decision["planned_due_date"],
            revised_date=decision["revised_due_date"],deadline=alert["deadline"],days_remaining=alert["days_remaining"],
            owner_role=decision["responsible_owner_role"],refs=refs,actions=actions_for(key,decision["suggested_next_actions"])))

    for decision in decisions:
        project,milestone = decision["project_id"],decision["milestone_id"]
        register = [r for r in decision["citations"] if r["role"]=="REGISTER_STATUS"]
        notes = list(decision["missing_information"])
        if decision["upcoming_handover_flag"] and not decision["revised_due_date"]:
            notes.append("No verified revised handover date.")
        if decision["decision_status"]=="INSUFFICIENT_EVIDENCE":
            notes.append("Insufficient evidence to confirm the monitoring decision.")
        if not decision["responsible_owner_role"]:
            notes.append("Responsible owner role unverified. Confirm responsibility through the departmental process.")
        for note in dict.fromkeys(notes):
            gaps.append(Gap(project_id=project,milestone_id=milestone,reason=note,
                owner_role=decision["responsible_owner_role"],refs=sources.references(register,project,milestone)))
        for blocker in decision["blockers"]:
            if blocker["state"]!="RESOLVED":
                continue
            resolution = max((o for o in blocker["observations"] if o["classification"]=="RESOLVED"),
                             key=lambda o:(o["source"]["effective_date"],o["observation_id"]))
            source = resolution["source"]
            refs = [r for r in decision["citations"] if r["role"]=="BLOCKER_RESOLUTION" and
                    r["evidence_id"]==source["evidence_id"] and r["quotation"]==source["quotation"]]
            if not refs:
                raise JobError("REPORT_CITATIONS_INCOMPLETE",409)
            resolutions.append(Resolution(project_id=project,milestone_id=milestone,issue=blocker["issue"],
                date=source["effective_date"],refs=sources.references(refs,project,milestone)))

    finances = []
    for financial in evaluation["projects"]:
        project = financial["project_id"]
        refs = sources.references(financial["citations"],project)
        owner = financial["responsible_owner_role"]
        full_project = [d for d in evaluation["decisions"] if d["project_id"]==project]
        if owner:
            for d in full_project:
                if d["responsible_owner_role"]==owner:
                    found = [r for r in d["citations"] if r["role"]=="REGISTER_STATUS"]
                    refs.extend(sources.references([{**r,"role":"RESPONSIBLE_OWNER"} for r in found],project,d["milestone_id"]))
        progress = []
        for d in full_project:
            item = d["physical_progress"]
            if item:
                index, = sources.references([item["citation"]],project,d["milestone_id"])
                progress.append(Progress(milestone_id=d["milestone_id"],scope=item["scope"],percent=item["percent"],ref=index))
        proposed = ["Verify expenditure against the approved budget."] if (
            financial["coverage"]=="COMPLETE" and financial["overrun_rupees"]) else []
        if financial["coverage"]!="COMPLETE":
            gaps.append(Gap(project_id=project,reason=f"Financial coverage: {financial['coverage'].lower()}.",
                            owner_role=owner,refs=list(dict.fromkeys(refs))))
        amounts = {key:financial[key] for key in Amounts.model_fields}
        finances.append(Finance(**amounts,project_id=project,snapshot_id=financial["snapshot_id"],
            source_date=financial["source_date"],coverage=financial["coverage"],owner_role=owner,
            refs=list(dict.fromkeys(refs)),progress=progress,actions=actions_for(f"{project}/finance",proposed)))

    # All cited decisions, including unflagged milestones, support aggregate monitoring lineage.
    for d in decisions:
        sources.references([r for r in d["citations"] if r["role"]!="SUPPORTING_CONTEXT"],
                           d["project_id"],d["milestone_id"])
    summary = monitoring_summary([MilestoneDecision.model_validate(d) for d in decisions],
                                 [ProjectFinance.model_validate(f) for f in evaluation["projects"]])
    financial_totals = summary["financial_totals"]
    payload = BriefFacts(scope_label=label,project_ids=sorted(p.external_id for p in projects),
        milestones=summary["total_milestones"],upcoming=summary["upcoming_milestones"],
        hidden_green=summary["hidden_green_milestones"],insufficient=summary["decision_counts"].get("INSUFFICIENT_EVIDENCE",0),
        overdue=summary["overdue_milestones"],extraction_candidates=summary["review_candidates"],
        totals=Amounts.model_validate(financial_totals),totals_scope=financial_totals["totals_scope"],finances=finances,
        findings=findings,gaps=gaps,resolutions=sorted(resolutions,key=lambda r:(r.date,r.milestone_id),reverse=True),
        sources=list(sources.items.values()))
    return payload,project_ids,matching_alerts(session,alerts,day,evaluation["rule_version"]),state, \
        round((perf_counter()-started)*1000,3)
