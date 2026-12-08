import {investigationLink,positiveId,projectPath} from "../investigation/navigation";

export const QUESTION_LIMIT=1000;
export const presets={
  audit:"Audit the selected records for hidden GREEN contradictions and cite the original evidence.",
  explain:"What evidence supports this monitoring decision?",
  risk:"Why is this milestone at risk?",
  inspection:"What does the latest applicable inspection say?",
  finance:"How much has been spent?",
  handovers:"Which handovers are at risk in the selected window?",
};
export const answerStatuses={
  ANSWERED:["Answered","teal"],PARTIAL:["Partial answer","amber"],
  INSUFFICIENT_EVIDENCE:["Insufficient evidence","gray"],NOT_FOUND:["Record not found","gray"],
  CLARIFICATION_REQUIRED:["Clarification needed","blue"],UNSUPPORTED_REQUEST:["Unsupported request","amber"],
  SERVICE_UNAVAILABLE:["Service unavailable","gray"],
};
export const scopeKey=scope=>JSON.stringify([scope.date,scope.riskWindow,scope.project||null,scope.milestone||null]);

export function questionsFor(scope) {
  if(scope.milestone) return ["What is the planned handover date?","Is a verified revised handover date available?",
    "What evidence supports the monitoring decision?",
    "Stage an escalation notice for "+scope.milestone+" and create a follow-up verification task"];
  if(scope.project) return ["Audit "+scope.project+" across S01, S10, S11, S12 and stage required actions",
    "What does the latest applicable inspection say?",
    "Draft a review brief for "+scope.project,
    "How much has been spent on this project?"];
  return ["Filter the map to hidden GREEN handover risks and focus the riskiest project",
    "Audit critical projects and stage escalation notices for officer review",
    "Draft a DM review brief from critical handover risks",
    "Which handovers are at risk in the next "+scope.riskWindow+" days?",
    "How much of the approved budget has been spent?"];
}

export function boundedContext(envelope,scope) {
  const answer=envelope?.data;
  const prior=answer?.resolved_context;
  if(!["ANSWERED","PARTIAL","INSUFFICIENT_EVIDENCE"].includes(answer?.answer_status)||
    !prior||prior.review_date!==scope.date||prior.risk_window_days!==scope.riskWindow) return null;
  return {project_id:prior.project_id||null,milestone_id:prior.milestone_id||null,review_date:prior.review_date,
    risk_window_days:prior.risk_window_days,previous_intent:prior.previous_intent||answer.intent};
}

export function assistantQuestion(question,scope,previous) {
  return {question:question.trim(),review_date:scope.date,risk_window_days:scope.riskWindow,
    ...(!previous&&scope.project?{selected_project_id:scope.project}:{}),
    ...(!previous&&scope.milestone?{selected_milestone_id:scope.milestone}:{}),
    ...(previous?{context:previous}:{})};
}

export function isReleased(envelope) {
  const answer=envelope?.data,report=answer?.validation;
  return !!report&&typeof envelope.request_id==="string"&&answer.request_id===envelope.request_id&&
    report.request_id===envelope.request_id&&report.validation_policy_version==="local-evidence/1"&&
    ["PASSED","FILTERED","ABSTAINED"].includes(report.validation_status)&&Object.hasOwn(answerStatuses,answer.answer_status)&&
    typeof answer.answer_text==="string"&&Array.isArray(answer.claims)&&Array.isArray(answer.citations)&&!!answer.resolved_context;
}

export function safeCitations(answer) {
  const ids=new Set(answer.citation_ids||[]);
  return answer.citations.filter(item=>ids.has(item.label)&&positiveId(item.source?.evidence_id)&&positiveId(item.source?.document_id)&&
    positiveId(item.source?.ordinal)&&["CSV_ROW","PDF_PAGE"].includes(item.source.source_type));
}

export function assistantHref(context,{project,milestone,preset,from,risk,evidence}={}) {
  return investigationLink("/assistant",context,{project_id:project,milestone_id:milestone,
    ...(Object.hasOwn(presets,preset)?{suggest:preset}:{}),from,risk_id:positiveId(risk),evidence_id:positiveId(evidence)});
}

export function originHref(scope,origin) {
  const fields={project_id:scope.project,milestone_id:scope.milestone};
  if(origin.from==="overview") return investigationLink("/",scope);
  if(origin.from==="map") return investigationLink("/map",scope,fields);
  if(origin.from==="projects") return investigationLink("/projects",scope);
  if(origin.from==="project"&&scope.project) return investigationLink(projectPath(scope.project),scope,fields);
  if(origin.from==="risks") return investigationLink("/risks",scope,{...fields,risk_id:positiveId(origin.risk)});
  if(origin.from==="financials") return investigationLink("/financials",scope,{project_id:scope.project});
  if(origin.from==="evidence"&&positiveId(origin.evidence)) return investigationLink("/evidence/"+origin.evidence,scope,fields);
  return null;
}

export function citationHref(turn,item) {
  const answer=turn.response.data, context=answer.resolved_context, source=item.source;
  const milestone=context.milestone_id&&source.applicable_milestone_ids?.includes(context.milestone_id)?context.milestone_id:
    source.applicable_milestone_ids?.length===1?source.applicable_milestone_ids[0]:null;
  return investigationLink("/evidence/"+source.evidence_id,{
    date:turn.response.review_date,riskWindow:context.risk_window_days??turn.scope.riskWindow,
  },{project_id:source.project_id,milestone_id:milestone,assistant_turn:turn.id,citation:item.label});
}

export function requestFailure(error) {
  const code=error?.code;
  if(code==="CLIENT_TIMEOUT") return {status:"timeout",message:"The local assistant did not respond before the client deadline.",retryable:true};
  if(code==="ASSISTANT_BUSY"||error?.status===429) return {status:"failed",message:"The local assistant is busy. Wait briefly before retrying.",retryable:true};
  if(code==="MONITORING_NOT_CURRENT"||code==="DATA_REVISION_CHANGED") return {status:"failed",message:"Monitoring data is updating. Try again when current.",retryable:true};
  return {status:"failed",message:error?.status===503?"The assistant service is unavailable.":
    error?.status?"The assistant could not accept this request.":"The local assistant could not be reached.",
    retryable:error?.retryable===true||!error?.status};
}

