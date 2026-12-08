import {localLabel} from "../../lib/workspaceLanguage";
import {useReview} from "../../context";
import {Link} from "react-router";
import {useRead} from "../../services/queries";

import {lazy,Suspense,useState} from "react";
import {useQuery} from "@tanstack/react-query";
import {MapPinned,Maximize2} from "lucide-react";
import {canonicalDistrict,categories,districtName,UNMAPPED} from "../../components/mapModel";
import {Button,Card,ErrorState,LoadingState,SectionHeader,StatusBadge} from "../../components/ui";
const ProjectMap=lazy(()=>import("../../components/ProjectMap"));

export function useLocalGeography() {
  return useQuery({queryKey:["offline-geography"],staleTime:Infinity,queryFn:({signal})=>
    Promise.all(["up-state.geojson","up-districts.geojson","up-placements.json"].map(async name=>{
      const reply=await fetch("/geo/"+name,{signal});
      if(!reply.ok) throw new Error("Local geographic boundaries are unavailable.");
      const data=await reply.json();
      return name==="up-placements.json"?Object.fromEntries(Object.entries(data).map(([key,value])=>[canonicalDistrict(key),value])):data;
    }))});
}

export function DistrictFilter({geography,projectDistricts,district,onSelect}) {
  const names=new Set(geography?.[1]?.features?.map(districtName)||[]);
  for (const projectDistrict of projectDistricts) if(projectDistrict) names.add(canonicalDistrict(projectDistrict));
  return <label>District or coverage<select aria-label="District or coverage" value={district||""} onChange={event=>onSelect(event.target.value||null)}>
    <option value="">All locations</option>
    {[...names].sort().map(name=><option key={name} value={name}>{name}</option>)}
    {(geography||district===UNMAPPED)&&<option value={UNMAPPED} disabled={!geography}>Unmapped projects</option>}
  </select></label>;
}

export function ProjectList({items,selected,onProject,geographyKnown}) {
  return <ul className="project-list" aria-label="Applicable projects">
    {items.map(project=><li key={project.project_id}><button type="button" aria-pressed={selected===project.project_id}
      onClick={()=>onProject(project.project_id)}><strong>{project.project_id}</strong> {project.name}</button>
      <div className="project-tags">{project.city&&<span>{project.city}</span>}<StatusBadge status={project.state}/>
        {project.tags.has("INSUFFICIENT_EVIDENCE")&&project.state!=="INSUFFICIENT_EVIDENCE"&&<StatusBadge status="INSUFFICIENT_EVIDENCE"/>}
        {project.financial&&<StatusBadge status="FINANCIAL_ANOMALY"/>}
        {!project.location&&<span>{project.district||"Location unrecorded"} · {geographyKnown?"district unresolved":"location precision unavailable"}</span>}</div></li>)}
  </ul>;
}

export default function Geography({geo,model,all,visible,covered,selected,district,onSelect,onProject,loading,unavailable,toolbar,fullMap,date,riskWindow,children}) {

  const {language}=useReview();
  const label=key=>localLabel(language,key);
  const [focusMode,setFocusMode]=useState(false);
  const patterns=useRead("/analytics/systemic-patterns",{review_date:date});
  const scorecards=patterns.data?.data.agency_scorecards??[];
  const districtLabel=district===UNMAPPED?"Unmapped projects":district;
  const listTitle=districtLabel||"Applicable projects";
  const ready=geo.isSuccess&&!loading&&!unavailable;
  return <Card className={"map-card phase16-map"+(focusMode?" atlas-focus":"")} id="geography">
    <header className="atlas-head"><div><span className="kicker"><MapPinned size={13}/> {label("District intelligence")}</span><h2>{label("Uttar Pradesh")}</h2></div>
      <div className="atlas-actions">{toolbar}{fullMap&&<Button aria-pressed={focusMode} aria-label={focusMode?"Exit map focus":"Focus map"} onClick={()=>setFocusMode(!focusMode)}><Maximize2 size={15}/></Button>}{!fullMap&&<Link className="button" aria-label="Open full map" to={"/map?review_date="+date+"&risk_window_days="+riskWindow}><Maximize2 size={15}/></Link>}</div></header>
    <div className="map-grid"><div className="map-body">
        {geo.isPending?<LoadingState label="Loading offline boundaries"/>:geo.isError?
          <ErrorState error={geo.error} retry={()=>geo.refetch()}/>:<Suspense fallback={<LoadingState label="Preparing map"/>}>
            <ProjectMap state={geo.data[0]} districts={geo.data[1]} placements={geo.data[2]} groups={model.groups} ready={ready}
              selected={district} project={selected} onSelect={onSelect} onProject={onProject} onReset={()=>onSelect(null)}/>
          </Suspense>}
        <details className="atlas-key"><summary>{label("Map legend")}</summary><ul className="legend" aria-label="Monitoring legend">{[...categories,["FINANCIAL_ANOMALY","Financial anomaly","purple"]].map(([key,label,tone])=><li key={key}><span className={"dot dot-"+tone}/>{label}</li>)}</ul></details>
      </div>
      {(district||geo.isError)&&<aside className="map-directory" aria-label="District and project list"><div className="section-head"><h3>{listTitle}</h3><Button onClick={()=>onSelect(null)}>Return to state view</Button></div>
        {ready&&district&&<p className="district-summary">{visible.length} applicable projects{model.groups[0]&&" · "+Object.entries(model.groups[0].counts).map(([key,n])=>(categories.find(([k])=>k===key)?.[1]||key)+" "+n).join(" · ")}</p>}
        {district&&scorecards.filter(row=>row.affected_districts.length===1&&canonicalDistrict(row.affected_districts[0])===district&&Number.isSafeInteger(row.rupees_at_risk)).map(row=><p key={row.entity_type+row.entity_name} className="district-summary">{row.entity_name} · ₹{row.rupees_at_risk.toLocaleString("en-IN")} at risk</p>)}
        {unavailable?<p>Project list unavailable.</p>:loading?<p>Loading projects…</p>:visible.length?
          <ProjectList items={visible} selected={selected} onProject={onProject} geographyKnown={geo.isSuccess}/>:
          <p>No registered projects match this view.</p>}
      </aside>}
    </div>
    <div className="atlas-footer"><span>{ready?covered+" of "+all.length+" projects placed at district level":unavailable||geo.isError?"Geographic inventory unavailable":"Loading geographic inventory…"}</span><span>Offline map</span></div>
    {children}
  </Card>;
}
