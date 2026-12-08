import {Link} from "react-router";
import {FileText} from "lucide-react";
import {ErrorState,FreshnessIndicator,LoadingState,StatusBadge,formatMoney,formatPercent} from "../../components/ui";
import {positiveId,useInvestigation,WINDOWS} from "./navigation";

export const readable=value=>value?String(value).replaceAll("_"," ").toLowerCase():"Unavailable";
export const sourceDate=source=>source?.source_effective_date||source?.effective_date||null;
export const sourcePosition=source=>(source.source_type==="CSV_ROW"?"Data row ":source.source_type==="PDF_PAGE"?"Page ":"Report ")+source.ordinal;
const integers=new Intl.NumberFormat("en-IN");
export const exactMoney=value=>Number.isSafeInteger(value)?"₹"+integers.format(value):"Unavailable";

export function WorkspaceMeta({envelope,date,children}) {
  return <div className="invest-actions"><span className="synthetic"><span/>Synthetic data</span>
    <span className="invest-date">As of {date}</span>
    {envelope&&<FreshnessIndicator status={envelope.freshness_status}/>}
    {children}</div>;
}

export function QueryState({query,label,missing="Record unavailable"}) {
  if(query.isPending) return <LoadingState label={label}/>;
  if(query.error?.status===404) return <div className="feedback error" role="alert"><strong>{query.error.routeMissing?"This feature is unavailable on this server":missing}</strong><p>{query.error.message}</p></div>;
  return <ErrorState error={query.error} retry={()=>query.refetch()}/>;
}

export function Facts({values}) {
  return <dl className="detail-grid invest-facts">{values.map(([label,value])=><div key={label}>
    <dt>{label}</dt><dd>{value??"Unavailable"}</dd></div>)}</dl>;
}

export function WindowFilter({value,onChange}) {
  const options=[...new Set([...WINDOWS,value])].sort((a,b)=>a-b);
  return <label>Risk window<select value={value} onChange={e=>onChange(Number(e.target.value))}>
    {options.map(days=><option key={days} value={days}>{days} days</option>)}</select></label>;
}

export function uniqueSources(refs) {
  return [...new Map((refs||[]).filter(ref=>positiveId(ref.evidence_id)).map(ref=>[ref.evidence_id,ref])).values()];
}

export function SourceLink({source,project,milestone,risk,label}) {
  const {link}=useInvestigation();
  if (!positiveId(source?.evidence_id)) return null;
  return <Link className="invest-source" to={link("/evidence/"+source.evidence_id,{
    project_id:project||source.project_id,milestone_id:milestone,risk_id:risk,role:source.role,
  })}><FileText size={16} aria-hidden="true"/><span>{label||source.source_filename||source.filename||"Original evidence"}
    <small>{sourcePosition(source)} · {sourceDate(source)||"Undated"}{source.role?" · "+readable(source.role):""}</small></span></Link>;
}

export function SourceList({refs,project,milestone,risk}) {
  const sources=uniqueSources(refs);
  if(!sources.length) return <p className="muted">Source references unavailable.</p>;
  return <ul className="invest-sources">{sources.map(ref=><li key={ref.evidence_id}>
    <SourceLink source={ref} project={project} milestone={milestone} risk={risk}/></li>)}</ul>;
}

export function StateLabels({values,empty="Unavailable"}) {
  const states=[...new Set(values.filter(Boolean))];
  return states.length?<div className="invest-labels">{states.map(state=><StatusBadge key={state} status={state}/>)}</div>:<span>{empty}</span>;
}

export function Money({value}) {
  return <span tabIndex={Number.isSafeInteger(value)?0:undefined} aria-label={Number.isSafeInteger(value)?exactMoney(value):undefined} title={exactMoney(value)}>{value===null?"Not recorded":value===undefined?"Unavailable":formatMoney(value)}</span>;
}

export function freshTogether(a,b) {
  return !!a&&!!b&&a.review_date===b.review_date&&a.meta?.source_revision===b.meta?.source_revision;
}


export function Utilization({value}) {
  if(value==null)return value===null?"Not recorded":"Unavailable";
  return <span className="utilization">{formatPercent(value)}<progress aria-label="Budget utilization" value={Math.max(0,Number(value))} max={Math.max(100,Number(value))}/></span>;
}
