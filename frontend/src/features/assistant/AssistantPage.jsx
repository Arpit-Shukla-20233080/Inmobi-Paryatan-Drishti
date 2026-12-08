import {Firewall} from "./Firewall";
import {VoiceInput} from "./Voice";
import {useReview} from "../../context";
import {useEffect,useRef,useState} from "react";
import {Link} from "react-router";
import {useQueryClient} from "@tanstack/react-query";
import {ArrowDown,Box,CircleHelp,MessageSquare,Plus,Send,Settings2} from "lucide-react";
import {Button,Card,Drawer,FreshnessIndicator,InlineAlert,PageHeader,SectionHeader,StatusBadge} from "../../components/ui";
import {useAssistantStatus,useDashboard,useMapData,useRead,useSystem} from "../../services/queries";
import {useInvestigation} from "../investigation/navigation";
import {WindowFilter,readable} from "../investigation/shared";
import {Answer,CitationList} from "./Answer";
import {originHref,presets,QUESTION_LIMIT,questionsFor,safeCitations,scopeKey} from "./contracts";
import {useAssistantSession} from "./session";

function useScope(context,dashboard) {
  const {date,riskWindow,params,search}=context;
  const projectId=search.get("project_id"),milestoneId=search.get("milestone_id");
  const generation=dashboard.data&&dashboard.data.data_revision+"/"+dashboard.data.freshness_status;
  const catalog=useMapData("/projects",params,{generation,enabled:!!dashboard.data||dashboard.isError});
  const lookup=useRead("/milestones/"+encodeURIComponent(milestoneId||""),params,{enabled:!!milestoneId&&!projectId});
  const requested=projectId||lookup.data?.data.project_id;
  const inventory=catalog.data?.data.items||[];
  const project=inventory.find(item=>item.project_id===requested);
  const milestones=useMapData("/projects/"+encodeURIComponent(project?.project_id||"")+"/milestones",params,{generation,enabled:!!project});
  const options=milestones.data?.data.items||[];
  const milestone=options.find(item=>item.milestone_id===milestoneId);
  const waiting=(!!requested&&catalog.isPending)||(!!milestoneId&&(!projectId&&lookup.isPending||!!project&&milestones.isPending));
  const invalid=!!(requested||milestoneId)&&!waiting&&(!project||!!milestoneId&&!milestone);
  return {scope:{date,riskWindow,project:requested||null,milestone:milestoneId},project,milestone,
    inventory,options,waiting,invalid,catalog};
}

function Readiness({status,system,session,disabled,refresh,monitoring,retrieval}) {
  const current=status.data?.data, infrastructure=system.data;
  const warmed=session.warm?.status==="complete";
  const backend=system.isError?"Backend unavailable":infrastructure?.storage_ready?"Backend ready":"Backend checking";
  const isOpenAI=infrastructure?.llm_provider==="openai"||current?.provider==="openai";
  const qwen=isOpenAI
    ?`OpenAI · ${current?.active_model||infrastructure?.primary_model||"gpt-4o-mini"}`
    :(status.isError?"Qwen status unavailable":current?.qwen_ready?"Qwen loaded":
      infrastructure?.ai_available?"Qwen available · not loaded":system.isPending?"Qwen checking":"Qwen unavailable");
  const bge=status.isError?"Semantic status unavailable":current?.bge_ready?"Semantic retrieval ready":
    warmed?"Semantic retrieval unavailable":"Semantic retrieval not warmed";
  const mcp=status.isError?"MCP status unavailable":current?.mcp_ready?"MCP session ready":
    warmed?"MCP session unavailable":"MCP session not started";
  return <section className="assistant-readiness" aria-label="Assistant readiness">
    <div>{[backend,qwen,bge,mcp]
      .map(value=><span key={value} className="assistant-indicator">{value}</span>)}
      {monitoring&&<FreshnessIndicator status={monitoring}/>}
      {retrieval&&retrieval!=="CURRENT"&&<StatusBadge label={"Index "+readable(retrieval)}/>}
    </div>
    <Button disabled={disabled||current?.busy||system.isError} onClick={()=>session.warmUp(refresh)}>
      {session.warm?.status==="pending"?"Warming up local AI…":"Warm up local AI"}</Button>
    {current?.busy&&<small>Local assistant busy</small>}
    {session.warm?.status==="pending"&&<small role="status">Preparing local dependencies…</small>}
    {session.warm?.status==="complete"&&<small role="status">Warm-up finished in {(session.warm.elapsed/1000).toFixed(1)} s.
      {!session.warm.ready&&" Some dependencies are unavailable."}</small>}
    {["failed","timeout"].includes(session.warm?.status)&&<small role="alert">{session.warm.message}</small>}
  </section>;
}

