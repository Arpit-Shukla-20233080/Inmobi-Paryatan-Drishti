import {localLabel} from "../../lib/workspaceLanguage";
import {useState} from "react";
import {Link} from "react-router";
import {MapPin} from "lucide-react";
import {useLocalGeography} from "../dashboard/Geography";
import {Button,Card,EmptyState,InlineAlert,LoadingState,PageHeader,Pagination,Table} from "../../components/ui";
import {useMapData} from "../../services/queries";
import {canonicalDistrict,categories,UNMAPPED} from "../../components/mapModel";
import {pageSlice,useRecordBatch} from "./data";
import {useInvestigation} from "./navigation";
import {Money,Utilization,QueryState,StateLabels,WindowFilter,WorkspaceMeta,freshTogether,readable} from "./shared";
import "./investigation.css";
import {assistantHref} from "../assistant/contracts";

const supportedDecisions=new Set(["NO_CONFIRMED_RISK","INSUFFICIENT_EVIDENCE"]);
const registerStates=["GREEN","AMBER","RED","UNKNOWN"];

export function sortProjects(items,sort) {
  return [...items].sort((a,b)=>{
    if(sort==="name") return a.name.localeCompare(b.name)||a.project_id.localeCompare(b.project_id);
    if(sort==="milestones") return b.milestone_count-a.milestone_count||a.project_id.localeCompare(b.project_id);
    return a.project_id.localeCompare(b.project_id);
  });
}

export function projectMatches(project,{district,city,category,risks,placements}) {
  const matchLocation=!district||(district===UNMAPPED?!!placements&&!placements[canonicalDistrict(project.district)]:district===canonicalDistrict(project.district));
  return matchLocation&&(!city||city===project.city)&&(!category||supportedDecisions.has(category)||project.monitoring_category===category||risks.some(risk=>
    risk.project_id===project.project_id&&risk.classification===category));
}

