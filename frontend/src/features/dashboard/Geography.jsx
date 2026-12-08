import {useRead} from "../../services/queries";
import {useReview} from "../../context";
import {lazy,Suspense} from "react";
import {useQuery} from "@tanstack/react-query";
import {MapPin,MapPinned} from "lucide-react";
import {canonicalDistrict,categories,districtName,UNMAPPED} from "../../components/mapModel";
import {Button,Card,ErrorState,LoadingState,SectionHeader,StatusBadge} from "../../components/ui";
const ProjectMap=lazy(()=>import("../../components/ProjectMap"));

export function useLocalGeography() {
  return useQuery({queryKey:["offline-geography"],staleTime:Infinity,queryFn:({signal})=>
    Promise.all(["up-state.geojson","up-districts.geojson","up-placements.json"].map(async name=>{
      const reply=await fetch("/geo/"+name,{signal});
      if(!reply.ok) throw new Error("Local geographic boundaries are unavailable.");
      return reply.json();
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
      <div className="project-tags"><StatusBadge status={project.state}/>
        {project.tags.has("INSUFFICIENT_EVIDENCE")&&project.state!=="INSUFFICIENT_EVIDENCE"&&<StatusBadge status="INSUFFICIENT_EVIDENCE"/>}
        {project.financial&&<StatusBadge status="FINANCIAL_ANOMALY"/>}
        {!project.location&&<span>{project.district||"Location unrecorded"} · {geographyKnown?"district unresolved":"location precision unavailable"}</span>}</div></li>)}
  </ul>;
}

export default function Geography({geo,model,all,visible,covered,selected,district,onSelect,onProject,loading,unavailable,children}) {
  const {date}=useReview();
  const patterns=useRead("/analytics/systemic-patterns",{review_date:date});
  const scorecards=patterns.data?.data.agency_scorecards??[];
  const districtLabel=district===UNMAPPED?"Unmapped projects":district;
  const listTitle=districtLabel||"Applicable projects";
  const counts=new Map();
  for (const p of all) if(p.location) counts.set(p.district,(counts.get(p.district)||0)+1);
  const groupCounts=new Map(model.groups.map(group=>[group.id,group.items.length]));
  const unmapped=all.length-covered;
  const ready=geo.isSuccess&&!loading&&!unavailable;
  return <Card className="map-card phase16-map" id="geography">
    <SectionHeader title="Project geography" description="Uttar Pradesh · district-level monitoring"
      action={<span className="offline-label"><MapPinned size={15}/> Offline map</span>}/>
    <div className="geo-coverage">
      {ready?<span><strong>{covered} of {all.length}</strong> projects placed at district level</span>:<span>Geographic inventory {unavailable||geo.isError?"unavailable":"loading"}</span>}
      {district&&<Button onClick={()=>onSelect(null)}>Return to state view</Button>}
    </div>
    <div className="map-grid">
      <div className="map-body">
        {geo.isPending?<LoadingState label="Loading offline boundaries"/>:geo.isError?
          <ErrorState error={geo.error} retry={()=>geo.refetch()}/>:<Suspense fallback={<LoadingState label="Preparing map"/>}>
            <ProjectMap state={geo.data[0]} districts={geo.data[1]} groups={model.groups} scorecards={scorecards}
              selected={district} project={selected} onSelect={onSelect} onProject={onProject} onReset={()=>onSelect(null)}/>
          </Suspense>}
        <ul className="legend" aria-label="Monitoring legend">
          {categories.slice(0,4).map(([key,label,tone])=><li key={key}><span className={"dot dot-"+tone}/>{label}</li>)}
        </ul>
        <p className="map-note">Marker counts represent projects. The marker uses the highest monitoring category in its group.</p>
      </div>
      <aside className="map-directory" aria-label="District and project list">
        {ready&&<><h3>District coverage</h3><div className="district-list">
          {[...counts].sort().map(([name,count])=> <button type="button" key={name} aria-pressed={district===name}
            onClick={()=>onSelect(name)}><span className={"mini-pin tone-"+(model.groups.find(g=>g.id===name)?.tone||"gray")}><MapPin size={17}/></span>
            <span><strong>{name}</strong><small>{groupCounts.get(name)||0} in current view</small></span><b aria-label={count+" projects"}>{count}</b></button>)}
          <button type="button" aria-pressed={district===UNMAPPED} onClick={()=>onSelect(UNMAPPED)}>
            <span className="mini-pin tone-gray"><MapPin size={17}/></span><span><strong>Unmapped projects</strong>
            <small>{model.unmapped.length} in current view</small></span><b aria-label={unmapped+" projects"}>{unmapped}</b></button>
        </div></>}
        {ready&&district&&district!==UNMAPPED&&<p>Unmapped projects are outside this district view.</p>}
        <h3>{listTitle}</h3>
        {unavailable?<p>Project list unavailable.</p>:loading?<p>Loading projects…</p>:visible.length?
          <ProjectList items={visible} selected={selected} onProject={onProject} geographyKnown={geo.isSuccess}/>:
          <p>No registered projects match this view.</p>}
      </aside>
    </div>
    {children}
  </Card>;
}
