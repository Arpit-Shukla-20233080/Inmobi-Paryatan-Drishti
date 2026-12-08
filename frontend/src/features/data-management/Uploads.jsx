import upGovV2 from "./up-gov-v2.json";
import {useMutation} from "@tanstack/react-query";
import {useId,useRef,useState} from "react";
import {FileSpreadsheet,Files,UploadCloud} from "lucide-react";
import {Button,Card,Dialog,InlineAlert,LoadingState,SectionHeader} from "../../components/ui";
import {upload} from "../../services/api";
import {useRead} from "../../services/queries";
import {parseDate} from "../investigation/navigation";
import {bytes,multipart,sourceError,useProcessing,validateFiles} from "./contracts";

export function OperatorToken({optional=false}={}) {
  const {token,setToken}=useProcessing();
  return <label className="data-field">Local operator token
    <input type="password" autoComplete="off" spellCheck={false} value={token} onChange={e=>setToken(e.target.value)}
      maxLength={512} aria-label="Local operator token" placeholder="Enter configured token"/>
    <small>{optional?"Enter a token if your local API requires one.":"Required for protected operator actions."} Cleared when the workspace reloads.</small>
  </label>;
}

function Dropzone({csv,files,onFiles,disabled}) {
  const [drag,setDrag]=useState(false);
  const id=useId();
  const choose=e=>{
    onFiles([...e.target.files]);
    e.target.value="";
  };
  const drop=e=>{
    e.preventDefault();
    setDrag(false);
    if(!disabled) onFiles([...e.dataTransfer.files]);
  };
  return <div className={"data-drop"+(drag?" is-dragging":"")}
    onDragOver={e=>{e.preventDefault();if(!disabled) setDrag(true);}} onDragLeave={()=>setDrag(false)} onDrop={drop}>
    <UploadCloud size={25} aria-hidden="true"/>
    <label htmlFor={id}>{csv?"Choose CSV":"Choose PDFs"}</label>
    <input type="file" id={id} accept={csv?".csv,text/csv":".pdf,application/pdf"}
      multiple={!csv} disabled={disabled} onChange={choose}/>
    <small>Drop {csv?"a CSV":"PDF files"} here or use the file picker.</small>
    {!!files.length&&<ul className="data-file-list">{files.map((file,index)=><li key={index}>
      <span><b>{file.name}</b><small>{csv?"CSV":"PDF"} · {bytes(file.size)}</small></span>
      <Button aria-label={"Remove "+file.name} disabled={disabled} onClick={()=>onFiles(files.filter((_,i)=>i!==index))}>Remove</Button>
    </li>)}</ul>}
  </div>;
}

