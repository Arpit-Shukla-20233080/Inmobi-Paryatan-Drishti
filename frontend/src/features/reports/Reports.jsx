import {useState} from "react";
import {useQueryClient} from "@tanstack/react-query";
import {Link,useNavigate} from "react-router";
import {FileText} from "lucide-react";
import {Button,Card,EmptyState,ErrorState,InlineAlert,LoadingState,PageHeader,Pagination,SectionHeader,Table} from "../../components/ui";
import {queryKey,useDashboard,useRead} from "../../services/queries";
import {positiveId,useInvestigation} from "../investigation/navigation";
import {ReportBuilder} from "./ReportBuilder";
import {ReportReview} from "./ReportReview";
import {reportPath,reportTime,status} from "./presentation";
import "./reports.css";

const columns=context=>[
  {key:"scope",label:"Brief and scope",render:row=><Link to={context.link("/reports",{report:row.report_id,revision:row.revision_id})}>
    {row.scope_label} · Brief {row.report_id}, revision {row.version}</Link>},
  {key:"review_date",label:"Review date"},
  {key:"state",label:"Status",render:row=>status(row)},
  {key:"generated",label:"Generated",render:row=>reportTime(row.generated_at)},
  {key:"approval",label:"Approval",render:row=>row.approved_at?<>{row.approver_label||"Unrecorded"}<small>{reportTime(row.approved_at)}</small></>:"Pending"},
  {key:"artifact",label:"PDF",render:row=>row.pdf_available?"Available":row.approved_at?"Awaiting artifact":"Draft preview"},
];

function History({context,report,generation}) {
  const [offset,setOffset]=useState(0),[approved,setApproved]=useState(false);
  const path=report?"/reports/"+report+"/revisions":"/reports";
  const query=useRead(path,{offset,limit:10,...(!report&&approved?{approved_only:true}:{})},{generation});
  const page=query.data?.data;
  return <Card>
    <SectionHeader title={report?"Revision history":"Report history"} description={report?
      "Open a saved revision and its recorded provenance.":"Open a brief to review its findings or retrieve an approved PDF."}
      action={!report&&<Link className="button report-primary" to={context.link("/reports",{tab:"create"})}><FileText size={16}/> Create review brief</Link>}/>
    {!report&&<label className="report-check"><input type="checkbox" checked={approved}
      onChange={e=>{setApproved(e.target.checked);setOffset(0);}}/> Approved history only</label>}
    {query.isError?<ErrorState error={query.error} retry={query.refetch}/>:!page?<LoadingState label="Loading saved briefs"/>:
      !page.total?<EmptyState title={approved?"No approved briefs":"No review briefs yet"}/>:<>
        <Table caption={report?"Saved revisions":"Saved review briefs"} rows={page.items} columns={columns(context)} getKey={row=>row.revision_id}/>
        <Pagination page={page} onChange={setOffset}/></>}
  </Card>;
}

export default function Reports() {
  const context=useInvestigation();
  const client=useQueryClient(),navigate=useNavigate();
  const report=positiveId(context.search.get("report")),revision=positiveId(context.search.get("revision"));
  const broken=context.search.has("report")&&!report||context.search.has("revision")&&(!report||!revision);
  const creating=context.search.get("tab")==="create";
  const dashboard=useDashboard(context.params);
  const meta=dashboard.data;
  const generation=meta?.data_revision+"/"+meta?.freshness_status;
  const head=useRead("/reports/"+report,{}, {enabled:!!report&&!revision,generation});
  const target=revision||head.data?.data.revision_id;
  const detail=useRead(report&&target?reportPath(report,target):"/reports",{}, {enabled:!!report&&!!target,generation});
  function open(response) {
    const item=response.data;
    client.setQueryData([...queryKey(reportPath(item.report_id,item.revision_id),{}),generation],response);
    navigate(context.link("/reports",{report:item.report_id,revision:item.revision_id,
      review_date:item.review_date,risk_window_days:item.risk_window_days}));
  }
  return <div className="reports">
    <PageHeader title="Reports" description="Prepare a weekly project review brief from original monitoring evidence.">
      <span className="synthetic"><span/> Synthetic data · Local operation</span>
    </PageHeader>
    <nav className="tab-row" aria-label="Report views">
      <Button aria-pressed={!creating&&!report} onClick={()=>context.set({tab:null,report:null,revision:null})}>Report history</Button>
      <Button aria-pressed={creating} onClick={()=>context.set({tab:"create",report:null,revision:null})}>Create review brief</Button>
    </nav>
    {broken?<InlineAlert>The report or revision identifier is invalid.</InlineAlert>:creating?
      <ReportBuilder context={context} onCreated={open}/>:report?
      <>{head.isError||detail.isError?<ErrorState error={head.error||detail.error} retry={head.isError?head.refetch:detail.refetch}/>:
        !detail.data?<LoadingState label="Loading exact report revision"/>:
        <ReportReview key={detail.data.data.revision_id} record={detail.data.data} context={context} onRevision={open} reread={detail.refetch}/>}
        <History key={report} report={report} generation={generation} context={context}/></>:
      <History generation={generation} context={context}/>}
  </div>;
}
