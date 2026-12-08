import {createContext,useContext} from "react";
import {read} from "../../services/api";
import {queryKey} from "../../services/queries";

export const ProcessingContext=createContext(null);
export const useProcessing=()=>useContext(ProcessingContext);
export const JOB_STATES=["QUEUED","RUNNING","COMPLETED","COMPLETED_WITH_WARNINGS","FAILED","NEEDS_REVIEW","INTERRUPTED"];
export const ACTIVE_STATES=["QUEUED","RUNNING"];
export const activeJob=status=>ACTIVE_STATES.includes(status);
export const validJob=id=>/^[a-f0-9]{32}$/.test(id||"");
export const label=value=>value?value.replaceAll("_"," ").toLowerCase().replace(/^./,letter=>letter.toUpperCase()):"Unavailable";
export const bytes=value=>value>=1048576?(value/1048576).toFixed(1)+" MiB":value>=1024?(value/1024).toFixed(1)+" KiB":value+" B";
export const time=value=>value?new Intl.DateTimeFormat(undefined,{dateStyle:"medium",timeStyle:"short"}).format(new Date(value)):"Unavailable";
export const safeName=name=>name.length<=180&&!/[\\/:<>|?*"]/u.test(name)&&
  !Array.from(name).some(character=>character.charCodeAt(0)<32||character.charCodeAt(0)===127);
export const revisionStamp=envelope=>[envelope.data_revision,envelope.meta.monitoring,envelope.meta.retrieval].join("/");
export const jobDetailOptions=id=>{
  const path="/jobs/"+id;
  return {queryKey:queryKey(path,{}),queryFn:({signal})=>read(path,{},signal),staleTime:0};
};
export function refreshPublished(client,projects) {
  return client.invalidateQueries({predicate:({queryKey:key})=>{
    if(key[0]!=="api"||!/^\/(projects|milestones|risks|blockers|financials|sources|documents|evidence|review-candidates)(\/|$)/.test(key[1])) return false;
    // Revision-keyed dashboard and assistant queries already get a new cache key.
    if(key.length===4&&typeof key[3]==="string") return false;
    const project=key[2]?.project_id||key[1].match(/^\/(?:projects|financials\/projects)\/([^/]+)(?:\/|$)/)?.[1];
    return !projects?.length||!project||projects.includes(project);
  }});
}
export function validateFiles(kind,files,limits) {
  if(!files.length) return "Select at least one file.";
  const csv=kind==="register";
  const max=csv?1:limits.inspection_files;
  if(files.length>max) return csv?"Select one CSV file.":"Select up to "+max+" PDFs.";
  for(const file of files) {
    if(!safeName(file.name)) return "Rename the file using a plain filename.";
    const accept=csv?["text/csv","application/csv","text/plain","application/vnd.ms-excel","application/octet-stream"]:
      ["application/pdf","application/octet-stream"];
    if(!file.name.toLowerCase().endsWith(csv?".csv":".pdf")||(file.type&&!accept.includes(file.type))) {
      return csv?"Select a CSV file.":"Select a PDF file.";
    }
    if(file.size===0) return "Remove the empty file.";
    if(file.size>limits.bytes_per_file) return "Each file must be "+bytes(limits.bytes_per_file)+" or smaller.";
  }
  return null;
}
export function multipart(kind,files,mapping) {
  const data=new FormData();
  for(const file of files) data.append(kind==="register"?"file":"files",file);
  if(kind==="register"&&mapping.trim()) data.append("column_mapping",mapping.trim());
  return data;
}
export function sourceError(code) {
  const guidance={
    LOCAL_OPERATOR_REQUIRED:"Enter the configured local operator token and use the loopback workspace.",
    STAGED_FILE_UNAVAILABLE:"The staged source is unavailable. Contact the local operator to restore the staged bytes.",
    STAGED_FILE_CHANGED:"The staged file no longer matches the accepted source. Contact the local operator.",
    INELIGIBLE_SOURCE:"This document is ineligible for runtime use.",
    UPLOAD_TOO_LARGE:"Choose files within the stated upload limits.",
    UNSUPPORTED_FILE_TYPE:"Choose a supported CSV or PDF file.",
    NO_TEXT:"Choose a text-based inspection PDF. Scanned pages require OCR outside this workspace.",
    UNSUPPORTED_PAGE:"Choose a text-based inspection PDF. Scanned pages require OCR outside this workspace.",
    JOB_QUEUE_FULL:"The worker queue is full. Wait for an active job to finish.",
    PROCESSING_WORKER_UNAVAILABLE:"The processing worker is unavailable. Check the local API before submitting.",
    WORKER_INTERRUPTED:"Processing stopped during a worker restart. Retry from the saved checkpoint if eligible.",
    JOB_NOT_RETRYABLE:"The job cannot be retried. Check its updated status.",
    MAPPING_CONFLICT:"The exact bytes were already imported using a different column mapping.",
    PROJECT_CONFLICT:"The project differs from the saved register. Verify project identity and district.",
    SNAPSHOT_CONFLICT:"A milestone already has a different record for the same source date.",
    FINANCIAL_CONFLICT:"The financial values conflict with an existing record for the same source date.",
    EXTRACTION_FAILED:"Check local Qwen availability and retry the saved job when eligible.",
    INDEX_BUSY:"The semantic index is busy. Retry the saved job when resources are available.",
    INDEX_INCOMPLETE:"The semantic index is incomplete. Retry the saved job to rebuild the missing entries.",
    RECONCILIATION_FAILED:"The worker could not reconcile the evidence. Check the saved job and retry when eligible.",
    EVIDENCE_REVIEW:"Inspect the unconfirmed evidence in Needs Review.",
    PUBLISH_FAILED:"Risk publication did not complete. Review the stage and retry the saved job if eligible.",
    INVALID_COLUMN_MAPPING:"Check the JSON column mapping against the register contract.",
  };
  return guidance[code]||null;
}
