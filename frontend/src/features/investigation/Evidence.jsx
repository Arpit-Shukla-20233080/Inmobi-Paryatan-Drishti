import {lazy,Suspense} from "react";
import {Link,useParams} from "react-router";
import {api} from "../../services/api";
import {useEvidence,useRead} from "../../services/queries";
import {Card,InlineAlert,LoadingState,PageHeader,SectionHeader} from "../../components/ui";
import {positiveId,projectPath,useInvestigation} from "./navigation";
import {Facts,QueryState,SourceList,WorkspaceMeta,readable,sourceDate,sourcePosition} from "./shared";
import {assistantHref} from "../assistant/contracts";
import {useAssistantSession} from "../assistant/session";
import "./investigation.css";

const PdfPage=lazy(()=>import("./PdfPage"));

export function verifiedPassage(ref,source) {
  if(ref?.association_status!=="VERIFIED"||ref.evidence_id!==source?.evidence_id||ref.document_id!==source.document_id||
    ref.ordinal!==source.ordinal||ref.document_version!==source.document_version||!ref.quotation||!Array.isArray(ref.original_source_offsets)) return null;
  const [start,end]=ref.original_source_offsets;
  return Number.isInteger(start)&&start>=0&&Number.isInteger(end)&&end>start&&
    Array.from(source.page_text||"").slice(start,end).join("")===ref.quotation?ref.quotation:null;
}

export function OriginalRow({source,role}) {
  const statusFields=["status","last_updated","due_date"];
  const highlight=["REGISTER_STATUS","DEADLINE"].includes(role)?statusFields:[];
  const fields=Object.entries(source.fields||{});
  return <div className="table-wrap"><table className="original-row">
    <caption>Original CSV data row {source.ordinal}</caption><thead><tr><th scope="col">Original column</th><th scope="col">Original value</th></tr></thead>
    <tbody>{fields.map(([key,value])=><tr key={key} data-relevant={highlight.includes(key)}><th scope="row">{key}</th>
      <td>{value===""?<span className="muted">Blank in original</span>:String(value)}</td></tr>)}</tbody>
  </table></div>;
}

function SourceMetadata({source,role}) {
  return <Facts values={[
    ["Document","ID "+source.document_id+" · version "+source.document_version],["Source type",source.source_type==="CSV_ROW"?"CSV register":source.source_type==="PDF_PAGE"?"Inspection PDF":source.source_type],
    ["Exact location",sourcePosition(source)],["Source-effective date",sourceDate(source)||"Undated"],
    ["Project",source.project_id],["Milestone scope",source.applicable_milestone_ids?.join(", ")||null],
    ["Association",readable(source.association_status)],["Role",role?readable(role):null],
  ]}/>;
}

function PdfDocument({source}) {
  if(!positiveId(source.document_id)||!positiveId(source.ordinal)) return <InlineAlert>The cited PDF document or page is invalid.</InlineAlert>;
  return <Suspense fallback={<LoadingState label="Loading the local PDF viewer"/>}>
    <PdfPage key={source.document_id+"/"+source.ordinal} documentId={source.document_id} citedPage={source.ordinal}/>
  </Suspense>;
}

function ComparisonSource({ref,title,decision,inView=false}) {
  const {date,link}=useInvestigation();
  const query=useEvidence(ref?.evidence_id,date);
  const source=query.data?.data;
  return <Card><SectionHeader title={title} description={ref?sourceDate(ref):undefined}/>
    {!ref?<p>Applicable source unavailable.</p>:!source||query.isError?
      <QueryState query={query} label="Loading original source" missing="Source unavailable for this date"/>:<>
        <h3>{source.source_filename}</h3>
        <SourceMetadata source={source} role={ref.role}/>
        {source.source_type==="CSV_ROW"?<OriginalRow source={source} role={ref.role}/>:<>
          {verifiedPassage(ref,source)&&<blockquote className="invest-quote">{verifiedPassage(ref,source)}</blockquote>}
          {inView&&<PdfDocument source={source}/>}
        </>}
        <Link className="button" to={link("/evidence/"+source.evidence_id,{project_id:decision.project_id,
          milestone_id:decision.milestone_id,role:ref.role})}>Open exact {source.source_type==="CSV_ROW"?"register row":"inspection page"}</Link>
      </>}
  </Card>;
}

export function EvidenceComparison({decision,refs}) {
  const register=refs.find(ref=>ref.source_type==="CSV_ROW"&&ref.role==="REGISTER_STATUS")||refs.find(ref=>ref.source_type==="CSV_ROW");
  const inspection=refs.find(ref=>ref.source_type==="PDF_PAGE"&&ref.role==="BLOCKER_OPEN")||refs.find(ref=>ref.source_type==="PDF_PAGE");
  return <div className="invest-stack"><Card>
    <SectionHeader title="Compare original sources" description={decision.milestone_id}/>
    <p>{decision.reasons?.join(" ")||"A derived explanation is unavailable for this milestone."}</p>
    <SourceList refs={refs} project={decision.project_id} milestone={decision.milestone_id}/>
  </Card><div className="invest-compare-grid">
    <ComparisonSource ref={register} title="Original register row" decision={decision}/>
    <ComparisonSource ref={inspection} title="Original inspection page" decision={decision} inView/>
  </div></div>;
}