function ContextPanel({selection,view,latest}) {
  const {scope,project,milestone,inventory,options,waiting,catalog}=selection;
  function choose(project,milestone) {
    view.set({project_id:project,milestone_id:milestone,suggest:null});
  }
  return <div className="assistant-context-fields">
    <label>Project<select value={scope.project||""} onChange={event=>choose(event.target.value,null)}>
      <option value="">Entire portfolio</option>
      {scope.project&&!project&&<option value={scope.project} disabled>{scope.project} · Unavailable</option>}
      {inventory.map(item=><option key={item.project_id} value={item.project_id}>{item.project_id} · {item.name}</option>)}
    </select></label>
    {catalog.isError&&<p className="muted">The project directory is unavailable.</p>}
    <label>Milestone<select disabled={!project} value={scope.milestone||""} onChange={event=>choose(scope.project,event.target.value)}>
      <option value="">All project milestones</option>
      {scope.milestone&&!milestone&&<option value={scope.milestone} disabled>{scope.milestone} · Unavailable</option>}
      {options.map(item=><option key={item.milestone_id} value={item.milestone_id}>{item.milestone_id} · {item.milestone_name||"Milestone"}</option>)}
    </select></label>
    <WindowFilter value={scope.riskWindow} onChange={value=>view.set({risk_window_days:value,suggest:null})}/>
    {waiting&&<p role="status">Validating investigation context…</p>}
    <dl><div><dt>Review date</dt><dd>{scope.date}</dd></div>
      {project&&<div><dt>District or region</dt><dd>{project.district||"Unrecorded"}</dd></div>}
      {milestone&&<div><dt>Current monitoring</dt><dd><StatusBadge status={milestone.derived_monitoring_status}/></dd></div>}</dl>
    {project&&<Link to={"?"+new URLSearchParams({...Object.fromEntries(view.search),inspect:project.project_id,...(milestone?{inspectMilestone:milestone.milestone_id}:{})})}>Open project intelligence</Link>}
    {latest&&<section className="assistant-context-evidence"><h3>Sources from the latest answer</h3>
      <CitationList turn={latest} items={safeCitations(latest.response.data)}/>
      {latest.response.data.missing_information?.length>0&&<p className="muted">See the answer for missing information.</p>}</section>}
  </div>;
}

function Pending({start,onCancel}) {
  const [time,setTime]=useState(Date.now());
  useEffect(()=>{
    const timer=setInterval(()=>setTime(Date.now()),1000);
    return ()=>clearInterval(timer);
  },[]);
  return <div className="assistant-pending"><span className="assistant-pulse" aria-hidden="true"/>
    <p role="status">Retrieving and validating project evidence… <small>{Math.max(0,Math.floor((time-start)/1000))} s</small></p>
    <Button onClick={onCancel}>Stop waiting</Button></div>;
}

function Composer({session,scope,disabled}) {
  const language = useReview()?.language || "en";
  const field=useRef(null), form=useRef(null);
  const suggestions=questionsFor(scope);
  function fill(question) {session.setDraft(question);field.current?.focus();}
  return <div className="assistant-compose">
    <details className="assistant-prompts">
      <summary>Suggested questions</summary>
      <div>{suggestions.map(question=><Button key={question} onClick={()=>fill(question)}>{question}</Button>)}</div>
    </details>
    <form ref={form} onSubmit={event=>{event.preventDefault();if(!disabled)void session.submit(session.draft,scope);}}>
      <label htmlFor="assistant-question">Ask about {scope.milestone||scope.project||"the portfolio"}</label>
      {!disabled && <VoiceInput key={language+session.segment} language={language} draft={session.draft} setDraft={session.setDraft} limit={QUESTION_LIMIT}/>}
      <div className="assistant-input-row">
        <textarea id="assistant-question" ref={field} value={session.draft} maxLength={QUESTION_LIMIT} rows="2"
          placeholder="Enter a monitoring question" onChange={event=>session.setDraft(event.target.value)}
          onKeyDown={event=>{
            if(!event.nativeEvent.isComposing&&event.key==="Enter"&&!event.shiftKey){
              event.preventDefault(); if(!event.repeat) form.current?.requestSubmit();
            }
          }}/>
        <button className="button assistant-send" type="submit" disabled={disabled||!session.draft.trim()||session.draft.length>QUESTION_LIMIT}>
          <Send size={17}/> Send
        </button>
      </div>
      <small>{session.draft.length}/{QUESTION_LIMIT} · Shift+Enter adds a line</small>
    </form>
  </div>;
}

