import {useEffect,useRef,useState} from "react";
import {useQueries} from "@tanstack/react-query";
import {Link} from "react-router";
import {Card} from "../../components/ui";
import {useInvestigation} from "../investigation/navigation";
import {sourceDate} from "../investigation/shared";
import {read} from "../../services/api";
import {useRead,useMapData,queryKey} from "../../services/queries";
import {RequestState} from "../../components/RequestState";
const project="SYN-P0006",milestone="SYN-P0006-M02",path="/milestones/"+milestone;
const start=Date.parse("2026-10-15T00:00:00Z"),day=86400000;
const at=n=>new Date(start+n*day).toISOString().slice(0,10);
export function ReviewReplay(){
  const view=useInvestigation();
  const [offset,setOffset]=useState(null),timer=useRef(null);
  useEffect(()=>{setOffset(null);return ()=>clearTimeout(timer.current);},[view.date]);
  const pos=offset??Math.max(0,Math.min(40,(Date.parse(view.date+"T00:00:00Z")-start)/day));
  function scrub(n){
    setOffset(n);clearTimeout(timer.current);
    timer.current=setTimeout(()=>view.set({review_date:at(n)},{replace:true}),250);
  }
  const params={...view.params,project_id:project};
  const q=useRead(path,params),b=useMapData("/blockers",{...params,milestone_id:milestone});
  const d=q.data?.data;
  const observations=(b.data?.data.items??[]).flatMap(row=>(row.observations??[]).map(o=>o.source));
  const refs=[...(d?.source_citations??[]),...observations].filter(ref=>ref&&sourceDate(ref)&&sourceDate(ref)<=view.date);
  const dates=[...new Set(refs.map(sourceDate).filter(v=>v>=at(0)&&v<view.date))].sort();
  const previous=useQueries({queries:dates.map(date=>{
    const scope={...params,review_date:date};
    return {queryKey:[...queryKey(path,scope),null],queryFn:({signal})=>read(path,scope,signal),staleTime:30000};
  })});
  return <Card className="review-replay"><label>Review date replay <output>{at(pos)}</output>
    <input type="range" min="0" max="40" value={pos} aria-valuetext={at(pos)} onChange={e=>scrub(Number(e.target.value))}/></label>
    <details><summary>Replay {milestone}</summary><RequestState query={q} missing="Replay milestone unavailable"/>
      {q.isError||q.isSuccess&&(!refs.length||d?.milestone_id!==milestone)?<p>Fixture cannot replay from dated evidence at this cutoff.</p>:null}
      {d?.milestone_id===milestone&&<><p>Current decision · {d.derived_monitoring_status??"Unavailable"} · {view.date}</p>
        <ol>{dates.map((date,i)=><li key={date}>{date} · {previous[i].data?.data?.derived_monitoring_status??(previous[i].isPending?"Loading":"Decision unavailable")}</li>)}</ol>
        <ul>{[...new Map(refs.map(r=>[r.evidence_id,r])).values()].map(r=><li key={r.evidence_id}><Link to={view.link("/evidence/"+r.evidence_id,{project_id:project,milestone_id:milestone})}>{sourceDate(r)} · Evidence {r.evidence_id}</Link> {r.quotation}</li>)}</ul></>}</details>
  </Card>;
}
