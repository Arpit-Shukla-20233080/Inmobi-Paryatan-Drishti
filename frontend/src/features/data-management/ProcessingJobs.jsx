import {useMutation,useQuery} from "@tanstack/react-query";
import {useEffect,useRef,useState} from "react";
import {Link} from "react-router";
import {Button,Card,EmptyState,ErrorState,InlineAlert,LoadingState,Pagination,SectionHeader,Select,StatusBadge,Table} from "../../components/ui";
import {retryJob} from "../../services/api";
import {useRead} from "../../services/queries";
import {activeJob,jobDetailOptions,JOB_STATES,label,sourceError,time,useProcessing} from "./contracts";
import {OperatorToken} from "./Uploads";

const stages={
  IMPORT:"Validate and import sources",ASSOCIATE:"Verify evidence associations",EXTRACT:"Extract structured observations",
  INDEX:"Build semantic index",RECONCILE:"Reconcile canonical blockers",PUBLISH:"Recalculate Risk Radar and publish",
};
const tones={
  QUEUED:"PROCESSING",RUNNING:"PROCESSING",PENDING:"UNKNOWN",COMPLETED:"CURRENT",SUCCEEDED:"CURRENT",
  COMPLETED_WITH_WARNINGS:"PARTIAL",NEEDS_REVIEW:"PARTIAL",INTERRUPTED:"STALE",FAILED:"CONFLICT",
  BLOCKED:"STALE",SKIPPED:"UNAVAILABLE",
};
export function JobStatus({status}) {
  return <StatusBadge status={tones[status]||"UNKNOWN"} label={label(status)}/>;
}

