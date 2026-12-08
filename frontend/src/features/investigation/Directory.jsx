import {Link} from "react-router";
import {MapPin} from "lucide-react";
import {useLocalGeography} from "../dashboard/Geography";
import {Button,Card,EmptyState,InlineAlert,LoadingState,PageHeader,Pagination,Table} from "../../components/ui";
import {useMapData} from "../../services/queries";
import {canonicalDistrict,categories,UNMAPPED} from "../../components/mapModel";
import {pageSlice,useRecordBatch} from "./data";
import {projectPath,useInvestigation} from "./navigation";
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

export function projectMatches(project,{district,category,risks,placements}) {
  const matchLocation=!district||(district===UNMAPPED?!!placements&&!placements[canonicalDistrict(project.district)]:district===canonicalDistrict(project.district));
  return matchLocation&&(!category||supportedDecisions.has(category)||project.monitoring_category===category||risks.some(risk=>
    risk.project_id===project.project_id&&risk.classification===category));
}

export default function Directory() {
  const {date,riskWindow,params,search,set,link}=useInvestigation();
  const term=search.get("q")||"",district=search.get("district")||"",sort=search.get("sort")||"id",category=search.get("category")||"";
  const register=search.get("register")||"";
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
    district,category,risks:risks.data?.data.items||[],placements:geo.data?.[2],
  }));
  const page=pageSlice(sortProjects(supported,sort),Number(search.get("page"))||1,8);
  const hydrated=page.items.every(row=>Array.isArray(row.register_statuses));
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
  const districts=[...new Set((inventory.data?.data.items||[]).map(p=>p.district).filter(Boolean))].sort();
  const columns=[
    {key:"name",label:"Project",render:p=><Link to={link(projectPath(p.project_id),{tab:["simulator","precedents"].includes(search.get("tab"))?search.get("tab"):null})}><strong>{p.project_id}</strong><small>{p.name}</small></Link>},
    {key:"district",label:"Geography",render:p=><>{p.district||"Unrecorded"}<small>{geo.isSuccess?(geo.data[2][p.district]?"District level":"Unmapped"):"Precision unavailable"}</small></>},
    {key:"register",label:"Register statuses",render:p=><StateLabels empty="Not recorded" values={p.register_statuses??(p.complete?p.milestones.map(m=>m.original_register_status):[])}/>},
    {key:"monitoring",label:"Monitoring",render:p=><><StateLabels empty={p.monitoring_category===null?"Not recorded":"Unavailable"} values={hydrated?(p.monitoring_category?[p.monitoring_category]:[]):p.complete?p.milestones.map(m=>m.derived_monitoring_status):[]}/>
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
        aria-label={"Ask AI about "+p.project_id}>Ask AI</Link></small></>},
  ];
  const categoryNeedsRisks=category&&!supportedDecisions.has(category);
  const error=[inventory,filtered,categoryNeedsRisks&&risks].find(query=>query?.isError);
  const waiting=inventory.isPending||filtered.isPending||(categoryNeedsRisks&&(!freshTogether(filtered.data,risks.data)||risks.isPending));
  function update(key,value) {set({[key]:value,page:null},{replace:key==="q"});}
  return <div className="invest">
    <PageHeader title="Projects" description="Search the register and investigate milestone decisions, blockers and expenditure.">
      <WorkspaceMeta envelope={filtered.data} date={date}/>
    </PageHeader>
    <Card className="invest-filters" aria-label="Project filters">
      <label>Project search<input type="search" placeholder="Project name or ID" value={term} maxLength={120}
        onChange={event=>update("q",event.target.value)}/></label>
      <label>District or region<select value={district} onChange={e=>update("district",e.target.value)}>
        <option value="">All locations</option>{districts.map(name=><option key={name}>{name}</option>)}
        {geo.isSuccess&&<option value={UNMAPPED}>Unmapped projects</option>}</select></label>
      <label>Monitoring category<select value={category} onChange={e=>update("category",e.target.value)}>
        <option value="">All categories</option>{categories.filter(([key])=>key!=="UNKNOWN").map(([key,label])=><option key={key} value={key}>{label}</option>)}
        <option value="FINANCIAL_ANOMALY">Financial anomaly</option></select></label>
      <label>Register status<select value={register} onChange={e=>update("register",e.target.value)}>
        <option value="">Any status</option>{registerStates.map(status=><option key={status}>{status}</option>)}</select></label>
      <label>Sort by<select value={sort} onChange={e=>update("sort",e.target.value)}>
        <option value="id">Project ID</option><option value="name">Project name</option><option value="milestones">Milestone count</option></select></label>
      <WindowFilter value={riskWindow} onChange={days=>set({risk_window_days:days,page:null})}/>
      <Button onClick={()=>set({q:null,district:null,category:null,register:null,sort:null,page:null})}>Clear filters</Button>
    </Card>
    <Card>
      <p className="muted">Register and monitoring labels summarize applicable milestone records for each project.</p>
      {error?<QueryState query={error}/>:district===UNMAPPED&&geo.isError?<InlineAlert>Location precision is unavailable.</InlineAlert>:
        waiting||!compatible||(district===UNMAPPED&&geo.isPending)?<LoadingState label="Loading project records"/>:!rows.length?
        <EmptyState title="No projects match this view"/>:<>
          {!hydrated&&details.isPending&&<LoadingState label="Loading project-level details"/>}
          {details.isError&&<InlineAlert>Project-level details unavailable. <Button onClick={()=>details.refetch()}>Retry details</Button></InlineAlert>}
          {legacy&&blockers.isError&&<InlineAlert>Open blocker counts are unavailable.</InlineAlert>}
          <Table caption={page.total+" matching projects"} columns={columns} rows={rows} getKey={p=>p.project_id}/>
          <Pagination page={page} onChange={offset=>set({page:1+offset/page.limit})}/>
        </>}
    </Card>
  </div>;
}

