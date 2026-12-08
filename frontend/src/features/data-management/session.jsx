import {useQueries,useQueryClient} from "@tanstack/react-query";
import {useCallback,useEffect,useRef,useState} from "react";
import {useReview} from "../../context";
import {monitoring,useDashboard} from "../../services/queries";
import {ProcessingContext,activeJob,jobDetailOptions,revisionStamp,refreshPublished} from "./contracts";

export function ProcessingSession({children}) {
  const {date,riskWindow}=useReview();
  const client=useQueryClient();
  const [watched,setWatched]=useState([]);
  const [token,setToken]=useState("");
  const params=monitoring(date,riskWindow);
  const dashboard=useDashboard(params,{poll:true});
  const latest=dashboard.data;
  const previous=useRef(null);
  const jobRevisions=useRef(new Map());
  const outcomes=useRef(new Map());
  const watch=useCallback((ids)=>{
    if(ids.length) setWatched(current=>{
      const next=[...new Set([...current,...ids])];
      return next.length===current.length?current:next;
    });
  },[]);
  const results=useQueries({queries:watched.map(id=>({
    ...jobDetailOptions(id),
    refetchInterval:query=>activeJob(query.state.data?.data?.status)?(query.state.error?6000:1500):false,
  }))});
  useEffect(()=>{
    const settled=[];
    let refresh=false;
    for(const result of results) {
      const envelope=result.data;
      if(!envelope) continue;
      const job=envelope.data;
      const stamp=revisionStamp(envelope);
      if(stamp!==jobRevisions.current.get(job.job_id)) {
        jobRevisions.current.set(job.job_id,stamp);
        refresh=true;
      }
      if(!activeJob(job.status)) {
        outcomes.current.set(job.job_id,job);
        settled.push(job.job_id);
      }
    }
    if(settled.length) {
      setWatched(current=>current.filter(id=>!settled.includes(id)));
      for(const id of settled) jobRevisions.current.delete(id);
      void client.invalidateQueries({queryKey:["api","/jobs"]});
      if(!refresh) void client.invalidateQueries({predicate:({queryKey:key})=>key[0]==="api"&&
        (key[1]==="/sources"||/^\/documents\/\d+$/.test(key[1]))});
    }
    if(refresh) void client.invalidateQueries({queryKey:["api","/dashboard/summary"]});
  },[client,results]);
  useEffect(()=>{
    if(!latest) return;
    const stamp=revisionStamp(latest);
    const old=previous.current;
    if(old&&old.stamp!==stamp) {
      const publication=latest.meta.monitoring_revision;
      const job=outcomes.current.get(publication.split("/")[0]);
      const onlyPublication=old.meta.source_revision===latest.meta.source_revision&&
        old.meta.monitoring_revision!==publication&&old.meta.retrieval_revision===latest.meta.retrieval_revision;
      refreshPublished(client,onlyPublication?job?.affected_project_ids:undefined);
    }
    previous.current={stamp,meta:latest.meta};
  },[client,latest]);
  function accepted(response) {
    const job=response.data;
    client.setQueryData(jobDetailOptions(job.job_id).queryKey,response);
    void client.invalidateQueries({queryKey:["api","/jobs"]});
    if(activeJob(job.status)) watch([job.job_id]);
  }
  return <ProcessingContext.Provider value={{token,setToken,watch,accepted,dashboard,params}}>{children}</ProcessingContext.Provider>;
}