const resultLabels={
  imports:"Import references",documents:"Source references",reused_sources:"Existing sources reused",new_sources:"New sources",
  evidence_ids:"Evidence records",selected:"Selected records",processed:"Processed records",calls:"Extraction calls",
  rejected:"Rejected observations",newly_embedded:"New vectors",persisted_vectors:"Persisted vectors",
  embedding_calls:"Embedding calls",decisions_written:"Reconciliation decisions",blockers_created:"New blockers",
  resolution_links:"Resolution links",opening_links:"Opening links",projects_published:"Published projects",decisions:"Risk decisions",
};
function StageMetrics({results={},context}) {
  const counts=Object.entries(resultLabels).flatMap(([key,name])=>{
    const value=results[key];
    if(!Number.isFinite(value)&&!Array.isArray(value)) return [];
    return [[name,Array.isArray(value)?value.length:value]];
  });
  const scopes=["OPEN","RESOLVED"].filter(state=>Number.isFinite(results.accepted?.[state]));
  for(const state of scopes) counts.push(["Accepted "+label(state).toLowerCase(),results.accepted[state]]);
  const publications=results.persistence;
  for(const [field,name] of [["alerts_created","Alerts created"],["alerts_closed","Alerts closed"]]) {
    if(Array.isArray(publications)&&publications.some(result=>Number.isFinite(result[field]))) {
      counts.push([name,publications.reduce((total,result)=>total+(result[field]||0),0)]);
    }
  }
  const docs=Array.isArray(results.documents)?[...new Set(results.documents)]:[];
  return <>{!!counts.length&&<dl className="data-stage-counts">
    {counts.map(([name,value])=><div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>}
    {!!docs.length&&<div className="data-actions">{docs.map(id=><Link key={id}
      to={context.link("/data",{tab:"sources",source:id})}>Source {id}</Link>)}</div>}</>;
}

function Timeline({job,context}) {
  return <ol className="data-timeline" aria-label="Coordinator stages">{Object.entries(stages).map(([key,name])=>{
    const state=job.stage_results[key];
    if(!state) return null;
    return <li key={key} className={state.status==="RUNNING"?"is-running":""}>
      <div className="data-stage-title"><h4>{name}</h4><JobStatus status={state.status}/>
        {Number.isFinite(state.duration_ms)&&<span className="data-duration">{state.duration_ms<1000?
          Math.round(state.duration_ms)+" ms":(state.duration_ms/1000).toFixed(2)+" s"}</span>}</div>
      <StageMetrics results={state.results} context={context}/>
    </li>;
  })}</ol>;
}

function JobDetail({context,id,acceptance}) {
  const {watch,token,accepted}=useProcessing();
  const result=useQuery(jobDetailOptions(id));
  const job=result.data?.data;
  const active=activeJob(job?.status);
  useEffect(()=>{if(active) watch([id]);},[active,id,watch]);
  const lock=useRef(false);
  const retry=useMutation({
    retry:false,mutationFn:()=>retryJob(id,token),
    onSuccess:accepted,onSettled:()=>{lock.current=false;void result.refetch();},
  });
  function submitRetry() {
    if(lock.current||!job?.retryable||!token.trim()) return;
    lock.current=true;
    retry.mutate();
  }
  if(result.isPending) return <LoadingState label="Loading processing job"/>;
  if(!job) return <ErrorState error={result.error} retry={result.refetch}/>;
  const rule=sourceError(job.error_code);
  const imported=job.stage_results.IMPORT?.results;
  const reused=imported?.reused_sources>0;
  return <Card className="data-job-detail">
    <SectionHeader title="Processing job" action={<div role="status" aria-live="polite"><JobStatus status={job.status}/></div>}/>
    <p className="data-id" data-testid="job-id">{job.job_id}</p>
    {acceptance?.id===id&&<InlineAlert>{acceptance.duplicate?
      "Identical upload. The API returned the existing job.":
      "Upload accepted. Follow the processing stages for the monitoring result."}</InlineAlert>}
    {result.isError&&<InlineAlert>Job status could not be refreshed. This is the last observed state. <Button onClick={()=>result.refetch()}>Check again</Button></InlineAlert>}
    {job.status==="COMPLETED_WITH_WARNINGS"&&<InlineAlert>Processing completed with warnings. Inspect the coordinator stages.</InlineAlert>}
    {reused&&<InlineAlert>{imported.reused_sources} existing {imported.reused_sources===1?"source was":"sources were"} reused.
      {" "}{active?"Downstream processing is in progress.":job.status==="COMPLETED"?"Downstream processing completed.":"Check the downstream stages for gaps."}</InlineAlert>}
    {job.error_code&&<InlineAlert>{label(job.error_code)}. {rule||job.safe_error_message}</InlineAlert>}
    <dl className="data-meta">
      <div><dt>Source type</dt><dd>{label(job.job_type)}</dd></div>
      <div><dt>Review date</dt><dd>{job.review_date}</dd></div>
      <div><dt>Current stage</dt><dd>{stages[job.current_stage]||"Awaiting worker"}</dd></div>
      <div><dt>Affected projects</dt><dd>{job.affected_project_ids.join(", ")||"Unrecorded"}</dd></div>
      <div><dt>Created</dt><dd>{time(job.created_at)}</dd></div>
      <div><dt>Updated</dt><dd>{time(job.updated_at)}</dd></div>
      <div><dt>Started</dt><dd>{time(job.started_at)}</dd></div>
      <div><dt>Finished</dt><dd>{time(job.completed_at)}</dd></div>
      <div><dt>Attempts</dt><dd>{job.attempted_count}</dd></div>
      <div><dt>Retry</dt><dd>{job.retryable?"Eligible":"Unavailable"}</dd></div>
    </dl>
    {!!job.files?.length&&<ul className="data-filenames" aria-label="Job files">{job.files.map((file,index)=><li key={index}>{file.filename}</li>)}</ul>}
    <Timeline job={job} context={context}/>
    {job.retryable&&<div className="data-retry"><h3>Retry processing</h3><p>The worker resumes this job from its saved checkpoints.</p>
      <OperatorToken/><Button className="primary" onClick={submitRetry}
        disabled={retry.isPending||!token.trim()}>{retry.isPending?"Requesting retry":"Retry saved job"}</Button></div>}
    {retry.isError&&<InlineAlert>{sourceError(retry.error.code)||"The retry response was unavailable. Check this job before trying again."}</InlineAlert>}
  </Card>;
}

export function ProcessingJobs({context,id,invalidId,acceptance}) {
  const [status,setStatus]=useState(""),[offset,setOffset]=useState(0);
  const result=useRead("/jobs",{limit:10,offset,status:status||undefined});
  const listings=result.data?.data;
  return <>
    <Card><SectionHeader title="Processing jobs" description="Open a saved job to inspect its stages, sources and recovery status."/>
      <Select label="Job status" aria-label="Job status" value={status} onChange={e=>{setStatus(e.target.value);setOffset(0);}}>
        <option value="">All statuses</option>{JOB_STATES.map(value=><option key={value} value={value}>{label(value)}</option>)}
      </Select>
      {result.isError?<ErrorState error={result.error} retry={result.refetch}/>:result.isPending?<LoadingState label="Loading jobs"/>:
        listings.total===0?<EmptyState title="No jobs match these filters"/>:<>
          <Table caption="Saved jobs" getKey={row=>row.job_id} rows={listings.items} columns={[
            {key:"job_id",label:"Job and source",render:job=><Link to={context.link("/data",{tab:"jobs",job:job.job_id})}
              aria-current={job.job_id===id?"page":undefined}>{job.files?.[0]?.filename||job.job_id}
              {job.files?.length>1&&" +"+(job.files.length-1)}</Link>},
            {key:"status",label:"Status",render:job=>job.job_id===id&&activeJob(job.status)?
              <span>See selected job</span>:<JobStatus status={job.status}/>},
            {key:"current_stage",label:"Stage",render:job=>label(job.current_stage)},
            {key:"review_date",label:"Review date"},{key:"updated_at",label:"Updated",render:job=>time(job.updated_at)},
          ]}/>
          <Pagination page={listings} onChange={setOffset}/></>}
    </Card>
    {invalidId&&<InlineAlert>The job identifier in this link is invalid.</InlineAlert>}
    {id&&<JobDetail key={id} context={context} id={id} acceptance={acceptance}/>}
  </>;
}
