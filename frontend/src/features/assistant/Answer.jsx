import {ToolTimeline} from "./ToolTimeline";
import {VoiceReply} from "./Voice";
import {Link} from "react-router";
import {AlertCircle,CheckCircle2,Compass,FileText} from "lucide-react";
import {Button,StatusBadge,formatMoney,formatPercent} from "../../components/ui";
import {readable,sourceDate,sourcePosition} from "../investigation/shared";
import {ActionCard} from "./ActionCard";
import {answerStatuses,citationHref,safeCitations} from "./contracts";

const toolNames=new Set(["query_project_register","retrieve_inspection_evidence","cross_document_audit",
  "stage_escalation_notice","stage_verification_task","auto_populate_review_brief","navigate_workspace_view"]);
const traceStages=new Set(["tool","agent","planning","planner","generation","validation","routing","assembly","draft","draft_correction","completion","model"]);
const traceStatuses=new Set(["RESOLVED","SUCCEEDED","PASSED","FILTERED","ABSTAINED","OK","ANSWERED","PARTIAL",
  "INSUFFICIENT_EVIDENCE","CLARIFICATION_REQUIRED","NOT_FOUND","UNSUPPORTED_REQUEST","SERVICE_UNAVAILABLE","FAILED","INTERRUPTED"]);
const operationNames=new Set(["portfolio_summary","get_project","list_projects","get_milestone","get_milestone_decision",
  "get_financials","list_risks","get_blocker_history","list_review_candidates","get_register_evidence","get_page",
  "semantic_search","list_project_evidence","list_milestone_evidence","decision_packet","Plan","HybridDraft","local-evidence/1"]);
const metric=(n)=>Number.isFinite(n)&&n>=0?n:null;

function Citation({turn,item,compact=false}) {
  const {label,source}=item;
  return <Link className={compact?"assistant-citation-chip":"assistant-source"} to={citationHref(turn,item)}>
    <FileText size={15} aria-hidden="true"/> <span>{compact?"["+label+"] "+sourcePosition(source):source.source_filename}
      {!compact&&<small>{sourcePosition(source)} · {sourceDate(source)||"Undated"}{source.project_id?" · "+source.project_id:""}
        {source.applicable_milestone_ids?.length?" · "+source.applicable_milestone_ids.join(", "):""}</small>}</span>
  </Link>;
}

export function CitationList({turn,items,showExcerpt=false}) {
  return <ul className="assistant-source-list">{items.map(item=><li key={item.label}>
    <Citation turn={turn} item={item}/>
    {showExcerpt&&(item.excerpts?.find(ref=>ref.quotation)?.quotation||item.source.quotation)&&
      <blockquote>{item.excerpts?.find(ref=>ref.quotation)?.quotation||item.source.quotation}</blockquote>}
    {showExcerpt&&item.source.source_field&&<small>Source field · {item.source.source_field}</small>}
  </li>)}</ul>;
}

