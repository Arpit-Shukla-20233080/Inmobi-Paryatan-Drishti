import {useState} from "react";
import {useQueryClient} from "@tanstack/react-query";
import {Link} from "react-router";
import {ExternalLink,FileText,Sparkles,Wand2} from "lucide-react";
import {api} from "../../services/api";
import {triageProject} from "../../services/agentApi";
import {invalidateMonitoring,useEvidence,useMapData,useMilestone,useProject} from "../../services/queries";
import {Button,Dialog,ErrorState,FreshnessIndicator,InlineAlert,LoadingState,StatusBadge,formatMoney,formatPercent} from "../../components/ui";
import {contextLink} from "./model";
import {useReview} from "../../context";
import {assistantHref} from "../assistant/contracts";

export function sourcePosition(source) {
  return source.source_type==="CSV_ROW"?"Data row "+source.ordinal:"Page "+source.ordinal;
}

export function CitationList({citations=[],onEvidence}) {
  const unique=[...new Map(citations.filter(ref=>Number.isSafeInteger(ref.evidence_id)).map(ref=>[ref.evidence_id,ref])).values()];
  if(!unique.length) return <p className="muted">Source references unavailable.</p>;
  return <ul className="source-list">{unique.map(ref=><li key={ref.evidence_id}>
    <button type="button" onClick={()=>onEvidence(ref.evidence_id)}><FileText size={15}/><span>{ref.source_filename||ref.filename}
      <small>{sourcePosition(ref)} · {ref.source_effective_date||ref.effective_date||"Undated"}</small></span></button>
  </li>)}</ul>;
}

export function EvidenceDialog({id,date,onClose}) {
  const {riskWindow}=useReview();
  const query=useEvidence(id,date);
  const source=query.data?.data;
  const approvedId=Number.isSafeInteger(source?.document_id)&&source.document_id>0;
  const page=source?.source_type==="PDF_PAGE"&&Number.isSafeInteger(source.ordinal)?"#page="+source.ordinal:"";
  return <Dialog title="Source evidence" open={!!id} onClose={onClose} className="source-dialog">
    {query.isPending?<LoadingState label="Loading source metadata"/>:query.isError?<ErrorState error={query.error}/>:
      source&&<div className="source-detail"><h3>{source.source_filename}</h3>
        <p>{sourcePosition(source)} · {source.source_effective_date||"Undated"} · Document version {source.document_version}</p>
        {source.project_id&&<p>Project {source.project_id} {source.applicable_milestone_ids?.join(", ")}</p>}
        {source.quotation&&<blockquote>{source.quotation}</blockquote>}
        {source.fields&&<dl className="detail-grid">{Object.entries(source.fields).slice(0,16).map(([name,value])=>
          <div key={name}><dt>{name.replaceAll("_"," ")}</dt><dd>{value}</dd></div>)}</dl>}
        {approvedId&&<a href={api.defaults.baseURL+"/documents/"+source.document_id+"/content"+page}
          target="_blank" rel="noreferrer">Open original document <ExternalLink size={14}/></a>}
        {approvedId&&<p><Link to={contextLink("/evidence/"+id,{date,riskWindow,project:source.project_id,
          milestone:source.applicable_milestone_ids?.length===1?source.applicable_milestone_ids[0]:null})}>
          Open in evidence explorer</Link></p>}</div>}
  </Dialog>;
}

function Detail({label,value}) {
  return <div><dt>{label}</dt><dd>{value??"Unavailable"}</dd></div>;
}

export function FinancialFacts({record}) {
  return <dl className="detail-grid">
    <Detail label="Approved" value={formatMoney(record?.approved_rupees)}/>
    <Detail label="Expenditure" value={formatMoney(record?.spent_rupees)}/>
    <Detail label="Remaining" value={formatMoney(record?.remaining_rupees)}/>
    <Detail label="Utilization" value={formatPercent(record?.utilization_pct)}/>
    {record?.overrun_rupees>0&&<Detail label="Budget overrun" value={formatMoney(record.overrun_rupees)}/>}
  </dl>;
}

function currentScoped(envelope,reference) {
  return envelope&&reference&&envelope.review_date===reference.review_date
    && envelope.meta.source_revision===reference.meta.source_revision;
}

function MilestonePanel({milestone,params,generation,reference,onEvidence}) {
  const detail=useMilestone(milestone,params,generation);
  if(!milestone) return null;
  if(detail.isPending) return <LoadingState label="Loading milestone details"/>;
  if(detail.isError) return <ErrorState error={detail.error} retry={()=>detail.refetch()}/>;
  if(!currentScoped(detail.data,reference)) return <InlineAlert>Milestone evidence is updating.</InlineAlert>;
  const item=detail.data.data;
  return <div className="milestone-detail" aria-label="Selected milestone detail">
    <div className="detail-status"><StatusBadge status={item.original_register_status} label={item.original_register_status?undefined:"Register status unavailable"}/>
      <StatusBadge status={item.derived_monitoring_status}/><FreshnessIndicator status={detail.data.freshness_status}/></div>
    <dl className="detail-grid">
      <Detail label="Planned deadline" value={item.planned_due_date}/>
      <Detail label="Verified revised deadline" value={item.revised_due_date}/>
      <Detail label="Effective deadline" value={item.effective_due_date}/>
      <Detail label="Days remaining" value={item.days_remaining}/>
      <Detail label="Recorded owner role" value={item.responsible_owner_role}/>
      <Detail label="Evidence coverage" value={item.evidence_coverage_status?.replaceAll("_"," ").toLowerCase()}/>
    </dl>
    {item.blockers?.length>0&&<ul className="blocker-list" aria-label="Canonical blocker states">
      {item.blockers.map(blocker=><li key={blocker.blocker_id}><StatusBadge status={blocker.state}/> {blocker.issue}</li>)}
    </ul>}
    {item.missing_information?.length>0&&<InlineAlert>{item.missing_information.join(" ")}</InlineAlert>}
    <h4>Supporting evidence</h4><CitationList citations={item.source_citations} onEvidence={onEvidence}/>
  </div>;
}

