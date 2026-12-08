import {useMemo, useState} from "react";
import {useMutation, useQuery, useQueryClient} from "@tanstack/react-query";
import {Link} from "react-router";
import {Button, Card} from "../../components/ui";
import {officerRequest} from "../../services/api";
import {languages} from "../../lib/workspaceLanguage";
import {RequestState} from "../../components/RequestState";
import {OperatorToken} from "./Uploads";
import {useProcessing} from "./contracts";
import {ChannelSimulator} from "./ChannelSimulator";

const affected=/^\/(?:sources|documents|projects|milestones|dashboard|risks|blockers|financials|evidence|review-candidates|analytics|precedents|agent|channels)(?:\/|$)/;
export function refreshAfterFiling(client){
  return client.invalidateQueries({predicate:({queryKey})=>queryKey[0]==="api"&&affected.test(queryKey[1])});
}
function sample(date,language){
  const ids=date>="2026-11-18"?"SYN-P0006-M02":date==="2026-11-17"?"SYN-P0034-M04":null;
  if(!ids)return null;
  const messages={en:"Work is progressing.",hi:"कार्य प्रगति पर है।",awa:"काम चलत बा।"};
  return ids+": "+messages[language];
}
function DraftReview({draft,date,token,view}){
  const client=useQueryClient();
  const submit=useMutation({mutationFn:()=>officerRequest("/intake/submit",{token,body:{draft,confirm_ingest:true}}),
    onSuccess:()=>refreshAfterFiling(client)});
  const outcome=submit.data?.data;
  const officer=draft.target_officer,fields=draft.prefilled_fields;
  return <Card><h3>Review draft</h3><p>{draft.draft_id} · Saved review {date} · {languages[draft.detected_language]}</p>
    <h4>Original report</h4><p className="preserve-text">{draft.original_text}</p><h4>Canonical English</h4><p>{draft.english_canonical??"Verified translation unavailable"}</p>
    <dl className="officer-facts">{[["Project",draft.matched_project_id],["Milestone",draft.matched_milestone_id],["Match confidence",Math.round(draft.confidence*100)+"%"],
      ["Issue",draft.detected_issue_type],["Recommended form",draft.recommended_form.code+" · "+draft.recommended_form.name],["Routed officer",officer&&[officer.role,officer.district].filter(Boolean).join(" · ")],
      ["Signal",fields.status_signal],["Severity",fields.severity],["Effective date",fields.effective_date],["Summary",fields.summary]].map(([key,val])=><div key={key}><dt>{key}</dt><dd>{val??"Not recorded"}</dd></div>)}</dl>
    {draft.contradicts_green_register&&<p role="status">Hidden GREEN warning · field evidence contradicts the register.</p>}
    <Button disabled={!token||!draft.matched_project_id||!draft.matched_milestone_id||submit.isPending||submit.isSuccess} onClick={()=>submit.mutate()}>Confirm &amp; File</Button>
    {!submit.isIdle&&<RequestState query={submit}/>}
    {outcome&&<p role="status">{outcome.status} · Risk recomputed: {outcome.risk_recomputed?"Yes":"No"} · New alert triggered: {outcome.new_alert_triggered?"Yes":"No"} · <Link to={view.link("/evidence/"+outcome.evidence_id,{review_date:date})}>Evidence {outcome.evidence_id}</Link></p>}
  </Card>;
}
function DraftEditor({view,token}){
  const [message,setMessage]=useState(""),[language,setLanguage]=useState("auto");
  const make=useMutation({mutationFn:body=>officerRequest("/intake/guided-draft",{body})});
  const draft=make.data?.data;
  const current=draft&&make.variables.raw_text===message&&make.variables.source_language===language;
  function change(value){setMessage(value);make.reset();}
  return <><Card><h2>Guided field intake</h2><label>Report language<select value={language} onChange={e=>{setLanguage(e.target.value);make.reset();}}><option value="auto">Detect language</option>
    {Object.entries(languages).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
    <div className="filter-bar">{Object.entries(languages).map(([id,label])=><Button key={id} disabled={!sample(view.date,id)} onClick={()=>{setLanguage(id);change(sample(view.date,id));}}>{label} sample</Button>)}</div>
    {!sample(view.date,"en")&&<p>No sample register available for this review date.</p>}
    <label>Field report<textarea maxLength={900} value={message} onChange={e=>change(e.target.value)}/></label>
    <Button disabled={!message.trim()||make.isPending} onClick={()=>make.mutate({raw_text:message,source_language:language,channel:"web",review_date:view.date})}>Create draft</Button>
    {!make.isIdle&&<RequestState query={make}/>}</Card>
    {current&&<DraftReview key={draft.draft_id} {...{draft,token,view}} date={make.data.review_date}/>}</>;
}
function SavedDraft({id,view,token,session}){
  const q=useQuery({queryKey:["api","/intake/drafts/"+encodeURIComponent(id),session],enabled:!!token,gcTime:0,retry:false,
    queryFn:({signal})=>officerRequest("/intake/drafts/"+encodeURIComponent(id),{token,signal})});
  return <>{token&&<RequestState query={q} missing="Draft missing or expired"/>}
    {q.isSuccess&&<DraftReview draft={q.data.data} date={q.data.review_date} {...{view,token}}/>}
    <Link to={view.link("/data",{tab:"field-intake"})}>Start a new draft</Link></>;
}
export function FieldIntake({view,tab}){
  const {token}=useProcessing();
  const session=useMemo(()=>token?crypto.randomUUID():null,[token]);
  const id=view.search.get("draft_id");
  return <><Card><OperatorToken/>{!token&&<p>Enter the operator token to reopen, file or view channel events.</p>}</Card>
    {tab==="channels"?<ChannelSimulator key={session} {...{view,token,session}}/>:id?<SavedDraft key={String(session)+id} {...{id,view,token,session}}/>:
      <DraftEditor key={view.date} {...{view,token}}/>}</>;
}