function ExecutionTrace({answer}) {
  const report=answer.validation;
  const traced=(answer.trace||[]).filter(step=>traceStages.has(step.stage)||toolNames.has(step.scope?.tool));
  const facts=[
    ["Retrieval strategy",answer.retrieval_strategy],["Intent",readable(answer.intent)],
    ["MCP calls",metric(answer.tool_call_count)],["Local model calls",metric(answer.model_call_count)],
    ["Generation",answer.generation_method==="local_qwen_extractive"?"Local Qwen extractive":readable(answer.generation_method)],
    ["Release validation",report.validation_status],["Policy",report.validation_policy_version],
    ["Supported claims",metric(report.supported_claims)],["Validated citations",metric(report.validated_citation_count)],
    ["Total duration",metric(answer.duration_ms)?.toFixed(1)+" ms"],["Validation time",metric(report.validation_duration_ms)?.toFixed(3)+" ms"],
  ];
  return <details className="assistant-details"><summary>Execution details</summary>
    <dl className="assistant-trace-facts">{facts.filter(([,value])=>value!=null&&!String(value).startsWith("undefined"))
      .map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    {traced.length>0&&<ol className="assistant-trace">{traced.map((step,index)=>{
      const tool=toolNames.has(step.scope?.tool)?step.scope.tool:null;
      const op=operationNames.has(step.operation)?step.operation:null;
      const duration=metric(step.duration_ms);
      return <li key={index}><span><strong>{tool||readable(step.stage)}</strong>{op&&" · "+op}</span>
        <small>{traceStatuses.has(step.status)?step.status+" · ":""}{duration!=null?duration.toFixed(1)+" ms":""}</small></li>;
    })}</ol>}
  </details>;
}

function FinancialFigures({claims}) {
  const financial=claims.find(claim=>Number.isSafeInteger(claim.values?.approved_rupees)&&Number.isSafeInteger(claim.values?.spent_rupees));
  if(!financial) return null;
  const values=financial.values;
  return <dl className="assistant-trace-facts assistant-financial" aria-label="Validated financial figures">
    {[
      ["Approved budget",formatMoney(values.approved_rupees)],["Expenditure",formatMoney(values.spent_rupees)],
      ["Remaining",formatMoney(values.remaining_rupees)],["Utilization",formatPercent(values.utilization_pct)],
      ["Overrun",values.overrun_rupees>0?formatMoney(values.overrun_rupees):null],
    ].filter(([,value])=>value&&value!=="—").map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
  </dl>;
}

export function Answer({turn,current,onRetry,retryAllowed,previousScope}) {
  const envelope=turn.response,answer=envelope.data, resolved=answer.resolved_context;
  const [label,tone]=answerStatuses[answer.answer_status];
  const citations=safeCitations(answer);
  const claims=answer.claims.filter(item=>item.validation_result==="SUPPORTED"&&typeof item.text==="string");
  const finalAction=answer.suggested_next_actions?.at(-1);
  const actionLine=finalAction?"\nSuggested next step: "+finalAction:null;
  const text=actionLine&&answer.answer_text.endsWith(actionLine)?answer.answer_text.slice(0,-actionLine.length):answer.answer_text;
  const prior=current?.data_revision&&current.data_revision!==envelope.data_revision;
  const historical=current?.review_date&&current.review_date!==envelope.review_date;
  const Icon=answer.answer_status==="ANSWERED"?CheckCircle2:AlertCircle;
  return <article className="assistant-reply" aria-label="Assistant answer">
    <header className="assistant-reply-header"><span className={"badge tone-"+tone}><Icon size={15}/>{label}</span>
      <small>{envelope.review_date} · {resolved.milestone_id||resolved.project_id||"Portfolio"}
        {resolved.risk_window_days!=null?" · "+resolved.risk_window_days+" days":""}</small>
      {answer.llm_provider==="openai"?<span className="badge tone-purple">OpenAI · {answer.llm_model||"Model unavailable"}</span>:
        answer.model_call_count===0&&<span className="assistant-method">{answer.generation_method==="agentic_workflow"?"Agentic Workflow":"Deterministic"}</span>}
    </header>
    {answer.ui_command&&<div className="assistant-nav-pill" role="status">
      <Compass size={14} aria-hidden="true"/> Workspace updated: {[
        answer.ui_command.route,
        answer.ui_command.district&&"District "+answer.ui_command.district,
        answer.ui_command.project_id,
        answer.ui_command.category,
      ].filter(Boolean).join(" · ")}
    </div>}
    {(historical||prior||previousScope)&&<p className="assistant-snapshot">
      {historical?"Earlier review snapshot":prior?"Earlier data revision":"Earlier conversation context"} · Ask again for current evidence.</p>}
    {envelope.meta?.retrieval&&envelope.meta.retrieval!=="CURRENT"&&<StatusBadge label={"Retrieval "+readable(envelope.meta.retrieval)}/>}
    {text&&<p className="assistant-answer-text">{text}</p>}
    {text&&<VoiceReply text={answer.answer_text} language={answer.rendered_language||"en"}/>}
    <FinancialFigures claims={claims}/>
    {answer.clarification_question&&answer.clarification_question!==text&&
      <p className="assistant-answer-text">{answer.clarification_question}</p>}
    {answer.clarification_question&&<p className="muted">Choose a project in the context panel or type its identifier in your reply.</p>}
    {answer.missing_information?.length>0&&<section className="assistant-missing"><h3>Missing information</h3>
      <ul>{answer.missing_information.map((item,index)=><li key={index}>{item}</li>)}</ul></section>}
    {answer.evidence_coverage?.length>0&&<details className="assistant-details"><summary>Evidence coverage</summary>
      <ul>{answer.evidence_coverage.map((value,index)=><li key={index}>{value}</li>)}</ul></details>}
    {answer.suggested_next_actions?.length>0&&<section className="assistant-actions"><h3>Suggested follow-up</h3>
      <ul>{answer.suggested_next_actions.map((item,index)=><li key={index}>{item}</li>)}</ul></section>}
    {Array.isArray(answer.proposed_actions)&&answer.proposed_actions.length>0&&<section className="assistant-proposed-actions">
      <h3>Staged Governance Actions</h3>
      <div className="copilot-action-list">{answer.proposed_actions.map(action=><ActionCard key={action.action_id} action={action}/>)}</div>
    </section>}
    {citations.length>0&&<section className="assistant-evidence"><h3>Original sources</h3><CitationList turn={turn} items={citations} showExcerpt/></section>}
    {claims.length>0&&<details className="assistant-details"><summary>Supported claims and citations</summary>
      <ul className="assistant-claims">{claims.map((claim,index)=><li key={claim.claim_id||index}>
        <p>{claim.text}</p><div>{citations.filter(item=>claim.citation_ids?.includes(item.label))
          .map(item=><Citation key={item.label} turn={turn} item={item} compact/>)}</div>
      </li>)}</ul></details>}
    <ToolTimeline answer={answer}/><ExecutionTrace answer={answer}/>
    {answer.answer_status==="SERVICE_UNAVAILABLE"&&retryAllowed&&<Button onClick={onRetry}>Retry question</Button>}
  </article>;
}
