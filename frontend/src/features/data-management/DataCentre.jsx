import {FieldIntake} from "./FieldIntake";
import {useEffect,useState} from "react";
import {CircleAlert,ClipboardList,Database,FileSpreadsheet,Files,Layers3} from "lucide-react";
import {Link} from "react-router";
import {Card,EmptyState,InlineAlert,LoadingState,MetricCard,PageHeader,SectionHeader,StatusBadge,Tabs} from "../../components/ui";
import {useMapData,useRead} from "../../services/queries";
import {useInvestigation} from "../investigation/navigation";
import {activeJob,JOB_STATES,label,useProcessing,validJob} from "./contracts";
import {Uploads,OperatorToken} from "./Uploads";
import {ProcessingJobs} from "./ProcessingJobs";
import {SourceLibrary,ReviewCandidates} from "./Sources";
import "./data-centre.css";

const tabs=[["overview","Overview"],["upload","Upload Documents"],["sources","Source Library"],
  ["field-intake","Field intake"],["channels","Channels"],["jobs","Processing Jobs"],["review","Needs Review"]].map(([value,label])=>({value,label}));
const metric=(query,value)=>query.isError?"Unavailable":query.isPending?"Loading":value;

function DataError({query,description}) {
  return <div className="feedback error" role="alert"><CircleAlert size={20}/><strong>{description}</strong>
    <button type="button" className="button" onClick={()=>query.refetch()}>Try again</button></div>;
}

function Freshness({dashboard}) {
  const [copyState,setCopyState]=useState("");
  const value=dashboard.data;
  const monitoring=dashboard.isError?(value?"STALE":"UNAVAILABLE"):value?.meta.monitoring;
  const retrieval=dashboard.isError?(value?"STALE":"UNAVAILABLE"):value?.meta.retrieval;
  return <Card><SectionHeader title="Published data"/>
    {value||dashboard.isError?<dl className="data-meta">
      <div><dt>Monitoring decisions</dt><dd><StatusBadge status={monitoring}/></dd></div>
      <div><dt>Semantic retrieval</dt><dd><StatusBadge status={retrieval}/></dd></div>
      <div><dt>Revision</dt><dd className="data-id" data-testid="data-revision">{value?.data_revision||"Unavailable"}</dd>{value?.data_revision&&<button className="link-button" onClick={async()=>{try{await navigator.clipboard.writeText(value.data_revision);setCopyState("Copied");}catch{setCopyState("Select the revision to copy");}}}>{copyState||"Copy revision"}</button>}</div>
    </dl>:<LoadingState label="Checking monitoring and retrieval freshness"/>}
    {(monitoring&&monitoring!=="CURRENT"||retrieval&&retrieval!=="CURRENT")&&<InlineAlert>
      Open original evidence while the affected monitoring decisions or semantic index are incomplete.</InlineAlert>}
  </Card>;
}

function Overview({context,sources,reviews,dashboard}) {
  const jobs=useMapData("/jobs",context.params);
  const documents=sources.data?.data.items||[], allJobs=jobs.data?.data.items||[];
  const counts=Object.fromEntries(JOB_STATES.map(state=>[state,allJobs.filter(job=>job.status===state).length]));
  const cards=[
    ["Project registers",metric(sources,documents.filter(doc=>doc.document_type==="REGISTER_CSV").length),FileSpreadsheet],
    ["Inspection PDFs",metric(sources,documents.filter(doc=>doc.document_type==="INSPECTION_PDF").length),Files],
    ["Exact source records",metric(sources,documents.every(doc=>Number.isSafeInteger(doc.evidence_count))?
      documents.reduce((size,doc)=>size+doc.evidence_count,0):"Unavailable"),Layers3],
    ["Failed or interrupted jobs",metric(jobs,counts.FAILED+counts.INTERRUPTED),CircleAlert],
    ["Extraction review candidates",metric(reviews,reviews.data?.data.total),ClipboardList],
  ];
  return <>
    <div className="data-metrics">{cards.map(([name,value,icon])=><MetricCard key={name} label={name} value={value} icon={icon}/>)}</div>
    <div className="data-split">
      <Card><SectionHeader title="Processing jobs" description="Each job is an import request. One job can contain several files."
        action={<Link to={context.link("/data",{tab:"jobs"})}>View jobs</Link>}/>
        {jobs.isError?<DataError query={jobs} description="Job counts unavailable"/>:jobs.isPending?<LoadingState label="Loading job counts"/>:
          <dl className="data-totals">{JOB_STATES.map(state=><div key={state}><dt>{label(state)}</dt><dd>{counts[state]}</dd></div>)}</dl>}
        {jobs.isSuccess&&!allJobs.length&&<EmptyState title="No processing jobs yet"/>}
      </Card>
      <Freshness dashboard={dashboard}/>
    </div>
  </>;
}

export default function DataCentre() {
  const context=useInvestigation();
  const {dashboard,watch}=useProcessing();
  const [acceptance,setAcceptance]=useState(null);
  const tab=tabs.find(item=>item.value===context.search.get("tab"))?.value||"overview";
  const sources=useMapData("/sources",context.params,{enabled:tab==="overview"||tab==="sources"});
  const reviews=useRead("/review-candidates",{...context.params,limit:1},{enabled:tab==="overview"});
  const queued=useRead("/jobs",{status:"QUEUED",limit:50});
  const running=useRead("/jobs",{status:"RUNNING",limit:50});
  useEffect(()=>{
    watch([...(queued.data?.data.items||[]),...(running.data?.data.items||[])]
      .filter(job=>activeJob(job.status)).map(job=>job.job_id));
  },[queued.data,running.data,watch]);
  const id=context.search.get("job");
  const change=value=>context.set({tab:value==="overview"?null:value,job:null,source:null,draft_id:null});
  return <div className="data-centre">
    <PageHeader title="Data Centre" description="Import original sources and follow their progress through project monitoring.">
      <span className="synthetic"><Database size={14}/> Synthetic data · Local operation</span>
    </PageHeader>
    <Tabs items={tabs} value={tab} onChange={change}/>
    {tab==="overview"&&<Overview context={context} sources={sources} reviews={reviews} dashboard={dashboard}/>}
    {["field-intake","channels"].includes(tab)&&<FieldIntake view={context} tab={tab}/>}
    {tab==="upload"&&<><Card className="data-operator"><OperatorToken/></Card><Uploads date={context.date}
      openJobs={(job,duplicate)=>{setAcceptance(job?{id:job,duplicate}:null);context.set({tab:"jobs",job});}}/></>}
    {tab==="sources"&&<SourceLibrary context={context} sources={sources} dashboard={dashboard}/>}
    {tab==="jobs"&&<ProcessingJobs context={context} id={validJob(id)?id:null} invalidId={!!id&&!validJob(id)} acceptance={acceptance}/>}
    {tab==="review"&&<ReviewCandidates context={context} dashboard={dashboard}/>}
  </div>;
}