export default function Directory() {
  const {date,riskWindow,language,params,search,set,link}=useInvestigation();
  const [extended,setExtended]=useState(false);
  const term=search.get("q")||"",district=search.get("district")||"",sort=search.get("sort")||"id",category=search.get("category")||"";
  const register=search.get("register")||"", city=search.get("city")||"";
  const geo=useLocalGeography();
  const inventory=useMapData("/projects",params);
  const filter={...params,...(term.trim()?{search:term.trim()}:{}),
    ...(registerStates.includes(register)?{register_status:register}:{}),
    ...(supportedDecisions.has(category)?{decision_status:category}:{})};
  const filtered=useMapData("/projects",filter);
  const risks=useMapData("/risks",{...params,...(registerStates.includes(register)&&category!=="FINANCIAL_ANOMALY"?{register_status:register}:{})});
  const legacy=filtered.isSuccess&&filtered.data.data.items.some(row=>!Array.isArray(row.register_statuses));
  const blockers=useMapData("/blockers",params,{enabled:legacy});
  const compatible=freshTogether(inventory.data,filtered.data);
  const supported=(filtered.data?.data.items||[]).filter(project=>projectMatches(project,{
    district,city,category,risks:risks.data?.data.items||[],placements:geo.data?.[2],
  }));
  const page=pageSlice(sortProjects(supported,sort),Number(search.get("page"))||1,8);
  const hydrated=page.items.every(row=>Array.isArray(row.register_statuses));
  const openCount=supported.reduce((n,p)=>n+(p.open_blockers_count??0),0);
  const dueCount=supported.reduce((n,p)=>n+(p.upcoming_handovers_count??0),0);
  const details=useRecordBatch("projects",page.items.map(p=>p.project_id),params,filtered.data,compatible&&!hydrated);
  const rows=page.items.map(project=>{
    if(hydrated) return {...project,finance:project,open:project.open_blockers_count,coverage:project.evidence_coverage_status??"Unavailable",freshness:filtered.data?.freshness_status};
    const envelope=details.data?.find(item=>item.data.project_id===project.project_id);
    const detail=envelope?.data, milestones=detail?.milestones.items||[];
    const finance=detail?.financial;
    const complete=!!detail&&detail.milestones.next_offset==null;
    const coverage=complete?[...new Set(milestones.map(m=>m.evidence_coverage_status))].map(readable).join(", "):"Unavailable";
    return {...project,finance,complete,milestones,coverage:coverage||"Unavailable",
      open:freshTogether(filtered.data,blockers.data)?(blockers.data?.data.items||[]).filter(row=>row.project_id===project.project_id&&row.state==="OPEN").length:null,
      freshness:envelope?.freshness_status||filtered.data?.freshness_status,
    };
  });
  const projects=inventory.data?.data.items||[];
  const districts=[...new Set(projects.map(p=>canonicalDistrict(p.district)).filter(Boolean))].sort();
  const cities=[...new Set(projects.filter(p=>projectMatches(p,{district,placements:geo.data?.[2]})).map(p=>p.city).filter(Boolean))].sort();
  const columns=[
    {key:"name",label:"Project",render:p=><Link title={p.name} to={"?"+new URLSearchParams({...Object.fromEntries(search),inspect:p.project_id,inspectTab:search.get("tab")||"overview"})}><strong>{p.project_id}</strong><small>{p.name}</small></Link>},
    {key:"district",label:"City / district",render:p=><>{p.city||"City unrecorded"}<small>{canonicalDistrict(p.district)||"District unrecorded"}</small>{geo.isSuccess&&!geo.data[2][canonicalDistrict(p.district)]&&<small>Unmapped</small>}</>},
    {key:"register",label:"Register statuses",render:p=><StateLabels empty="Not recorded" values={p.register_statuses??(p.complete?p.milestones.map(m=>m.original_register_status):[])}/>},
    {key:"monitoring",label:"Monitoring",render:p=><><StateLabels empty={p.monitoring_category===null?"No ranked alert":"Unavailable"} values={hydrated?(p.monitoring_category?[p.monitoring_category]:[]):p.complete?p.milestones.map(m=>m.derived_monitoring_status):[]}/>
      {p.finance?.financial_anomaly&&<StateLabels values={["FINANCIAL_ANOMALY"]}/>}</>},
    {key:"milestone_count",label:"Milestones"},
    {key:"blockers",label:"Open blockers",render:p=>p.open??"Unavailable"},
    {key:"handover",label:"Upcoming handovers",render:p=>p.upcoming_handovers_count??(p.complete?p.milestones.filter(m=>m.upcoming_handover_flag).length:"Unavailable")},
    {key:"budget",label:"Approved / spent",render:p=><><Money value={p.finance?.approved_rupees}/><small><Money value={p.finance?.spent_rupees}/></small></>},
    {key:"utilization",label:"Utilization",render:p=><Utilization value={p.finance?.utilization_pct}/>},
    {key:"coverage",label:"Evidence coverage",render:p=><>{p.coverage}<small>{readable(p.freshness)}</small></>},
    {key:"map",label:"Actions",render:p=><><Link className="invest-map-link" aria-label={"Show "+p.project_id+" on map"}
      to={link("/map",{project_id:p.project_id})}><MapPin size={15} aria-hidden="true"/> Map</Link>
      <small><Link to={assistantHref({date,riskWindow},{project:p.project_id,preset:"explain",from:"projects"})}
        aria-label={"AI Assistant for "+p.project_id}>AI Assistant</Link></small></>},
  ];
  const categoryNeedsRisks=category&&!supportedDecisions.has(category);
  const error=[inventory,filtered,categoryNeedsRisks&&risks].find(query=>query?.isError);
  const waiting=inventory.isPending||filtered.isPending||(categoryNeedsRisks&&(!freshTogether(filtered.data,risks.data)||risks.isPending));
  function update(key,value) {set({[key]:value,page:null},{replace:key==="q"});}
  return <div className="invest directory-page">
    <PageHeader title="Projects" description="Search the register and investigate milestone decisions, blockers and expenditure.">
      <WorkspaceMeta envelope={filtered.data} date={date}/>
    </PageHeader>
    <Card className="invest-filters" aria-label="Project filters">
      <label>Project search<input type="search" placeholder="Project name or ID" value={term} maxLength={120}
        onChange={event=>update("q",event.target.value)}/></label>
      <label>District or region<select value={district} onChange={e=>set({district:e.target.value,city:null,page:null})}>
        <option value="">All locations</option>{districts.map(name=><option key={name}>{name}</option>)}
        {geo.isSuccess&&<option value={UNMAPPED}>Unmapped projects</option>}</select></label>
      <label>City or town<select value={city} onChange={e=>update("city",e.target.value)}>
        <option value="">All cities and towns</option>{cities.map(name=><option key={name}>{name}</option>)}</select></label>
      <label>Monitoring category<select value={category} onChange={e=>update("category",e.target.value)}>
        <option value="">All categories</option>{categories.filter(([key])=>key!=="UNKNOWN").map(([key,label])=><option key={key} value={key}>{label}</option>)}
        <option value="FINANCIAL_ANOMALY">Financial anomaly</option></select></label>
      <details className="advanced-filters"><summary>{localLabel(language,"More filters")}</summary><div><label>Register status<select value={register} onChange={e=>update("register",e.target.value)}>
        <option value="">Any status</option>{registerStates.map(status=><option key={status}>{status}</option>)}</select></label>
      <label>Sort by<select value={sort} onChange={e=>update("sort",e.target.value)}>
        <option value="id">Project ID</option><option value="name">Project name</option><option value="milestones">Milestone count</option></select></label>
      <WindowFilter value={riskWindow} onChange={days=>set({risk_window_days:days,page:null})}/>
      </div></details><Button onClick={()=>set({q:null,district:null,city:null,category:null,register:null,sort:null,page:null})}>Clear filters</Button>
    </Card>
    <Card>
      <div className="register-heading"><h2>{localLabel(language,"Project register")}</h2><Button aria-pressed={extended} onClick={()=>setExtended(!extended)}>{localLabel(language,extended?"Compact columns":"Show all columns")}</Button></div>
      {error?<QueryState query={error}/>:district===UNMAPPED&&geo.isError?<InlineAlert>Location precision is unavailable.</InlineAlert>:
        waiting||!compatible||(district===UNMAPPED&&geo.isPending)?<LoadingState label="Loading project records"/>:!rows.length?
        <EmptyState title="No projects match this view"/>:<>
          {city&&hydrated&&<p className="district-summary">{city} · {page.total} matching project{page.total===1?"":"s"} · {openCount} open blocker{openCount===1?"":"s"} · {dueCount} handover{dueCount===1?"":"s"} due within {riskWindow} days</p>}
          {!hydrated&&details.isPending&&<LoadingState label="Loading project-level details"/>}
          {details.isError&&<InlineAlert>Project-level details unavailable. <Button onClick={()=>details.refetch()}>Retry details</Button></InlineAlert>}
          {legacy&&blockers.isError&&<InlineAlert>Open blocker counts are unavailable.</InlineAlert>}
          <Table caption={page.total+" matching projects"} columns={extended?columns:columns.filter(c=>!["budget","utilization","coverage","handover"].includes(c.key))} onActivate={p=>set({inspect:p.project_id})} rows={rows} getKey={p=>p.project_id}/>
          <Pagination page={page} onChange={offset=>set({page:1+offset/page.limit})}/>
        </>}
    </Card>
  </div>;
}

