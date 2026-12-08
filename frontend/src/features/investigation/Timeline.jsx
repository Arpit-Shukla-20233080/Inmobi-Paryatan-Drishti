import {Card,InlineAlert,SectionHeader,StatusBadge} from "../../components/ui";
import {Facts,SourceLink,SourceList,readable,sourceDate,uniqueSources} from "./shared";

export function datedObservations(history,cutoff) {
  return (history.observations||[]).filter(item=>{
    const date=sourceDate(item.source);
    return date&&date<=cutoff&&item.milestone_id===history.milestone_id;
  }).sort((a,b)=>sourceDate(a.source).localeCompare(sourceDate(b.source))||a.observation_id-b.observation_id);
}

export function blockerEvents(history,cutoff) {
  let prior=null;
  return datedObservations(history,cutoff).map(item=>{
    const date=sourceDate(item.source);
    const conflict=history.conflicting_observation_ids?.includes(item.observation_id);
    const title=conflict?"Conflicting observation":item.classification==="RESOLVED"?"Explicit resolution":
      item.classification==="OPEN"?(prior==="RESOLVED"?"Blocker reopened":prior==="OPEN"?"Repeated open observation":"Blocker opening"):"Inspection observation";
    if(!conflict&&["OPEN","RESOLVED"].includes(item.classification)) prior=item.classification;
    return {key:"observation-"+item.observation_id,date,title,text:item.source.quotation,
      refs:[item.source,...(item.supporting_sources||[])].filter(ref=>sourceDate(ref)&&sourceDate(ref)<=cutoff),
      conflict,scope:history.milestone_id};
  });
}

export function Timeline({events,project}) {
  if(!events.length) return <p className="muted">No eligible events in this review.</p>;
  const ordered=[...events].sort((a,b)=>(a.date||"9999").localeCompare(b.date||"9999"));
  return <ol className="invest-timeline">{ordered.map(event=><li key={event.key} data-derived={!!event.derived}>
    <div className="event-heading"><span>{event.derived?"Monitoring evaluation":"Source event"}</span>
      <time dateTime={event.date||undefined}>{event.date||"Undated"}</time></div>
    <h4>{event.title}</h4><p className="muted">{event.scope}</p>
    {event.text&&(event.derived?<p>{event.text}</p>:<blockquote>{event.text}</blockquote>)}
    <SourceList refs={event.refs} project={project} milestone={event.scope}/>
  </li>)}</ol>;
}

export function BlockerHistory({histories,cutoff}) {
  if(!histories.length) return <Card><SectionHeader title="Canonical blocker history"/><p>No applicable canonical blockers.</p></Card>;
  return <div className="invest-stack">{histories.map(history=>{
    const gaps=[["Later observations outside cutoff",history.later_observation_ids],["Undated observations",history.undated_observation_ids],
      ["Unresolved observations",history.unresolved_observation_ids],["Pending reconciliation",history.pending_reconciliation_ids]];
    return <Card key={history.blocker_id} className="invest-blocker" aria-label={"Blocker "+history.blocker_id}>
      <SectionHeader title={history.issue} description={"Canonical blocker "+history.blocker_id+" · "+history.milestone_id}
        action={<StatusBadge status={history.state}/>}/>
      {history.conflicting_observation_ids?.length>0&&<InlineAlert>Conflicting observations share a source date. Both statements are retained.</InlineAlert>}
      {gaps.some(([,ids])=>ids?.length>0)&&<ul className="invest-gaps">{gaps.filter(([,ids])=>ids?.length>0)
        .map(([label,ids])=><li key={label}>{label} · {ids.length}</li>)}</ul>}
      <Timeline events={blockerEvents(history,cutoff)} project={history.project_id}/>
    </Card>;
  })}</div>;
}

export function milestoneEvents(decision,histories) {
  const references=uniqueSources(decision.source_citations);
  const scoped=histories.filter(history=>history.milestone_id===decision.milestone_id);
  const events=scoped.flatMap(history=>blockerEvents(history,decision.review_date));
  const used=new Set(events.flatMap(event=>event.refs.map(ref=>ref.evidence_id)));
  const factEvents=references.filter(ref=>sourceDate(ref)&&sourceDate(ref)<=decision.review_date&&
    (ref.source_type==="CSV_ROW"||!used.has(ref.evidence_id))).map(ref=>({
    key:"source-"+ref.evidence_id,date:sourceDate(ref),title:ref.source_type==="CSV_ROW"?"Register snapshot":"Inspection observation",
    scope:decision.milestone_id,text:ref.quotation,refs:[ref],
  }));
  return [...factEvents,...events,{key:"evaluation",date:decision.review_date,title:readable(decision.derived_monitoring_status),
    scope:decision.milestone_id,text:decision.reasons?.join(" "),refs:references,derived:true}];
}

export function StatusComparison({status,derived,referenceDate,refs,explanation,project,milestone,risk}) {
  const register=(refs||[]).find(ref=>ref.source_type==="CSV_ROW"&&ref.role==="REGISTER_STATUS")
    ||(refs||[]).find(ref=>ref.source_type==="CSV_ROW");
  const inspection=(refs||[]).find(ref=>ref.source_type==="PDF_PAGE"&&ref.role==="BLOCKER_OPEN")
    ||(refs||[]).find(ref=>ref.source_type==="PDF_PAGE");
  return <section className="invest-comparison" aria-label="Original versus derived status">
    <div><h3>Original register</h3>
      {status?<StatusBadge status={status}/>:<p>Register status unavailable.</p>}
      <Facts values={[["Register-effective date",sourceDate(register)||referenceDate]]}/>
      {register&&<SourceLink source={register} project={project} milestone={milestone} risk={risk}/>}
    </div>
    <div><h3>Derived monitoring</h3><StatusBadge status={derived}/>
      <Facts values={[["Applicable inspection date",sourceDate(inspection)]]}/>
      {inspection?.quotation&&<blockquote>{inspection.quotation}</blockquote>}
      {explanation&&<p>{explanation}</p>}
      {inspection&&<SourceLink source={inspection} project={project} milestone={milestone} risk={risk}/>}
    </div>
  </section>;
}

