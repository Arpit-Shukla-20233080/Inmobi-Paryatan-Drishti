import { useState } from "react";
import { useSearchParams } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Card } from "../../components/ui";
import { operatorJob } from "../../services/api";
import { activeJob } from "../data-management/contracts";
import { ErrorNote, Go, SourceLink, useGo, useOfficer } from "./shared";

export function OperatorUpload() {
  const {date}=useOfficer(), go=useGo(), [params]=useSearchParams();
  const [token,setToken]=useState(""), [file,setFile]=useState(null);
  const id=params.get("job");
  const [unlocked,setUnlocked]=useState(false);
  const [accessId,setAccessId]=useState(()=>crypto.randomUUID());
  const submit=useMutation({mutationFn:()=>{const form=new FormData();form.append("files",file);
    return operatorJob("imports/inspections",token,date,form);},
    onSuccess:r=>{setUnlocked(true);go("uploads",{job:r.data.job_id});}});
  const job=useQuery({queryKey:["operator-job",accessId,id,date],enabled:!!(id&&unlocked),
    queryFn:({signal})=>operatorJob("jobs/"+id,token,date,undefined,signal),
    refetchInterval:q=>activeJob(q.state.data?.data?.status)?1500:false});
  const retry=useMutation({mutationFn:()=>operatorJob("jobs/"+id+"/retry",token,date,{}),onSuccess:()=>job.refetch()});
  const j=unlocked?job.data?.data:null;
  return <><h1>Operator uploads</h1><Card>
    <form onSubmit={e=>{e.preventDefault();submit.mutate();}}>
      <label>Local operator token<input type="password" autoComplete="off" value={token} onChange={e=>{setToken(e.target.value);setUnlocked(false);setAccessId(crypto.randomUUID());}} required/></label>
      <label>Inspection PDF<input type="file" accept="application/pdf" onChange={e=>setFile(e.target.files[0])} required/></label>
      <p>Confirm the original inspection for the {date} review.</p>
      <button disabled={!file||!token||submit.isPending}>Confirm and upload inspection</button>
    </form>
    {id&&!unlocked&&<button disabled={!token} onClick={()=>setUnlocked(true)}>Open saved job</button>}
    <ErrorNote error={submit.error || job.error || retry.error}/>
    {submit.data?.warnings?.includes("IDENTICAL_JOB_REUSED")&&<p>Identical upload · existing job reopened</p>}
    {j&&<section aria-live="polite"><h2>Processing job</h2>
      <p>{j.job_id} · {j.status} · {j.review_date}</p>
      <ol>{Object.entries(j.stage_results).map(([name,s])=><li key={name}>{name} · {s.status}</li>)}</ol>
      <p>{j.safe_error_message}</p>
      {j.stage_results.EXTRACT?.results?.rejected>0&&<p>
        {j.stage_results.EXTRACT.results.rejected} observation(s) require review. Inspect the linked report page and verify the original wording.</p>}
      {j.stage_results.EXTRACT?.results?.accepted&&<p>Accepted observations · {Object.entries(j.stage_results.EXTRACT.results.accepted).map(([status,n])=>status+" "+n).join(", ")}</p>}
      {j.error_code&&<p>{j.error_code}</p>}
      {j.retryable&&<button disabled={retry.isPending} onClick={()=>retry.mutate()}>Retry processing job</button>}
      {j.status==="NEEDS_REVIEW"&&<p>Inspect the original and the extraction disposition before acting.</p>}
      {j.stage_results.ASSOCIATE?.results?.evidence_ids?.map(id=><SourceLink key={id} id={id}/>)}
      <p><Go to="inbox">Open assigned inbox</Go></p></section>}
  </Card></>;
}