export function TriageButton({id,date,onFinish}) {
  const [triaging,setTriaging]=useState(false);
  const reviewCtx=useReview();
  const client=useQueryClient();


  async function investigateAndStage() {
    if(!id) return;
    setTriaging(true);
    try {
      await triageProject(id,date);
      void client.invalidateQueries({queryKey:["api","/agent/actions"]});
      invalidateMonitoring(client);
      onFinish?.();
      reviewCtx?.setCopilotOpen?.(true);
    } catch {
      onFinish?.();
      reviewCtx?.setCopilotOpen?.(true);
    } finally {
      setTriaging(false);
    }
  }
  return <Button disabled={triaging} onClick={investigateAndStage}>
            <Wand2 size={14}/> {triaging?"Auditing & staging…":"AI Investigate & Stage Actions"}
          </Button>;
}

export default function ProjectPanel({selected,preferredMilestone,params,generation,reference,register,geographyKnown,onEvidence,onClose,origin}) {
  const [manual,setManual]=useState(null);
  const query=useProject(selected?.project_id,params,generation);
  const id=selected?.project_id;
  const firstPage=query.data?.data.milestones;
  const fullList=useMapData("/projects/"+encodeURIComponent(id)+"/milestones",params,
    {enabled:!!id&&firstPage?.next_offset!=null,generation});
  if(!selected) return null;
  if(query.isPending) return <section id="selected-project" className="selected-panel"><LoadingState label="Loading selected project"/></section>;
  if(query.isError) return <section id="selected-project" className="selected-panel"><ErrorState error={query.error} retry={()=>query.refetch()}/></section>;
  if(!currentScoped(query.data,reference)) return <InlineAlert>Project data is updating.</InlineAlert>;
  const project=query.data.data;
  const all=firstPage?.next_offset==null?firstPage?.items:currentScoped(fullList.data,reference)?fullList.data.data.items:[];
  const values=(all||[]).filter(item=>register==="ALL"||item.original_register_status===register);
  const preferred=values.find(m=>m.milestone_id===preferredMilestone);
  const active=values.find(m=>m.milestone_id===manual) || preferred ||
    values.find(m=>m.hidden_green_contradiction)||values.find(m=>m.upcoming_handover_flag)||values[0];
  const nav={date:params.review_date,riskWindow:params.risk_window_days,project:id,milestone:active?.milestone_id};
  return <section className="selected-panel" id="selected-project" aria-label="Selected project">
    <div className="section-head"><div><span className="eyebrow">{project.project_id}</span><h2>{project.name}</h2>
      <p>{project.district||"Location unrecorded"} · {selected.location?"District-level location":
        geographyKnown?"Unmapped · district unresolved":"Location precision unavailable"}</p></div>
      <Button onClick={onClose}>Close project</Button></div>
    <div className="selected-grid">
      <div><h3>Project finances</h3><FinancialFacts record={project.financial}/>
        {project.financial.financial_anomaly&&<StatusBadge status="FINANCIAL_ANOMALY"/>}
        <p className="muted">Financial coverage · {project.financial.coverage?.toLowerCase()||"unavailable"}</p>
        <nav aria-label="Selected project actions" className="context-actions">
          <TriageButton id={id} date={params.review_date}/>
          <Link to={contextLink("/projects/"+encodeURIComponent(id),nav)}>View project details</Link>
          <Link to={contextLink("/risks",nav)}>Open Risk Radar context</Link>
          <Link to={assistantHref(nav,{...nav,preset:"explain",from:origin})}><Sparkles size={14}/> Open full AI Workbench</Link>
        </nav></div>
      <div><h3>Milestone monitoring <small>· {project.milestone_count} in project</small></h3>
        {active?<><label className="milestone-choice">Selected milestone
          <select value={active.milestone_id} onChange={event=>setManual(event.target.value)}>
            {values.map(item=><option key={item.milestone_id} value={item.milestone_id}>
              {item.milestone_id} · {item.milestone_name||"Unnamed milestone"}</option>)}
          </select></label>
          <MilestonePanel milestone={active.milestone_id} params={params} generation={generation} reference={reference} onEvidence={onEvidence}/>
          </>:<p className="muted">{firstPage?.next_offset!=null&&fullList.isPending?"Loading project milestones…":"Milestones unavailable for this selection."}</p>}
      </div>
    </div>
  </section>;
}
