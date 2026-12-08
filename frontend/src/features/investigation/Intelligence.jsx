import {useState} from "react";
import {useQuery} from "@tanstack/react-query";
import {Link} from "react-router";
import {Card} from "../../components/ui";
import {officerRequest} from "../../services/api";
import {languages} from "../../lib/workspaceLanguage";
import {RequestState} from "../../components/RequestState";
import {Meter} from "../../components/VerificationMeter";
import {projectPath, useInvestigation} from "./navigation";
import {exactMoney} from "./shared";
import {InterventionButton} from "./InterventionButton";
export {InterventionButton} from "./InterventionButton";
export {Systemic} from "./Systemic";

export function ProjectIntelligence({tab,project,milestone,items,select}){
  const view=useInvestigation();
  const [days,setDays]=useState(14);
  const simulation=tab==="simulator";
  const path=simulation?projectPath(project)+"/simulate-delay":"/precedents/advise";
  const body=simulation?{milestone_id:milestone,delay_days:days,review_date:view.date}:
    {project_id:project,milestone_id:milestone,language:view.language??"en",review_date:view.date};
  const query=useQuery({queryKey:["api",path,body],enabled:!!milestone,staleTime:30000,
    queryFn:({signal})=>officerRequest(path,{body,signal})});
  const d=query.data?.data;
  return <Card><h2>{simulation?"Delay simulator":"Precedent advice"}</h2>
    <label>Scenario milestone<select value={milestone??""} onChange={e=>select(e.target.value)}>{items.map(m=><option key={m.milestone_id}>{m.milestone_id}</option>)}</select></label>
    {simulation&&<><label>Additional delay<select value={days} onChange={e=>setDays(Number(e.target.value))}>{[7,14,21,30,45].map(n=><option key={n} value={n}>+{n} days</option>)}</select></label>
      <p>Scenario assumption: 0.5% per commenced week, capped at 10%. Contract conditions and evidence require officer review.</p></>}
    {!milestone?<p>No applicable milestone.</p>:<RequestState query={query}/>}
    {d&&(simulation?<><dl className="officer-facts">{[["Calculation base ("+d.base_scope+")",exactMoney(d.base_value_rupees)],["Commenced weeks",d.commenced_weeks],
      ["Weekly LD",exactMoney(d.weekly_ld_rupees)],["Cumulative LD",exactMoney(d.cumulative_ld_rupees)],["Statutory cap",exactMoney(d.max_statutory_ld_rupees)],["LD applied",d.ld_pct_applied+"%"]].map(([name,value])=><div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
      <h3>Affected milestones</h3>{d.cascade_impacts.length?<ul>{d.cascade_impacts.map(c=><li key={c.milestone_id}>{c.milestone_id} · {c.original_due_date} → {c.projected_due_date} · {c.new_status}</li>)}</ul>:<p>No cascade impacts reported.</p>}
      {d.interventions.map(item=><section key={item.id}><h3>{item.title}</h3><p>{item.recommended_when}</p><p>{item.rationale} · {exactMoney(item.financial_impact_rupees)}</p>
        <InterventionButton key={[project,milestone,view.date,days,item.id].join("/")} {...{item,project,milestone,date:view.date}}/></section>)}</>:
      <><p>Rendered language · {languages[d.rendered_language]??"Unavailable"}</p>
        {!d.matched_precedents.length&&<p>No evidenced precedent found.</p>}
        {d.matched_precedents.map(row=><section key={row.evidence_id}><h3>{row.source_project_id} · {row.district??"District not recorded"}</h3>
          <p>{row.blocker_summary}</p><p>{row.resolution_summary}</p><p>Time to resolution · {row.days_to_resolve==null?"Not recorded":row.days_to_resolve+" days"}</p>
          <Link to={view.link("/evidence/"+row.evidence_id,{project_id:row.source_project_id})}>Evidence {row.evidence_id}</Link></section>)}
        <h3>Precautions</h3><ul>{d.precautions.map((p,i)=><li key={i}>{p}</li>)}</ul>
        <h3>Immediate actions</h3><ol>{d.immediate_actions.map((a,i)=><li key={i}>{a.priority} · {a.action} · {a.owner}</li>)}</ol><Meter meter={d.verification_meter}/></>)}</Card>;
}
