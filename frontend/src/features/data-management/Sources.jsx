import {useState} from "react";
import {Link} from "react-router";
import {Card,EmptyState,ErrorState,EvidenceReference,FilterBar,InlineAlert,LoadingState,Pagination,SearchInput,
  SectionHeader,Select,StatusBadge,Table} from "../../components/ui";
import {api} from "../../services/api";
import {useEvidence,useRead} from "../../services/queries";
import {pageSlice} from "../investigation/data";
import {positiveId} from "../investigation/navigation";
import {bytes,label,time} from "./contracts";
import {JobStatus} from "./ProcessingJobs";

const kinds={REGISTER_CSV:"Project register",INSPECTION_PDF:"Inspection PDF"};
const reviewReasons={
  INTERPRETATION_REVIEW:"The extracted observation requires interpretation.",
  AMBIGUOUS_SCOPE:"The project or milestone association is ambiguous.",
};
const dateRange=item=>!item.first_source_date?"Unrecorded":item.first_source_date===item.last_source_date?
  item.first_source_date:item.first_source_date+" to "+item.last_source_date;
const qualified=value=>value||"Unrecorded";
const rowsLabel=item=>item.document_type==="REGISTER_CSV"?"CSV rows":"Verified PDF pages";

function SourceDetails({context,id}) {
  const [offset,setOffset]=useState(0);
  const doc=useRead("/documents/"+id,context.params);
  const locations=useRead("/documents/"+id+"/evidence",{...context.params,offset,limit:10});
  const source=doc.data?.data, page=locations.data?.data;
  if(doc.isPending) return <LoadingState label="Loading original source"/>;
  if(!source) return <ErrorState error={doc.error} retry={doc.refetch}/>;
  return <Card>
    <SectionHeader title={source.filename} description={"Source "+id+" · Version "+source.version}/>
    <dl className="data-meta">
      <div><dt>Size</dt><dd>{bytes(source.size_bytes)}</dd></div>
      <div><dt>Imported</dt><dd>{time(source.imported_at)}</dd></div>
      <div><dt>Effective dates</dt><dd>{dateRange(source)}</dd></div>
      <div><dt>Verified project scope</dt><dd>{qualified(source.project_ids?.join(", "))}</dd></div>
      <div><dt>{rowsLabel(source)}</dt><dd>{source.evidence_count??"Unavailable"}</dd></div>
      {source.page_count!=null&&<div><dt>Original PDF pages</dt><dd>{source.page_count}</dd></div>}
      <div><dt>Processing</dt><dd><JobStatus status={source.processing_status}/></dd></div>
      <div><dt>Monitoring freshness</dt><dd><StatusBadge status={doc.data.meta.monitoring}/></dd></div>
      <div><dt>Semantic freshness</dt><dd><StatusBadge status={doc.data.meta.retrieval}/></dd></div>
    </dl>
    {source.processing_warning&&<InlineAlert>{label(source.processing_warning)}</InlineAlert>}
    <div className="data-actions">
      <a href={api.getUri({url:"/documents/"+id+"/content"})} target="_blank" rel="noreferrer">Open original file</a>
      {source.job_id&&<Link to={context.link("/data",{tab:"jobs",job:source.job_id})}>Open processing job</Link>}
    </div>
    <h3>Evidence at the selected review date</h3>
    {locations.isError?<ErrorState error={locations.error} retry={locations.refetch}/>:locations.isPending?
      <LoadingState label="Loading verified source locations"/>:!page.total?<EmptyState title="No verified locations at this review date"/>:<>
        <ul className="data-locations">{page.items.map(place=><li key={place.evidence_id}>
          <Link to={context.link("/evidence/"+place.evidence_id)}>
            {source.document_type==="REGISTER_CSV"?"Data row ":"Page "}{place.ordinal}</Link>
          <span>Evidence {place.evidence_id} · {qualified(place.source_effective_date)}</span>
        </li>)}</ul>
        <Pagination page={page} onChange={setOffset}/></>}
  </Card>;
}

export function filterSources(items,{search,kind,project,status,day}) {
  const term=search.trim().toLowerCase();
  return items.filter(item=>(!term||item.filename.toLowerCase().includes(term)||String(item.document_id)===term)&&
    (!kind||item.document_type===kind)&&(!project||item.project_ids?.includes(project))&&
    (!status||item.processing_status===status)&&(!day||item.first_source_date&&item.last_source_date&&
      item.first_source_date<=day&&item.last_source_date>=day));
}

