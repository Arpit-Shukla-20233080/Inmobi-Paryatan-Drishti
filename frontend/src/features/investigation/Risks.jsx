import {Systemic} from "./Intelligence";
import {Link} from "react-router";
import {Activity,AlertTriangle,CalendarCheck,CircleHelp,Clock,ShieldAlert,Wallet} from "lucide-react";
import {Button,Card,EmptyState,InlineAlert,LoadingState,MetricCard,PageHeader,Pagination,SectionHeader,StatusBadge,Table} from "../../components/ui";
import {useDashboard,useMapData,useRead} from "../../services/queries";
import {pageSlice,previewKey} from "./data";
import {positiveId,projectPath,useInvestigation} from "./navigation";
import {Facts,QueryState,SourceList,WindowFilter,WorkspaceMeta,freshTogether,readable,sourceDate} from "./shared";
import {StatusComparison} from "./Timeline";
import {assistantHref} from "../assistant/contracts";
import "./investigation.css";

const classifications=[
  ["HIDDEN_HANDOVER_RISK","Hidden handover risks"],["OTHER_HANDOVER_RISK","Other handover risks"],
  ["FINANCIAL_ANOMALY","Financial anomalies"],["OVERDUE_MILESTONE","Overdue milestones"],["UNVERIFIED_EVIDENCE","Unverified evidence"],
];
const categoryNames=new Set(classifications.map(([value])=>value));
export const lifecycle=state=>({PREVIEW:"Read-only evaluation",ACTIVE:"Published active",SUPERSEDED:"Superseded alert",CLOSED:"Closed alert"}[state]||readable(state));
export const recordedWindow=risk=>Number(/\/w(\d+)$/.exec(risk?.rule_version||"")?.[1])||null;

export function selectRisk(items,search) {
  const project=search.get("project_id"), milestone=search.get("milestone_id"),kind=search.get("classification"), blocker=search.get("blocker_id");
  if(!kind&&!milestone) return null;
  return items.find(item=>(!project||item.project_id===project)&&(!milestone||item.milestone_id===milestone)&&
    (!kind||item.classification===kind)&&(!blocker||item.blocker_id===positiveId(blocker)))||null;
}

function RiskDetail({risk,envelope,date,archived=false}) {
  const {params,link,riskWindow}=useInvestigation();
  const scoped={project_id:risk.project_id,milestone_id:risk.milestone_id};
  const decision=useRead("/milestones/"+encodeURIComponent(risk.milestone_id||""),{...params,project_id:risk.project_id},{
    enabled:!archived&&!!risk.milestone_id,generation:envelope?.data_revision,
  });
  const milestone=freshTogether(envelope,decision.data)?decision.data?.data:null;
  const blockage=risk.citations?.find(ref=>ref.role==="BLOCKER_OPEN"&&ref.association_status==="VERIFIED");
  const register=risk.citations?.find(ref=>ref.role==="REGISTER_STATUS");
  return <Card aria-label="Selected risk" className="invest-risk-detail">
    <SectionHeader title={risk.milestone_id||risk.project_id} description={lifecycle(risk.state)}
      action={<StatusBadge status={risk.classification}/>}/>
    {risk.milestone_id&&<StatusComparison status={risk.original_register_status} derived={risk.classification}
      refs={risk.citations} explanation={risk.explanation} project={risk.project_id} milestone={risk.milestone_id} risk={risk.risk_id}/>}
    {!risk.milestone_id&&<p>{risk.explanation}</p>}
    <Facts values={[
      ["Project",risk.project_id],["Milestone",risk.milestone_id],["Monitoring decision",readable(risk.decision_status||risk.classification)],
      ["Effective deadline",risk.deadline],["Days remaining",risk.days_remaining],["Recorded owner",risk.owner_role],
      ["Canonical blocker",risk.blocker_id],["Evidence coverage",readable(risk.coverage)],["Evaluation date",risk.review_date],
      ["Evidence freshness",archived?"Historical record":readable(envelope?.freshness_status)],
    ]}/>
    {risk.classification==="HIDDEN_HANDOVER_RISK"&&blockage&&<section className="invest-rule"><h3>How the rule applies</h3>
      <ul><li>Register {risk.original_register_status} · {sourceDate(register)||"Date unavailable"}</li>
        <li>Verified inspection observation · {sourceDate(blockage)||"Undated"}</li>
        <li>Effective deadline {risk.deadline||"unavailable"} · {risk.days_remaining??"unavailable"} days within the {recordedWindow(risk)}-day review window</li>
        <li>The applicable evaluation identifies the blocker as open.</li></ul>
      <blockquote className="invest-quote">{blockage.quotation}</blockquote></section>}
    {risk.suggested_next_actions?.length>0&&<section><h3>Suggested next actions</h3><ul className="invest-bullets">
      {risk.suggested_next_actions.map(action=><li key={action}>{action}</li>)}</ul></section>}
    {milestone?.missing_information?.length>0&&<InlineAlert>{milestone.missing_information.join(" ")}</InlineAlert>}
    {!archived&&decision.isError&&<InlineAlert>Additional milestone coverage is unavailable.</InlineAlert>}
    <h3>Exact evidence</h3><SourceList refs={risk.citations} project={risk.project_id} milestone={risk.milestone_id} risk={risk.risk_id}/>
    <div className="invest-actions">
      <Link className="button" to={link(projectPath(risk.project_id),{...scoped,tab:risk.milestone_id?"milestones":"overview"})}>Open project {risk.milestone_id?"milestone":"intelligence"}</Link>
      {risk.milestone_id&&<Link to={link(projectPath(risk.project_id),{...scoped,tab:"evidence"})}>Compare project sources</Link>}
      {risk.classification==="FINANCIAL_ANOMALY"&&<Link to={link("/financials",{project_id:risk.project_id})}>Inspect financial snapshot</Link>}
      {!archived&&risk.milestone_id&&["HIDDEN_HANDOVER_RISK","OTHER_HANDOVER_RISK"].includes(risk.classification)&&
        <Link to={link("/reports",{tab:"create",scope:"priorities",milestone_id:risk.milestone_id,risk_id:risk.risk_id})}>Create focused brief</Link>}
      <Link to={assistantHref({date,riskWindow},{project:risk.project_id,milestone:risk.milestone_id,
        preset:"explain",from:"risks",risk:risk.risk_id})}>AI Assistant</Link>
    </div>
  </Card>;
}

