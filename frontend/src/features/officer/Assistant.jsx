import { useEffect, useRef, useState } from "react";
import { useLocation, useSearchParams } from "react-router";
import { Card } from "../../components/ui";
import { Go, Sources, useOfficer, useGo, useRecord } from "./shared";
import { GenerateReport } from "./ReportAction";
import { VoiceInput, VoiceReply } from "../assistant/Voice";
import { languages } from "../../lib/workspaceLanguage";

export function AssistantPage() {
  const [params] = useSearchParams();
  const { grant, conversations } = useOfficer();
  const context = params.has("key") ? Object.fromEntries(params) : conversations.last || grant;
  if (!context) return <p>No active assignment.</p>;
  return <Assistant level={context.level} scopeKey={context.key} caseId={context.case_id}
    milestone={context.milestone_id} evidence={context.evidence_id} full />;
}

export function Assistant({level, scopeKey, caseId, milestone, evidence, full=false}) {
  const { date } = useOfficer();
  const context = {level, key:scopeKey, ...(caseId ? {case_id:Number(caseId)} : {}),
    ...(milestone ? {milestone_id:milestone} : {}), ...(evidence ? {evidence_id:Number(evidence)} : {})};
  const thread = JSON.stringify([date,context]);
  return <Conversation key={thread} thread={thread} context={context} full={full}/>;
}

