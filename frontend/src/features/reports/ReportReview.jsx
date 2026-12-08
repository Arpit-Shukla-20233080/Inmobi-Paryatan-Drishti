import {TranslatedText} from "../../components/TranslatedText";
import {lazy,Suspense,useCallback,useRef,useState} from "react";
import {useMutation,useQueryClient} from "@tanstack/react-query";
import {Check,Download,FileText} from "lucide-react";
import {Button,Card,Dialog,EmptyState,InlineAlert,LoadingState,MetricCard,SectionHeader,StatusBadge,formatMoney,formatPercent} from "../../components/ui";
import {reportPdf,writeReport} from "../../services/api";
import {OperatorToken} from "../data-management/Uploads";
import {useProcessing} from "../data-management/contracts";
import {EvidenceLink,reportError,reportPath,reportTime,status} from "./presentation";
import "../investigation/investigation.css";

const PdfPage=lazy(()=>import("../investigation/PdfPage"));
const unknown=value=>value??"Unverified";

function References({record,context,refs}) {
  const sources=record.snapshot.facts.sources;
  return <div className="report-references">{refs.map(number=>{
    const item=sources.find(source=>source.number===number);
    return item&&<EvidenceLink key={number} source={item} record={record} context={context} compact/>;
  })}</div>;
}

function EvidenceInventory({record,context}) {
  return <Card><SectionHeader title="Original sources and calculation lineage"
    description="Each entry opens the exact original CSV row or PDF page. Scoped financial inputs are listed with each project."/>
    <details className="report-details"><summary>All {record.snapshot.facts.sources.length} verified references</summary>
      <ul className="report-source-list">{record.snapshot.facts.sources.map(source=><li key={source.number}>
        <EvidenceLink source={source} record={record} context={context}/>
        <small>Version {source.version} · {source.project_id} · {source.roles.map(role=>role.toLowerCase().replaceAll("_"," ")).join(", ")}</small>
        {source.quotation&&<blockquote>{source.quotation}</blockquote>}
      </li>)}</ul>
    </details>
  </Card>;
}

function Findings({record,context}) {
  const {facts,configuration}=record.snapshot;
  const more=Math.max(0,facts.findings.length-configuration.priority_limit);
  return <Card><SectionHeader title="Priority handover risks" description={more?
    more+" additional findings are available here beyond the one-page PDF.":undefined}/>
    {!facts.findings.length?<EmptyState title="No confirmed upcoming handover risks in this dated scope"/>:
      facts.findings.map(f=><article key={f.key} className="report-finding" aria-label={f.milestone_id+" finding"}>
        <div className="report-line"><h3>{f.milestone_id}</h3><StatusBadge status={f.classification}/></div>
        <div className="report-line"><StatusBadge status={f.register_status||"UNKNOWN"}/><span>Register dated {unknown(f.register_date)}</span>
          <span>Inspection dated {unknown(f.inspection_date)}</span></div>
        <dl className="report-facts"><div><dt>Planned deadline</dt><dd>{unknown(f.planned_date)}</dd></div>
          <div><dt>Verified revised deadline</dt><dd>{unknown(f.revised_date)}</dd></div>
          <div><dt>Applicable deadline</dt><dd>{unknown(f.deadline)}</dd></div>
          <div><dt>Days remaining</dt><dd>{unknown(f.days_remaining)}</dd></div>
          <div><dt>Responsible owner role</dt><dd>{unknown(f.owner_role)}</dd></div></dl>
        <TranslatedText text={f.issue}/><References record={record} context={context} refs={f.refs}/>
      </article>)}
  </Card>;
}