export default function AssistantPage() {
  const view=useInvestigation(),session=useAssistantSession(),dashboard=useDashboard(view.params);
  const selection=useScope(view,dashboard),{scope}=selection;
  const [drawer,setDrawer]=useState(false);
  const currentStatus=useAssistantStatus(),system=useSystem(),client=useQueryClient();
  const newest=useRef(null);
  const key=scopeKey(scope),preset=view.search.get("suggest");
  const origin={from:view.search.get("from"),risk:view.search.get("risk_id"),evidence:view.search.get("evidence_id")};
  const originLink=originHref(scope,origin);
  const {activate,cancel,prefill}=session;
  useEffect(()=>{activate(key);},[activate,key]);
  useEffect(()=>{if(preset&&Object.hasOwn(presets,preset))prefill(key+"/"+preset,presets[preset]);},[prefill,key,preset]);
  useEffect(()=>cancel,[cancel]);
  const pending=session.turns.some(turn=>turn.status==="pending");
  const busy=pending||session.warm?.status==="pending";
  const disabled=busy||selection.waiting||selection.invalid;
  const latest=[...session.turns].reverse().find(turn=>turn.segment===session.segment&&turn.response&&safeCitations(turn.response.data).length);
  const summary=dashboard.data;
  function reset() {
    session.reset();
    if(!scope.project&&!scope.milestone) activate(key);
    view.set({project_id:null,milestone_id:null,suggest:null,from:null,risk_id:null,evidence_id:null});
  }
  function refreshStatus(envelope) {
    client.setQueryData(["api","/assistant/status",{},null],envelope);
    void currentStatus.refetch();
    void system.refetch();
  }
  return <div className="assistant-workspace">
    <PageHeader title="AI Assistant" description="ParyatanDrishti AI · Project monitoring">
      <div className="assistant-header-actions"><Button onClick={reset}><Plus size={17}/> New Conversation</Button></div>
    </PageHeader>
    {view.search.get("panel")==="firewall"?<Firewall/>:<details><summary>Firewall demo</summary><Firewall/></details>}
    <div className="assistant-scope-bar"><Box size={16}/>
      <strong>{scope.milestone?"Milestone context · "+scope.milestone:scope.project?"Project context · "+scope.project:"Portfolio context"}</strong>
      <span>As of {scope.date} · {scope.riskWindow}-day handover window</span>
      {originLink&&<Link to={originLink}>Return to investigation</Link>}
      <Button className="assistant-mobile-context" onClick={()=>setDrawer(true)}><Settings2 size={16}/> Context and sources</Button>
    </div>
    <details className="service-disclosure"><summary>Local AI service status</summary><Readiness status={currentStatus} system={system} session={session} disabled={busy}
      refresh={refreshStatus} monitoring={summary?.freshness_status} retrieval={summary?.meta.retrieval}/></details>
    {selection.invalid&&<InlineAlert>The requested project or milestone could not be verified. Select a valid context or clear the selection.</InlineAlert>}
    {summary&&summary.freshness_status!=="CURRENT"&&<InlineAlert>Monitoring is {readable(summary.freshness_status)} for this review.</InlineAlert>}
    <div className="assistant-layout">
      <Card className="assistant-conversation" aria-label="Conversation">
        <header className="assistant-conversation-head"><h2>Conversation</h2>
          {session.turns.length>0&&<Button onClick={()=>newest.current?.scrollIntoView({block:"nearest"})}><ArrowDown size={15}/> Latest answer</Button>}</header>
        <div className="assistant-log">
          {!session.turns.length&&<div className="assistant-empty"><MessageSquare size={27} aria-hidden="true"/>
            <h3>Investigate the applicable records</h3>
            <p>Ask about deadlines, blocker history, spending, or command the AI to run cross-document audits, drive the map, draft DM review briefs, or stage Clause 44 escalation notices.</p></div>}
          {session.turns.map(turn=><div key={turn.id} className="assistant-turn">
            <article className="assistant-question" aria-label="Your question"><small>{turn.scope.date} · {turn.scope.milestone||turn.scope.project||"Portfolio"}</small><p>{turn.question}</p></article>
            {turn.status==="pending"&&<Pending start={turn.started} onCancel={cancel}/>}
            {turn.response&&<Answer turn={turn} current={summary} previousScope={turn.segment!==session.segment}
              retryAllowed={!disabled&&turn.segment===session.segment}
              onRetry={()=>session.submit(turn.question,scope,turn)}/>}
            {turn.message&&<div className="assistant-request-state" role={turn.status==="cancelled"?"status":"alert"}>
              <CircleHelp size={18}/> <span>{turn.message}</span>
              {turn.retryable&&turn.segment===session.segment&&<Button disabled={disabled} onClick={()=>session.submit(turn.question,scope,turn)}>Retry question</Button>}</div>}
          </div>)}
          <div ref={newest}/>
        </div>
        <Composer session={session} scope={scope} disabled={disabled}/>
      </Card>
      <Card className="assistant-context" aria-label="Context and sources">
        <SectionHeader title="Context and sources"/>
        <ContextPanel selection={selection} view={view} latest={latest}/>
        <p className="assistant-memory">Conversation history stays in memory for this visit.</p>
      </Card>
      <Drawer title="Context and sources" open={drawer} onClose={()=>setDrawer(false)} closeLabel="Close context and sources">
        {drawer&&<ContextPanel selection={selection} view={view} latest={latest}/>}
      </Drawer>
    </div>
  </div>;
}