function Conversation({thread,context,full}) {
  const {call, user, date, conversations} = useOfficer();
  const saved = conversations.threads.get(thread);
  const [turns, setTurns] = useState(saved?.turns || []);
  const [draft, setDraft] = useState(saved?.draft || "");
  const [language, setLanguage] = useState(saved?.language || user.language || "en");
  const [editing, setEditing] = useState(false);
  const active = useRef(null);
  const go = useGo(), location=useLocation();
  const projects = useRecord("projects",{enabled:editing});
  useEffect(() => {
    conversations.last=context;
    conversations.threads.set(thread,{turns,draft,language});
  }, [conversations, context, thread, turns, draft, language]);
  useEffect(() => () => {
    active.current?.abort();
    const value=conversations.threads.get(thread);
    if (value) value.turns=value.turns.map(t=>t.pending?{...t,pending:false,error:"Request interrupted. Retry this question."}:t);
  },[thread,conversations]);
  const update=(id,patch)=>setTurns(items=>items.map(t=>t.id===id?{...t,...patch}:t));
  async function ask(text, retry) {
    const question=text.trim();
    if(!question || active.current) return;
    const controller=new AbortController();
    active.current=controller;
    const id=retry?.id||crypto.randomUUID();
    const previous=retry?.previous||turns.findLast(t=>t.answer)?.answer.topic;
    if(retry) update(id,{pending:true,error:null,answer:null});
    else { setTurns(items=>[...items,{id,question,previous,language,pending:true}]); setDraft(""); }
    try {
      const answer=await call("assistant",{body:{...context,language:retry?.language||language,conversation:true,
        question,previous_topic:previous},signal:controller.signal});
      if(!controller.signal.aborted) update(id,{answer,pending:false});
    } catch(e) {
      if(!controller.signal.aborted) update(id,{error:e.message,pending:false});
    } finally { if(active.current===controller) active.current=null; }
  }
  const busy=turns.some(t=>t.pending);
  const Heading=full?"h1":"h2";
  return <Card>
    <Heading>AI Assistant</Heading>
    <p>{context.level} · {context.key}{context.case_id && " · Case "+context.case_id}
      {context.milestone_id && " · "+context.milestone_id}{context.evidence_id && " · Evidence #"+context.evidence_id} · {date}</p>
    <div className="op-actions">
      {!full && <Go to="assistant" params={context}>Open conversation</Go>}
      <button onClick={()=>setEditing(!editing)} aria-expanded={editing}>Change context</button>
      {context.case_id&&<Go to={"cases/"+context.case_id}>Inspect case</Go>}
    </div>
    {editing&&<label>Investigation scope<select defaultValue="" onChange={e=>{
      if(e.target.value) go("assistant",JSON.parse(e.target.value));
    }}><option value="">Select an assignment or project</option>
      {user.assignments.map(a=><option key={a.level+a.key} value={JSON.stringify({level:a.level,key:a.key})}>{a.key} · {a.level}</option>)}
      {user.assignments.some(a=>a.level==="state") && [...new Set(projects.data?.map(p=>p.district)||[])].sort().map(key=>
        <option key={"district/"+key} value={JSON.stringify({level:"district",key})}>{key} · district</option>)}
      {projects.data?.map(p=><option key={p.project} value={JSON.stringify({level:"project",key:p.project})}>{p.project} · {p.district}</option>)}
    </select></label>}
    <div aria-live="polite" className="op-conversation">{turns.map(t=><article key={t.id}>
      <h3>{t.question}</h3>
      {t.pending&&<p role="status">Checking the local model and dated records…</p>}
      {t.error&&<p role="alert">{t.error} <button disabled={busy} onClick={()=>ask(t.question,t)}>Retry question</button></p>}
      {t.answer&&<section aria-label="Assistant answer">
        <p>{t.answer.message}</p>{t.answer.notes?.map(n=><p key={n}>{n}</p>)}
        <VoiceReply text={t.answer.message} language={t.answer.rendered_language || "en"} call={call}/>
        <small>{t.answer.inference?.method==="local_intent"?"Interpreted by "+t.answer.inference.model:
          "Verified record lookup"}{t.answer.inference?.error_code && " · Local model unavailable ("+t.answer.inference.error_code+")"}</small>
        {t.answer.inference?.method==="local_intent" && <details><summary>Model request details</summary>
          <p>{t.answer.inference.prompt_tokens} input tokens · {t.answer.inference.generated_tokens} output tokens
          {" · "+Math.round(t.answer.inference.load_ms||0)+" ms model load"}</p></details>}
        {t.answer.inference?.error_code && <button disabled={busy} onClick={()=>ask(t.question,t)}>Retry with local model</button>}
        <div className="op-actions">{t.answer.events?.map(e=><Go key={e.event_id} to={"cases/"+e.case_id} params={{event:e.event_id,return:location.pathname+location.search}}>
          Case {e.case_id} · Event {e.event_id} · {e.state}{e.date && " · "+e.date}</Go>)}</div>
        {t.answer.sources?.length>0&&<details><summary>Evidence ({t.answer.sources.length} of {t.answer.source_count})</summary>
          <Sources refs={t.answer.sources}/></details>}
      </section>}
    </article>)}</div>
    <form onSubmit={e=>{e.preventDefault();ask(draft);}}>
      <label>Conversation language<select value={language} disabled={busy} onChange={e=>setLanguage(e.target.value)}>
        {Object.entries(languages).map(([code,name])=><option key={code} value={code}>{name}</option>)}
      </select></label>
      {!busy && <VoiceInput key={language} language={language} draft={draft} setDraft={setDraft} limit={900} call={call}/>}
      <label>Assistant question<textarea rows="2" maxLength={900} value={draft}
        onChange={e=>setDraft(e.target.value)} placeholder="Ask about the finding, spending or next action"/></label>
      <button className="op-primary" disabled={busy||!draft.trim()}>Send question</button>
    </form>
    {!turns.length && <details><summary>Suggested questions</summary><div className="op-actions">
      {(context.case_id?["What’s actually wrong here?","What should I do first?","Who can authorize that?","Has this happened before?"]:
        ["What requires attention?","How much has been spent?"]).map(q=><button key={q} onClick={()=>setDraft(q)}>{q}</button>)}
    </div></details>}
    {(full||turns.length>0)&&<div className="op-actions"><Go to={"audits/"+context.level+"/"+encodeURIComponent(context.key)}>Inspect finance breakdown</Go>
      <GenerateReport context={context}/></div>}
  </Card>;
}