export function SourceLibrary({context,sources,dashboard}) {
  const [filters,setFilters]=useState({search:"",kind:"",project:"",status:"",day:""}),[page,setPage]=useState(1);
  const items=sources.data?.data.items||[];
  const projects=[...new Set(items.flatMap(item=>item.project_ids||[]))].sort();
  const statuses=[...new Set(items.map(item=>item.processing_status).filter(Boolean))].sort();
  const selection=positiveId(context.search.get("source"));
  const visible=pageSlice(filterSources(items,filters),page,10);
  const edit=field=>event=>{setFilters({...filters,[field]:event.target.value});setPage(1);};
  return <>
    <Card><SectionHeader title="Source library" description="Original stored sources and their verified evidence locations."
      action={<StatusBadge status={dashboard.data?.meta.monitoring||"UNAVAILABLE"}/>}/>
      <FilterBar><SearchInput label="Find source" value={filters.search} onChange={edit("search")} placeholder="Filename or source ID"/>
        <Select label="Source type" aria-label="Source type" value={filters.kind} onChange={edit("kind")}><option value="">All types</option>
          {Object.entries(kinds).map(([key,name])=><option key={key} value={key}>{name}</option>)}</Select>
        <Select label="Verified project" aria-label="Verified project" value={filters.project} onChange={edit("project")}><option value="">All projects</option>
          {projects.map(project=><option key={project}>{project}</option>)}</Select>
        <Select label="Source status" aria-label="Source status" value={filters.status} onChange={edit("status")}><option value="">All statuses</option>
          {statuses.map(status=><option key={status} value={status}>{label(status)}</option>)}</Select>
        <label>Within source date range <input type="date" value={filters.day} onChange={edit("day")}/></label>
      </FilterBar>
      {sources.isError?<ErrorState error={sources.error} retry={sources.refetch}/>:sources.isPending?
        <LoadingState label="Loading source library"/>:visible.total===0?<EmptyState title="No matching sources"/>:<>
          <Table caption="Original source documents" getKey={item=>item.document_id} rows={visible.items} columns={[
            {key:"filename",label:"Original file",render:item=><><Link to={context.link("/data",{tab:"sources",source:item.document_id})}
              aria-current={selection===item.document_id?"page":undefined}>{item.filename}</Link>
              <small>Source {item.document_id} · Version {item.version}</small></>},
            {key:"document_type",label:"Type",render:item=>kinds[item.document_type]||label(item.document_type)},
            {key:"first_source_date",label:"Effective dates",render:dateRange},
            {key:"project_ids",label:"Verified scope",render:item=>item.project_ids?.length>3?
              item.project_ids.length+" projects":qualified(item.project_ids?.join(", "))},
            {key:"evidence_count",label:"Verified records",render:item=>item.evidence_count??"Unavailable"},
            {key:"processing_status",label:"Status",render:item=><><JobStatus status={item.processing_status}/>
              {item.processing_warning&&<small>{label(item.processing_warning)}</small>}</>},
          ]}/>
          <Pagination page={visible} onChange={offset=>setPage(offset/visible.limit+1)}/></>}
    </Card>
    {selection&&<SourceDetails key={selection} id={selection} context={context}/>}
  </>;
}

function Candidate({row,context}) {
  const id=positiveId(row.evidence_id);
  const source=useEvidence(id,context.date).data?.data;
  const proposed=row.candidate?.quote;
  const quote=typeof proposed==="string"&&source?.page_text?.includes(proposed)?proposed:null;
  const name=typeof row.candidate?.classification==="string"?label(row.candidate.classification):"Unrecorded";
  return <li className="data-candidate">
    <div className="data-stage-title"><h3>Extraction attempt {row.attempt_id??"unrecorded"}</h3>
      <StatusBadge status="PARTIAL" label={row.pending?"Pending inspection":"Unconfirmed candidate"}/></div>
    <p>{reviewReasons[row.reason]||label(row.reason)}</p>
    <dl className="data-meta"><div><dt>Proposed classification</dt><dd>{name}</dd></div>
      <div><dt>Project scope</dt><dd>{qualified(source?.project_id)}</dd></div>
      <div><dt>Milestone scope</dt><dd>{qualified(row.milestone_ids.join(", "))}</dd></div></dl>
    {quote&&<blockquote>{quote}</blockquote>}
    {id&&<Link to={context.link("/evidence/"+id)}>{source?<EvidenceReference source={source}/>:"Open evidence "+id}</Link>}
  </li>;
}

export function ReviewCandidates({context,dashboard}) {
  const [offset,setOffset]=useState(0);
  const result=useRead("/review-candidates",{...context.params,limit:10,offset});
  const page=result.data?.data,insufficient=dashboard.data?.data.decision_counts.INSUFFICIENT_EVIDENCE;
  return <Card>
    <SectionHeader title="Needs Review" description="Read-only extraction review. Candidates are unconfirmed observations."/>
    <p className="data-review-counts"><b>{page?.total??"—"}</b> extraction review candidates
      <span><b>{insufficient??"—"}</b> insufficient-evidence milestone decisions</span></p>
    {result.isError?<ErrorState error={result.error} retry={result.refetch}/>:result.isPending?
      <LoadingState label="Loading extraction review queue"/>:!page.total?<EmptyState title="No extraction candidates for review"/>:<>
        <ul className="data-candidates">{page.items.map((row,index)=><Candidate key={row.attempt_id+"/"+row.evidence_id+"/"+index} row={row} context={context}/>)}</ul>
        <Pagination page={page} onChange={setOffset}/></>}
  </Card>;
}