function Finance({record,context}) {
  const {totals,totals_scope,finances}=record.snapshot.facts;
  return <Card><SectionHeader title="Financial overview" description={totals_scope==="KNOWN_DATA"?
    "Totals cover projects with complete comparable figures.":undefined}/>
    <dl className="report-facts">{[["Approved",formatMoney(totals.approved_rupees)],["Expenditure",formatMoney(totals.spent_rupees)],
      ["Remaining",formatMoney(totals.remaining_rupees)],["Utilization",formatPercent(totals.utilization_pct)]].map(([name,value])=>
      <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
    {finances.filter(f=>f.coverage==="COMPLETE"&&f.overrun_rupees>0).map(f=><div className="report-finding" key={f.project_id}>
      <div className="report-line"><h3>{f.project_id}</h3><StatusBadge status="FINANCIAL_ANOMALY"/></div>
      <p>{formatMoney(f.overrun_rupees)} overrun · {formatPercent(f.utilization_pct)} utilization · Owner role {unknown(f.owner_role)}</p>
      {f.progress.map(item=><p key={item.ref}>{item.scope==="MILESTONE"?item.milestone_id+" milestone":"Project"} physical progress {formatPercent(item.percent)}</p>)}
      <References record={record} context={context} refs={f.refs}/>
    </div>)}
    <details className="report-details"><summary>Financial lineage by project</summary>
      <ul className="report-source-list">{finances.map(f=><li key={f.project_id}>
        <b>{f.project_id}</b> · {f.coverage.toLowerCase()} · {f.source_date||"Undated"}
        <small>Approved {formatMoney(f.approved_rupees)} · Spent {formatMoney(f.spent_rupees)}</small>
        <References record={record} context={context} refs={f.refs}/>
      </li>)}</ul>
    </details>
  </Card>;
}

function Coverage({record,context}) {
  const {facts}=record.snapshot;
  return <Card><SectionHeader title="Missing information and verified updates"/>
    <p>{facts.insufficient} insufficient-evidence milestone decisions · {facts.extraction_candidates} unconfirmed extraction review candidates</p>
    {facts.gaps.map((item,index)=><div className="report-finding" key={index}>
      <b>{item.milestone_id||item.project_id}</b> <span>{item.reason}</span>
      <small>Follow-up role {unknown(item.owner_role)}</small>
      <References record={record} context={context} refs={item.refs}/>
    </div>)}
    {facts.resolutions.length>0&&<details className="report-details" open={!facts.findings.length}>
      <summary>Verified blocker resolutions ({facts.resolutions.length})</summary>
      {facts.resolutions.map((item,index)=><div className="report-finding" key={index}>
        <StatusBadge status="RESOLVED"/> <b>{item.milestone_id}</b> · {item.issue} · {item.date}
        <References record={record} context={context} refs={item.refs}/>
      </div>)}
    </details>}
  </Card>;
}

export function canApprove(record,dirty,busy) {
  return record.state==="DRAFT"&&!record.superseded&&!record.needs_refresh&&!dirty&&!busy;
}

export function ReportReview({record,context,onRevision,reread}) {
  const client=useQueryClient(),{token}=useProcessing();
  const snapshot=record.snapshot,facts=snapshot.facts;
  const path=reportPath(record.report_id,record.revision_id);
  const key=["report-review",record.revision_id];
  const [selection,setSelection]=useState(()=>client.getQueryData(key)||{actions:snapshot.selected_actions,commentary:snapshot.commentary});
  const [confirm,setConfirm]=useState(false),[label,setLabel]=useState(""),[attested,setAttested]=useState(false);
  const [preview,setPreview]=useState(false),[downloadError,setDownloadError]=useState(null),[downloading,setDownloading]=useState(false);
  const lock=useRef(false);
  const isApproved=!!record.approved_at;
  const fetchPdf=useCallback((_id,signal)=>reportPdf(path+"/preview",signal),[path]);
  const actionItems=[...facts.findings,...facts.finances].filter(item=>item.actions.length);
  const dirty=selection.commentary!==snapshot.commentary||selection.actions.length!==snapshot.selected_actions.length||
    selection.actions.some(value=>!snapshot.selected_actions.includes(value));
  const revise=useMutation({retry:false,mutationFn:({route,data})=>writeReport(path+route,data,token),
    onSuccess:(result,{route})=>{
      void client.invalidateQueries({predicate:({queryKey:k})=>k[0]==="api"&&typeof k[1]==="string"&&k[1].startsWith("/reports")});
      if(route==="/pdf"||route==="/approve") {setConfirm(false);setPreview(false);void reread();}
      else {client.removeQueries({queryKey:key});onRevision(result);}
    },
    onError:error=>{
      if(["REPORT_DRAFT_STALE","REPORT_REVISION_CONFLICT"].includes(error.code)) void reread();
      if(error.code==="REPORT_DRAFT_STALE") setConfirm(false);
    },
    onSettled:()=>{lock.current=false;},
  });
  function change(next) {
    setSelection(next);
    client.setQueryData(key,next);
  }
  function submit(route,fields={}) {
    if(lock.current) return;
    lock.current=true;
    revise.mutate({route,data:route==="/pdf"?{}:{expected_sha256:record.sha256,...fields}});
  }
  async function download() {
    if(downloading) return;
    setDownloadError(null);
    setDownloading(true);
    try {
      const blob=await reportPdf(path+"/pdf");
      const url=URL.createObjectURL(blob);
      const a=document.createElement("a");
      a.href=url;
      a.download="weekly-brief-"+record.report_id+"-v"+record.version+".pdf";
      a.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
    } catch(error) {
      setDownloadError(reportError(error));
      void reread();
    } finally {
      setDownloading(false);
    }
  }
  const editable=!isApproved&&!record.superseded&&!record.needs_refresh;
  const canRefresh=!record.superseded&&(record.needs_refresh||isApproved);
  const metrics=[[facts.project_ids.length,"Projects"],[facts.milestones,"Milestones"],[facts.upcoming,"Handover risks"],
    [facts.hidden_green,"Hidden GREEN"],[facts.insufficient,"Insufficient evidence"]];
  return <>
    <Card className="report-summary">
      <SectionHeader title="Weekly Project Review Brief" description={facts.scope_label+" · Brief "+record.report_id+
        " · Revision "+record.version} action={status(record)}/>
      <div className="report-line"><span>Review {record.review_date}</span><span>{record.risk_window_days}-day inclusive window</span>
        <span>Generated {reportTime(record.generated_at)}</span></div>
      <p className="report-id">Applicable revision {record.data_revision}</p>
      {record.approved_at&&<p>Approved by {record.approver_label} (self-declared), {reportTime(record.approved_at)}</p>}
      {record.needs_refresh&&<InlineAlert>Monitoring changed or is incomplete. Review a refreshed draft before approving.</InlineAlert>}
      {record.superseded&&<InlineAlert>This earlier revision retains its dated findings and provenance.</InlineAlert>}
      <div className="report-metrics">{metrics.map(([value,name])=>
        <MetricCard key={name} label={name} value={value} icon={FileText}/>)}</div>
      <div className="report-line report-tools">
        <Button disabled={dirty} onClick={()=>setPreview(true)}><FileText size={16}/>{isApproved?"Preview approved PDF":"Preview draft PDF"}</Button>
        {!isApproved&&<Button className="report-primary" disabled={!canApprove(record,dirty,revise.isPending)}
          onClick={()=>{setAttested(false);setConfirm(true);}}>Review and approve</Button>}
        {canRefresh&&<Button disabled={revise.isPending} onClick={()=>submit("/refresh")}>
          {isApproved?"Create new draft revision":"Refresh draft"}</Button>}
        {isApproved&&!record.pdf_available&&<Button className="report-primary" disabled={revise.isPending}
          onClick={()=>submit("/pdf")}>{revise.isPending?"Working…":"Generate approved PDF"}</Button>}
        {record.pdf_available&&<Button className="report-primary" onClick={download} disabled={downloading}>
          <Download size={16}/>{downloading?"Downloading…":"Download approved PDF"}</Button>}
      </div>
      {downloadError&&<p role="alert" className="report-error">{downloadError}</p>}
      {revise.isError&&!confirm&&<p role="alert" className="report-error">{reportError(revise.error)}</p>}
      {dirty&&<InlineAlert>Save your action review as a new draft before preview or approval.</InlineAlert>}
    </Card>
    <div className="report-split">
      <Findings record={record} context={context}/>
      <Finance record={record} context={context}/>
    </div>
    <Card>
      <SectionHeader title="Corrective actions" description="Recommendations for officer review. Actions remain separate from verified facts."/>
      {actionItems.length===0&&<EmptyState title="No corrective actions in this scope"/>}
      {actionItems.map(item=><fieldset key={item.key||item.project_id} className="report-options">
        <legend>{item.milestone_id||item.project_id}</legend>
        {item.actions.map(action=><label className="report-check" key={action.key}>
          <input type="checkbox" checked={selection.actions.includes(action.key)} disabled={!editable||revise.isPending}
            onChange={e=>change({...selection,actions:e.target.checked?[...selection.actions,action.key]:
              selection.actions.filter(value=>value!==action.key)})}/>{action.text}
        </label>)}
      </fieldset>)}
      {snapshot.commentary&&<TranslatedText text={snapshot.commentary}/>}
      <label className="report-note">Unverified officer commentary
        <textarea rows={3} maxLength={240} value={selection.commentary} disabled={!editable||revise.isPending}
          onChange={e=>change({...selection,commentary:e.target.value})}/></label>
      {(editable||canRefresh)&&<div className="report-operator"><OperatorToken optional/></div>}
      {editable&&<Button className="report-primary" disabled={!dirty||revise.isPending}
        onClick={()=>submit("/revise",{selected_actions:selection.actions,commentary:selection.commentary})}>Save action review as new draft</Button>}
    </Card>
    <Coverage record={record} context={context}/>
    <EvidenceInventory record={record} context={context}/>
    <Dialog className="report-dialog" title={"Approve exact revision "+record.version} open={confirm} onClose={event=>{
      if(lock.current) event.preventDefault();else setConfirm(false);
    }}>
      <p>Brief {record.report_id} · {facts.scope_label} · Reviewed as of {record.review_date}.</p>
      <label className="report-note">Self-declared approver
        <input aria-label="Self-declared approver" value={label} maxLength={80} disabled={revise.isPending} onChange={e=>setLabel(e.target.value)}/>
      </label>
      <label className="report-check"><input type="checkbox" checked={attested} disabled={revise.isPending}
        onChange={e=>setAttested(e.target.checked)}/> I reviewed the findings, evidence and selected actions for this exact revision.</label>
      <p className="report-muted">Approval is recorded for the local synthetic demonstration.</p>
      {revise.isError&&<p role="alert" className="report-error">{reportError(revise.error)}</p>}
      <Button className="report-primary" disabled={!attested||!label.trim()||!canApprove(record,dirty,revise.isPending)}
        onClick={()=>submit("/approve",{approver_label:label,confirmed:true})}><Check size={16}/> Approve revision</Button>
    </Dialog>
    <Dialog className="report-dialog report-pdf" title={isApproved?"Approved PDF preview":"Draft PDF preview"} open={preview}
      onClose={()=>setPreview(false)}>
      {preview&&<Suspense fallback={<LoadingState label="Loading PDF viewer"/>}>
        <PdfPage key={record.revision_id} documentId={record.revision_id} citedPage={1} fetchDocument={fetchPdf} label="Review brief PDF"/>
      </Suspense>}
    </Dialog>
  </>;
}