export default function Evidence() {
  const {evidenceId}=useParams();
  const {date,search,params,link}=useInvestigation();
  const id=positiveId(evidenceId);
  const session=useAssistantSession();
  const cited=session?.citation(search.get("assistant_turn"),search.get("citation"),id);
  const applicableCitation=cited?.turn.response.review_date===date?cited.item:null;
  const riskId=positiveId(search.get("risk_id"));
  const reportId=positiveId(search.get("report")),revisionId=positiveId(search.get("report_revision"));
  const sourceRef=positiveId(search.get("source_ref"));
  const report=useRead("/reports/"+reportId+"/revisions/"+revisionId,{}, {enabled:!!(reportId&&revisionId&&sourceRef)});
  const milestone=search.get("milestone_id");
  const role=search.get("role");
  const project=search.get("project_id");
  const query=useEvidence(id,date);
  const risk=useRead("/risks/"+riskId,params,{enabled:!!id&&!!riskId});
  const decision=useRead("/milestones/"+encodeURIComponent(milestone||""),{...params,...(project?{project_id:project}:{})},
    {enabled:!!id&&!!milestone&&!riskId});
  const source=query.data?.data;
  const refs=risk.data?.data.citations||decision.data?.data.source_citations||[];
  const matched=refs.filter(ref=>ref.evidence_id===id&&ref.document_id===source?.document_id&&ref.ordinal===source?.ordinal);
  const answerReferences=applicableCitation?[...(applicableCitation.excerpts||[]),applicableCitation.source]:[];
  const answerReference=answerReferences.find(ref=>verifiedPassage(ref,source))||
    answerReferences.find(ref=>ref.evidence_id===id&&ref.document_id===source?.document_id&&ref.ordinal===source?.ordinal&&ref.association_status==="VERIFIED");
  const reportRecord=report.data?.data;
  const selected=reportRecord?.review_date===date&&reportRecord.snapshot.facts.sources.find(item=>item.number===sourceRef&&
    item.evidence_id===id&&item.document_id===source?.document_id&&item.version===source.document_version&&item.ordinal===source.ordinal);
  const reportReference=selected?{...source,quotation:selected.quotation,original_source_offsets:selected.offsets,
    role:selected.roles[0]}:null;
  const reference=answerReference||reportReference||matched.find(ref=>ref.role===role)||matched.find(ref=>ref.quotation)||matched[0];
  const sourceRole=reference?.role||(answerReference&&applicableCitation.roles?.find(value=>["REGISTER_STATUS","DEADLINE"].includes(value)));
  const passage=verifiedPassage(reference,source);
  const relatedMilestone=source?.applicable_milestone_ids?.includes(milestone)?milestone:
    source?.applicable_milestone_ids?.length===1?source.applicable_milestone_ids[0]:null;
  let originalLink;
  if(positiveId(source?.document_id)) originalLink=api.defaults.baseURL+"/documents/"+source.document_id+"/content"+
    (source.source_type==="PDF_PAGE"&&positiveId(source.ordinal)?"#page="+source.ordinal:"");
  return <div className="invest">
    <PageHeader title="Original evidence" description={source?.source_filename}><WorkspaceMeta envelope={query.data} date={date}/></PageHeader>
    {!id?<Card><p role="alert">Invalid evidence identifier.</p></Card>:query.error?.code==="EVIDENCE_OUTSIDE_CUTOFF"?
      <Card><p role="alert">This source falls outside the selected review date. Choose a later review date to inspect it as reference.</p></Card>:
      !source||query.isError?<QueryState query={query} label="Resolving evidence" missing="Evidence not found"/>:<>
        <div className="invest-actions">
          {reportRecord&&<Link to={link("/reports",{report:reportId,revision:revisionId})}>Return to report revision</Link>}
          {cited&&<Link to={assistantHref(cited.turn.scope,{project:cited.turn.scope.project,milestone:cited.turn.scope.milestone})}>Return to conversation</Link>}
          {source.project_id&&<Link to={link(projectPath(source.project_id),{milestone_id:relatedMilestone,tab:"evidence"})}>Project evidence and comparison</Link>}
          {source.project_id&&source.association_status==="VERIFIED"&&<Link to={assistantHref({date,riskWindow:params.risk_window_days},
            {project:source.project_id,milestone:relatedMilestone,preset:"inspection",from:"evidence",evidence:id})}>AI Assistant</Link>}
          {riskId&&risk.data?.data&&<Link to={link("/risks",{risk_id:riskId,project_id:risk.data.data.project_id,milestone_id:risk.data.data.milestone_id})}>Return to risk</Link>}
          {originalLink&&<a className="button" target="_blank" rel="noreferrer" href={originalLink}>Open original document</a>}
        </div>
        <div className={source.source_type==="PDF_PAGE"?"invest-evidence-grid":"invest-stack"}>
          <Card><SectionHeader title={source.source_filename} description={"Evidence "+source.evidence_id}/>
            <SourceMetadata source={source} role={sourceRole}/>
            {(source.source_type!=="PDF_PAGE"&&source.source_type!=="CSV_ROW"&&(source.source_type?.includes("FIELD_REPORT")||source.original_text!=null||source.page_text!=null||source.field_report))&&<section><h3>Original field report</h3><p className="preserve-text">{source.original_text??source.field_report?.original_text??source.page_text??"Original text unavailable"}</p><p>{[source.channel??source.field_report?.channel,source.reporter_name??source.field_report?.reporter_name,source.effective_date].filter(Boolean).join(" · ")}</p></section>}
            {source.source_type==="CSV_ROW"&&<OriginalRow source={source} role={sourceRole}/>}
            {source.source_type==="PDF_PAGE"&&<>
              {passage&&<><h3>Verified quotation</h3><blockquote className="invest-quote">{passage}</blockquote>
                <p className="muted">The quotation refers to the cited page. Its visual position is unavailable.</p></>}
              {source.page_text&&<details><summary>Read original text of cited page</summary><pre className="invest-page-text">{source.page_text}</pre></details>}
            </>}
          </Card>
          {source.source_type==="PDF_PAGE"&&<PdfDocument source={source}/>}
        </div>
      </>}
    {!source&&<Link to={link("/projects")}>Browse projects</Link>}
  </div>;
}