export default function Risks() {
  const {date,riskWindow,params,search,set,link}=useInvestigation();
  const project=search.get("project_id"), category=search.get("category"), view=search.get("view");
  const id=positiveId(search.get("risk_id"));
  const handovers=category==="HANDOVERS";
  const summary=useDashboard(params);
  const list=useMapData("/risks",{...params,...(project?{project_id:project}:{}),
    ...(categoryNames.has(category)?{risk_type:category}:{})},
    {generation:summary.data?.data_revision,enabled:!!summary.data||summary.isError});
  const candidates=useMapData("/review-candidates",{...params,...(project?{project_id:project}:{})},
    {generation:summary.data?.data_revision,enabled:view==="candidates"&&(!!summary.data||summary.isError)});
  const persisted=useRead("/risks/"+id,{}, {enabled:!!id,generation:summary.data?.data_revision});
  const stored=persisted.data?.data;
  const historical=stored&&["CLOSED","SUPERSEDED"].includes(stored.state);
  const sameDate=stored?.review_date===date&&recordedWindow(stored)===riskWindow;
  const archivedContext=stored&&!sameDate;
  const all=list.data?.data.items||[];
  const rows=handovers?all.filter(item=>["HIDDEN_HANDOVER_RISK","OTHER_HANDOVER_RISK"].includes(item.classification)):all;
  const ordered=[...rows].sort((a,b)=>(a.days_remaining??Infinity)-(b.days_remaining??Infinity));
  const page=pageSlice(ordered,Number(search.get("page"))||1,10);
  const focused=id?(sameDate?stored:null):selectRisk(rows,search);
  const selectedEnvelope=id?persisted.data:list.data;
  const data=(summary.data?.lastPublished||summary.data)?.data;
  const metrics=[
    ["Confirmed upcoming handovers",data?.upcoming_milestones,CalendarCheck,"HANDOVERS"],
    ["Hidden GREEN contradictions",data?.hidden_green_milestones,ShieldAlert,"HIDDEN_HANDOVER_RISK"],
    ["Other upcoming handovers",data?.other_upcoming_milestones,Activity,"OTHER_HANDOVER_RISK"],
    ["Open canonical blockers",data?.open_blockers,AlertTriangle,null],
    ["Overdue milestones",data?.overdue_milestones,Clock,"OVERDUE_MILESTONE"],
    ["Projects over budget",data?.financial_anomalies,Wallet,"FINANCIAL_ANOMALY"],
    ["Insufficient-evidence decisions",data?.decision_counts.INSUFFICIENT_EVIDENCE,CircleHelp,"UNVERIFIED_EVIDENCE"],
  ];
  function selectCategory(next) {
    set({category:next,view:null,page:null,risk_id:null,milestone_id:null,classification:null,blocker_id:null});
  }
  const columns=[
    {key:"scope",label:"Project and milestone",render:r=><><button className="link-button" onClick={()=>set({inspect:r.project_id,inspectMilestone:r.milestone_id})}>{r.project_id}</button><small>{r.milestone_id||"Project-level"}</small></>},
    {key:"classification",label:"Alert classification",render:r=><StatusBadge status={r.classification}/>},
    {key:"register",label:"Register status",render:r=>r.original_register_status?<StatusBadge status={r.original_register_status}/>:"Unavailable"},
    {key:"deadline",label:"Effective deadline",render:r=><>{r.deadline||"Unavailable"}<small>{r.days_remaining==null?"":r.days_remaining<0?Math.abs(r.days_remaining)+" days overdue":r.days_remaining+" days left"}</small></>},
    {key:"lifecycle",label:"Lifecycle",render:r=>lifecycle(r.state)},
    {key:"open",label:"Investigation",render:r=><Link to={link("/risks",{project_id:r.project_id,category,
      risk_id:r.risk_id,milestone_id:r.milestone_id,classification:r.classification,blocker_id:r.blocker_id})}
      aria-label={"Investigate "+(r.milestone_id||r.project_id)+" "+readable(r.classification)}>Inspect</Link>},
  ];
  if(search.get("tab")==="systemic")return <div className="invest"><Link to={link("/risks")}>Applicable alerts</Link><Systemic/></div>;
  const differentProject=focused&&project&&focused.project_id!==project;
  return <div className="invest">
    <PageHeader title="Risk Radar" description={riskWindow+"-day inclusive handover window · deterministic monitoring"}>
      <WorkspaceMeta envelope={summary.data} date={date}/>
    </PageHeader>
    <Link className="button" to={link("/risks",{tab:"systemic"})}>Systemic Pattern Radar</Link>
    <div className="invest-metrics">{metrics.filter((_,i)=>[0,1,3,4].includes(i)).map(([label,value,icon,key])=><MetricCard key={label} label={label} value={value}
      icon={icon} active={category===key} onClick={key?()=>selectCategory(key):undefined}/>)}</div>
    <div className="risk-shortcuts">{metrics.filter((_,i)=>[2,5,6].includes(i)).map(([label,value,,key])=><Button key={key} aria-pressed={category===key} onClick={()=>selectCategory(key)}>{label} · {value??"—"}</Button>)}</div>
    {summary.isError&&<QueryState query={summary}/>}
    {summary.data?.lastPublished&&<InlineAlert>Portfolio totals show the last published monitoring revision.</InlineAlert>}
    <Card className="invest-filters" aria-label="Risk filters">
      <label>Alert classification<select value={category||""} onChange={e=>selectCategory(e.target.value)}>
        <option value="">All alerts</option><option value="HANDOVERS">All confirmed handovers</option>
        {classifications.map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>
      <WindowFilter value={riskWindow} onChange={days=>set({risk_window_days:days,risk_id:null,page:null})}/>
      {project&&<div className="invest-actions"><strong>{project}</strong><Button onClick={()=>set({project_id:null,risk_id:null,milestone_id:null,classification:null,blocker_id:null,page:null})}>Clear project</Button></div>}
      <Button aria-pressed={view==="candidates"} onClick={()=>set({view:view==="candidates"?null:"candidates"})}>Extraction review candidates</Button>
      <Button aria-pressed={view==="archive"} onClick={()=>set({view:view==="archive"?null:"archive"})}>Find archived alert</Button>
    </Card>
    <p className="muted">Portfolio counts include hidden GREEN within confirmed handovers. Extraction candidates have their own review queue.</p>
    {view==="archive"&&<Card><SectionHeader title="Open a saved alert" description="Look up a persisted alert through its stable numeric ID."/>
      <form className="invest-actions" onSubmit={event=>{event.preventDefault();const value=new FormData(event.currentTarget).get("alert_id");
        const next=positiveId(value);if(next)set({risk_id:next,project_id:null,milestone_id:null,classification:null,blocker_id:null});}}>
        <label>Saved alert ID <input name="alert_id" type="number" min="1" step="1" required/></label><button type="submit" className="button">Open saved alert</button>
      </form></Card>}
    {id&&persisted.isError&&<QueryState query={persisted} missing="Saved alert not found"/>}
    {id&&persisted.isPending&&<LoadingState label="Loading saved alert"/>}
    {archivedContext&&<InlineAlert>The saved alert uses {stored.review_date} and a {recordedWindow(stored)}-day window. <Link
      to={link("/risks",{risk_id:id,review_date:stored.review_date,risk_window_days:recordedWindow(stored),project_id:stored.project_id})}>Open its original review</Link></InlineAlert>}
    {differentProject&&<InlineAlert>The selected alert belongs to another project.</InlineAlert>}
    {focused&&!differentProject&&<RiskDetail key={previewKey(focused)} risk={focused} envelope={selectedEnvelope} date={date} archived={historical}/>}
    {view==="candidates"?<Card><SectionHeader title="Extraction review candidates" description="Uncertainty remains separate from canonical blockers and published alerts"/>
      {candidates.isError||candidates.isPending?<QueryState query={candidates} label="Loading extraction candidates"/>:
        <><p><strong>{candidates.data.data.items.length}</strong> candidate records in this scope</p>
          <ul className="invest-list">{candidates.data.data.items.map((item,index)=><li key={item.attempt_id+"-"+index}>
            {readable(item.reason)} · {item.milestone_ids.join(", ")||"Unresolved milestone"}
            {item.evidence_id&&<Link to={link("/evidence/"+item.evidence_id)}>Open evidence {item.evidence_id}</Link>}</li>)}</ul></>}
    </Card>:<Card><SectionHeader title="Applicable alerts" description="Published matches and read-only evaluations for the selected date"/>
      {list.isError||list.isPending?<QueryState query={list} label="Loading alerts"/>:!rows.length?<EmptyState title="No alerts match this review"/>:
        <><Table caption={rows.length+" applicable alerts"} columns={columns} rows={page.items} getKey={previewKey}/>
          <Pagination page={page} onChange={offset=>set({page:1+offset/page.limit})}/></>}
    </Card>}
  </div>;
}