function UploadCard({kind,limits,date,openJobs}) {
  const csv=kind==="register",title=csv?"Project register":"Inspection reports",Icon=csv?FileSpreadsheet:Files;
  const {token,accepted}=useProcessing();
  const [files,setFiles]=useState([]),[mapping,setMapping]=useState(""),[chosenDate,setChosenDate]=useState(null);
  const [review,showReview]=useState(false),[error,setError]=useState(null),[progress,setProgress]=useState(null);
  const locked=useRef(false);
  const reviewDate=chosenDate??date;
  const mutation=useMutation({
    retry:false,
    mutationFn:()=>upload(kind,multipart(kind,files,mapping),token,reviewDate,event=>{
      if(event.total>0) setProgress({loaded:Math.min(event.loaded,event.total),total:event.total});
    }),
    onSuccess:response=>{
      accepted(response);
      openJobs(response.data.job_id,response.warnings.includes("IDENTICAL_JOB_REUSED"));
    },
    onError:failure=>{
      const uncertain=!failure.status||failure.status>=500&&failure.code!=="PROCESSING_WORKER_UNAVAILABLE";
      setError({uncertain,text:uncertain?"Upload acceptance is uncertain. Check Processing Jobs before submitting again.":
        sourceError(failure.code)||failure.message});
    },
    onSettled:()=>{locked.current=false;showReview(false);},
  });
  function choose(next) {
    const invalid=next.length?validateFiles(kind,next,limits):null;
    setError(invalid?{text:invalid}:null);
    if(!invalid) setFiles(next);
  }
  function confirm() {
    let message=validateFiles(kind,files,limits);
    if(!parseDate(reviewDate)) message="Choose a valid review date.";
    if(!token.trim()) message="Enter the local operator token.";
    if(csv&&mapping.trim()) {
      try {
        const parsed=JSON.parse(mapping);
        if(!parsed||Array.isArray(parsed)||typeof parsed!=="object") throw new Error();
      } catch {
        message="Enter a JSON object for column mapping.";
      }
    }
    setError(message?{text:message}:null);
    if(!message) showReview(true);
  }
  function submit() {
    if(locked.current||!review) return;
    locked.current=true;
    setProgress(null);
    mutation.mutate();
  }
  const total=files.reduce((count,file)=>count+file.size,0);
  return <Card className="data-upload">
    <div className="data-upload-heading"><span className="metric-icon tone-teal"><Icon size={20}/></span>
      <SectionHeader title={title} description={csv?"Import structured project and milestone records.":
        "Import original inspection observations from text-based PDFs."}/></div>
    <p className="data-restriction">{csv?"One CSV file per request.":"Up to "+limits.inspection_files+" PDFs per request."}
      {" "}{bytes(limits.bytes_per_file)} per file.{!csv&&" "+limits.pages_per_inspection+" pages per PDF. Scanned PDFs require OCR outside this workspace."}</p>
    <Dropzone csv={csv} files={files} onFiles={choose} disabled={mutation.isPending}/>
    <label className="data-field">Upload review date
      <input type="date" value={reviewDate} onChange={e=>setChosenDate(e.target.value)} disabled={mutation.isPending}/></label>
    {csv&&<button type="button" disabled={mutation.isPending} onClick={()=>setMapping(JSON.stringify(upGovV2))}>UP-Gov V2 Register Preset</button>}
    {csv&&<details><summary>Optional column mapping</summary>
      <label className="data-field">Column mapping JSON
        <textarea value={mapping} onChange={e=>setMapping(e.target.value)} maxLength={4096} rows={4}
          placeholder='{"columns": {"project_id": "Project ID", …}}' disabled={mutation.isPending}/>
      </label><small>Use the complete register column mapping when headers differ from the standard register.</small>
    </details>}
    {error&&<div className="data-feedback" role="alert">{error.text} {error.uncertain&&
      <Button onClick={()=>openJobs(null)}>Inspect Processing Jobs</Button>}</div>}
    <Button className="primary" onClick={confirm} disabled={mutation.isPending||!files.length}>Review {csv?"CSV":"PDF"} upload</Button>
    <Dialog title={"Review "+title.toLowerCase()+" upload"} open={review} onClose={event=>{
      if(locked.current) event.preventDefault();
      else showReview(false);
    }}
      className="data-dialog">
      <dl className="data-meta"><div><dt>Document type</dt><dd>{title}</dd></div><div><dt>Selected files</dt><dd>{files.length}</dd></div>
        <div><dt>Total size</dt><dd>{bytes(total)}</dd></div><div><dt>Review date</dt><dd>{reviewDate}</dd></div></dl>
      <ul className="data-filenames">{files.map((file,index)=><li key={index}>{file.name}</li>)}</ul>
      {csv&&mapping.trim()&&<pre aria-label="Selected column mapping">{mapping}</pre>}
      <p>After acceptance, the worker validates and imports sources, runs applicable evidence processing and publishes monitoring decisions. New evidence can change those decisions.</p>
      {mutation.isPending&&<div role="status"><label>Transferring files
        <progress {...(progress?{value:progress.loaded,max:progress.total}:{})}/></label>
        <p>Waiting for the API to confirm acceptance.</p></div>}
      <div className="data-actions"><Button disabled={mutation.isPending} onClick={()=>showReview(false)}>Back to files</Button>
        <Button className="primary" onClick={submit} disabled={mutation.isPending}>Submit {csv?"register":"inspections"}</Button></div>
    </Dialog>
  </Card>;
}

export function Uploads({date,openJobs}) {
  const limits=useRead("/imports/limits");
  if(limits.isPending) return <LoadingState label="Loading upload limits"/>;
  if(limits.isError) return <InlineAlert>Upload limits are unavailable. <Button onClick={()=>limits.refetch()}>Try again</Button></InlineAlert>;
  return <div className="data-split">{["register","inspections"].map(kind=><UploadCard key={kind} kind={kind} date={date}
    limits={limits.data.data} openJobs={openJobs}/>)}</div>;
}
