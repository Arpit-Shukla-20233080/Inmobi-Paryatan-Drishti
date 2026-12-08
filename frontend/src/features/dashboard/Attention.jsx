import {Link} from "react-router";
import {useInvestigation,projectPath} from "../investigation/navigation";
import {StatusComparison} from "../investigation/Timeline";
import {InterventionButton} from "../investigation/InterventionButton";
import {AlertTriangle,CalendarDays,MapPin} from "lucide-react";
import {useProjectFinancial} from "../../services/queries";
import {Button,Card,FreshnessIndicator,InlineAlert,LoadingState,SectionHeader,StatusBadge} from "../../components/ui";
import {CitationList,FinancialFacts} from "./ProjectPanel";

export const riskKey=risk=>[risk.classification,risk.project_id,risk.milestone_id,risk.blocker_id,risk.risk_id].join("|");

export function Priority({alerts,freshness,onFocus,onEvidence,unavailable,loading}) {
  const view=useInvestigation();
  return <Card className="priority-card" id="priority" aria-label="Priority Risk Radar">
    <SectionHeader title="Priority Risk Radar" description="Confirmed upcoming handovers"
      action={<FreshnessIndicator status={freshness}/>}/>
    {unavailable?<InlineAlert>Priority alerts unavailable for this revision.</InlineAlert>:loading?<LoadingState label="Loading priority alerts"/>:
      alerts.length===0?<p className="panel-empty">No confirmed upcoming handover risks in this view.</p>:
      <div className="alert-cards">{alerts.map(risk=><article key={riskKey(risk)} className="attention-item"
        data-category={risk.classification} aria-label={risk.milestone_id+" priority alert"}>
        <div className="detail-status"><StatusBadge status={risk.classification}/>
          <StatusBadge status={risk.original_register_status} label={risk.original_register_status?undefined:"Register status unavailable"}/></div>
        <h3>{risk.milestone_id}</h3>
        <p className="risk-deadline"><CalendarDays size={15}/> Due {risk.deadline||"unavailable"} <strong>· {risk.days_remaining??"—"} days</strong></p>
        <p className="risk-explanation">{risk.explanation}</p>
        <p className="muted">Recorded owner · {risk.owner_role||"Unavailable"}</p>
        <StatusComparison status={risk.original_register_status} derived={risk.classification} refs={risk.citations} project={risk.project_id} milestone={risk.milestone_id}/>
        <Link to={view.link(projectPath(risk.project_id),{tab:"precedents",milestone_id:risk.milestone_id})}>Inspect precedents</Link> · <Link to={view.link(projectPath(risk.project_id),{tab:"simulator",milestone_id:risk.milestone_id})}>Simulate delay</Link>
        {risk.classification==="HIDDEN_HANDOVER_RISK"&&<InterventionButton key={[risk.project_id,risk.milestone_id,view.date].join("/")} project={risk.project_id} milestone={risk.milestone_id} date={view.date} item={{action_type:"ESCALATION_NOTICE",title:"Clause 44 notice",rationale:risk.explanation}}/>}
        <CitationList citations={risk.citations} onEvidence={onEvidence}/>
        <Button onClick={()=>onFocus(risk.project_id,risk.milestone_id)}><MapPin size={15}/> Focus {risk.project_id}</Button>
      </article>)}</div>}
  </Card>;
}

function FinancialAnomaly({risk,date,generation,reference,onFocus,onEvidence}) {
  const query=useProjectFinancial(risk.project_id,date,generation);
  const current=query.data?.review_date===date&&query.data?.meta.source_revision===reference?.meta.source_revision;
  const record=current?query.data?.data:null;
  return <article className="financial-attention" aria-label={risk.project_id+" financial anomaly"}>
    <div className="section-head"><h3>{risk.project_id}</h3><StatusBadge status="FINANCIAL_ANOMALY"/></div>
    {record?<FinancialFacts record={record}/>:query.isError?<InlineAlert>Financial record unavailable.</InlineAlert>:
      <p className="muted">Financial record updating.</p>}
    {record?.physical_progress?.map((observation,index)=>
      <p className="muted" key={index}>{observation.percent}% physical progress · {observation.scope.toLowerCase()} scope
        {observation.citation?.evidence_id&&<button type="button" className="link-button" onClick={()=>onEvidence(observation.citation.evidence_id)}>View progress source</button>}</p>)}
    <CitationList citations={record?.citations||risk.citations} onEvidence={onEvidence}/>
    <Button onClick={()=>onFocus(risk.project_id,null)}>Focus {risk.project_id}</Button>
  </article>;
}

export function Attention({financials,review,summary,date,generation,reference,onFocus,onEvidence,unavailable}) {
  return <div className="attention-lower">
    <Card className="analytics-card" id="financial-attention">
      <SectionHeader title="Financial attention" description="Budget anomalies in this project view"/>
      {unavailable?<p className="panel-empty">Financial alerts unavailable.</p>:financials.length?
        financials.map(risk=><FinancialAnomaly key={riskKey(risk)} risk={risk} date={date} generation={generation}
          reference={reference} onFocus={onFocus} onEvidence={onEvidence}/>):
        <p className="panel-empty">No financial anomalies in this view.</p>}
    </Card>
    <Card className="analytics-card" id="review-attention">
      <SectionHeader title="Evidence review" description="Portfolio-wide extraction queue"
        action={<span className="metric-icon tone-gray"><AlertTriangle size={17}/></span>}/>
      <p className="review-count"><strong>{summary?.review_candidates??"—"}</strong> extraction candidates</p>
      <p className="muted">{summary?.decision_counts?.INSUFFICIENT_EVIDENCE??"—"} milestone decisions have insufficient evidence.</p>
      {review.length>0&&<details className="review-details"><summary>View candidate source references</summary>
        <ul>{review.map((candidate,index)=><li key={candidate.attempt_id+"-"+index}>
          {(candidate.milestone_ids||[]).join(", ")} · {candidate.reason.replaceAll("_"," ").toLowerCase()}
          {candidate.evidence_id&&<button type="button" className="link-button" onClick={()=>onEvidence(candidate.evidence_id)}>
          Evidence {candidate.evidence_id}</button>}</li>)}</ul></details>}
    </Card>
  </div>;
}

export function Timeline({alerts,window,onFocus,unavailable}) {
  const ordered=[...alerts].sort((a,b)=>(a.days_remaining??Infinity)-(b.days_remaining??Infinity));
  return <Card className="analytics-card deadline-card" id="handover-deadlines">
    <SectionHeader title="Upcoming handover deadlines" description={"Confirmed risks in the inclusive "+window+"-day review window"}/>
    {unavailable?<p className="panel-empty">Applicable deadlines unavailable.</p>:ordered.length===0?
      <p className="panel-empty">No confirmed handover deadlines match this view.</p>:
      <ol className="timeline">{ordered.map(risk=><li key={riskKey(risk)}>
        <div><button className="link-button" type="button" onClick={()=>onFocus(risk.project_id,risk.milestone_id)}>{risk.milestone_id}</button>
          <StatusBadge status={risk.classification}/>
          {risk.citations?.some(citation=>citation.role==="BLOCKER_OPEN"&&citation.association_status==="VERIFIED")&&
            <small className="muted">Verified open blocker</small>}</div>
        <div className="timeline-date"><span>{risk.deadline||"Date unavailable"}</span><strong>{risk.days_remaining==null?"—":risk.days_remaining+" days"}</strong></div>
      </li>)}</ol>}
  </Card>;
}
