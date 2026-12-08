import {render,screen,fireEvent,within,waitFor,act} from "@testing-library/react";
import {MemoryRouter,Routes,Route,useSearchParams} from "react-router";
import {QueryClient,QueryClientProvider} from "@tanstack/react-query";
import {beforeEach,expect,it,vi} from "vitest";
import {ReviewReplay} from "@/features/dashboard/ReviewReplay";
import {ReviewContext} from "@/context";
import {api,askAssistant} from "@/services/api";
import {ProcessingContext} from "@/features/data-management/contracts";
import {FieldIntake} from "@/features/data-management/FieldIntake";
import {ProjectIntelligence,Systemic} from "@/features/investigation/Intelligence";
import Evidence from "@/features/investigation/Evidence";
import Directory from "@/features/investigation/Directory";
import Financials from "@/features/investigation/Financials";
import {useInvestigation} from "@/features/investigation/navigation";
import {Firewall,ToolTimeline,TranslatedText} from "@/features/OfficerTools";
import {stageEscalationNotice,stageVerificationTask} from "@/services/agentApi";
vi.mock("@/services/agentApi",async orig=>({...await orig(),stageEscalationNotice:vi.fn()}));
vi.mock("@/features/investigation/FinanceChart",()=>({default:()=>null}));
const date="2026-11-24",project="SYN-P0006",milestone=project+"-M02";
const env=(data,day=date)=>({request_id:"fixture-19",data,review_date:day,data_revision:"1/m1/r1",freshness_status:"CURRENT",
  meta:{source_revision:1,monitoring_revision:"m1",retrieval_revision:"r1",monitoring:"CURRENT",retrieval:"CURRENT"},warnings:[]});
const page=(items,offset=0,next_offset=null)=>({items,offset,next_offset,total:items.length,limit:50});
const requests=[];
let respond;
beforeEach(()=>{
  vi.clearAllMocks();requests.length=0;
  vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({features:[]})})));
  respond=()=>env(page([]));
  api.defaults.adapter=async config=>{
    const req={path:config.url,params:config.params,body:config.data?JSON.parse(config.data):undefined,token:config.headers.get("X-Operator-Token"),signal:config.signal};
    requests.push(req);
    const data=await respond(req);
    if(data.error)throw Object.assign(new Error(data.error.message),{response:{status:data.status,data:{request_id:"fixture-error",error:data.error,retryable:false}}});
    return {data,status:200,statusText:"OK",headers:{},config};
  };
});
function mount(component,{path="/",token="operator-test",language="en",route="*"}={}){
  const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});
  const wrap=(credential)=><MemoryRouter initialEntries={[path]}><QueryClientProvider client={client}><ReviewContext.Provider value={{date,riskWindow:14,language}}>
    <ProcessingContext.Provider value={{token:credential,setToken:vi.fn()}}><Routes><Route path={route} element={component}/></Routes></ProcessingContext.Provider>
  </ReviewContext.Provider></QueryClientProvider></MemoryRouter>;
  const tree=render(wrap(token));
  return {...tree,client,authorize:t=>tree.rerender(wrap(t))};
}
function Intake({tab="field-intake"}){return <FieldIntake view={useInvestigation()} tab={tab}/>;}
const draft={draft_id:"draft 7",detected_language:"hi",original_text:"जाँच लंबित है।",english_canonical:null,matched_project_id:project,matched_milestone_id:milestone,confidence:1,
  detected_issue_type:"Structural QA",recommended_form:{code:"S01",name:"Inspection"},target_officer:{role:"Engineer",district:"Chitrakoot"},
  prefilled_fields:{status_signal:"OPEN_BLOCKER",severity:"HIGH",effective_date:"2026-11-22",summary:"Inspection pending"},contradicts_green_register:true};
it.each(["hi","awa"])("drafts %s, requires redrafting after edits and files the reviewed text",async language=>{
  respond=({path,body})=>path==="/intake/guided-draft"?env({...draft,original_text:body.raw_text,detected_language:language}):
    env({status:"INGESTED",evidence_id:17,risk_recomputed:true,new_alert_triggered:false});
  const {client}=mount(<Intake/>);
  const invalidate=vi.spyOn(client,"invalidateQueries");
  fireEvent.click(screen.getByRole("button",{name:language==="hi"?"हिंदी sample":"अवधी sample"}));
  fireEvent.click(screen.getByText("Create draft"));
  expect(await screen.findByText("Verified translation unavailable")).toBeVisible();
  expect(requests[0].body).toMatchObject({source_language:language,review_date:date,channel:"web"});
  fireEvent.change(screen.getByLabelText("Field report"),{target:{value:"जाँच "+milestone}});
  expect(screen.queryByText("Confirm & File")).toBeNull();
  fireEvent.click(screen.getByText("Create draft"));fireEvent.click(await screen.findByText("Confirm & File"));
  expect(await screen.findByRole("link",{name:"Evidence 17"})).toHaveAttribute("href",expect.stringContaining("/evidence/17?"));
  expect(requests.at(-1)).toMatchObject({token:"operator-test",body:{confirm_ingest:true,draft:{original_text:"जाँच "+milestone}}});
  expect(screen.getByText(/New alert triggered: No/)).toBeVisible();
  const {predicate}=invalidate.mock.calls.at(-1)[0];
  for(const path of ["/sources","/projects","/milestones","/dashboard/summary","/risks","/blockers","/financials/summary","/agent/actions","/channels/feed"])
    expect(predicate({queryKey:["api",path,{review_date:date}]})).toBe(true);
});
it("gates draft lookup, honors the saved date, and opens without filing",async()=>{
  respond=()=>env({...draft,matched_milestone_id:null},"2026-11-22");
  const ui=mount(<Intake/>,{path:"/data?tab=field-intake&draft_id=draft%207",token:""});
  expect(requests).toHaveLength(0);ui.authorize("test-token");
  expect(await screen.findByText(/Saved review 2026-11-22/)).toBeVisible();
  expect(screen.getByText("Confirm & File")).toBeDisabled();
  expect(requests.map(r=>r.path)).toEqual(["/intake/drafts/draft%207"]);
  expect(requests[0].token).toBe("test-token");
});
it.each([["HTTP_404","This feature is unavailable on this server"],["DRAFT_NOT_FOUND","Draft missing or expired"],["LOCAL_OPERATOR_REQUIRED","Operator access required"]])("distinguishes %s",async(code,label)=>{
  respond=()=>({status:code==="LOCAL_OPERATOR_REQUIRED"?403:404,error:{code,message:"Read failed"}});
  mount(<Intake/>,{path:"/data?tab=field-intake&draft_id=x"});
  expect(await screen.findByRole("alert")).toHaveTextContent(label);
});
it("polls only an authorized visible channel view and preserves the simulated channel",async()=>{
  const original=Object.getOwnPropertyDescriptor(document,"hidden");
  const visibility=hidden=>{Object.defineProperty(document,"hidden",{value:hidden,configurable:true});document.dispatchEvent(new Event("visibilitychange"));};
  const event={event_id:"event-1",received_at:"2026-11-24T12:00:00Z",channel:"telegram",sender_name:"Officer",message_text:"Report",intent:"FIELD_REPORT",reply_text:"Review draft",
    draft_id:draft.draft_id,matched_project_id:project,status:"DRAFTED",simulated:false};
  respond=({path})=>path==="/channels/feed"?env({items:[event]}):env({event_id:"event-2",intent:"FIELD_REPORT",reply_text:"Ready",reply_language:"hi",draft,submission:null,confirmation_path:"/data?tab=field-intake&draft_id=draft%207"});
  try {
    visibility(true);const ui=mount(<Intake tab="channels"/>,{token:""});ui.authorize("test-token");expect(requests).toHaveLength(0);
    act(()=>visibility(false));expect(await screen.findByText(/telegram · Live · DRAFTED/)).toBeVisible();
    expect(screen.getByRole("link",{name:/Review draft/})).toHaveAttribute("href","/data?tab=field-intake&draft_id=draft%207");
    fireEvent.change(screen.getByLabelText("Simulated channel"),{target:{value:"slack"}});fireEvent.change(screen.getByLabelText("Message"),{target:{value:milestone}});
    fireEvent.click(screen.getByText("Simulate inbound message"));await screen.findByText(/FIELD_REPORT · हिंदी/);
    expect(requests.find(r=>r.path==="/channels/inbound")).toMatchObject({token:"test-token",body:{channel:"slack",simulated:true,auto_submit:false}});
    ui.unmount();
  } finally {if(original)Object.defineProperty(document,"hidden",original);else delete document.hidden;}
});
const proposal={id:"clause_44_ld",title:"Clause 44",recommended_when:"Verify delay",financial_impact_rupees:45000,action_type:"ESCALATION_NOTICE",rationale:"Check the signed clause"};
it("simulates a dated delay and stages a pending intervention only on click",async()=>{
  respond=()=>env({project_id:project,milestone_id:milestone,delay_days:14,commenced_weeks:2,base_value_rupees:4500000,base_scope:"PROJECT",weekly_ld_rupees:22500,
    cumulative_ld_rupees:45000,max_statutory_ld_rupees:450000,ld_pct_applied:1,cascade_impacts:[],interventions:[proposal]});
  stageEscalationNotice.mockResolvedValue(env({action_id:7,title:"Notice",action_type:"ESCALATION_NOTICE",status:"PENDING_APPROVAL",priority:"HIGH",clause_excerpt:"Actual clause excerpt"}));
  mount(<ProjectIntelligence tab="simulator" {...{project,milestone}} items={[{milestone_id:milestone}]} select={()=>{}}/>);
  expect(await screen.findByText("₹22,500")).toBeVisible();expect(screen.getByText("₹4,50,000")).toBeVisible();
  expect(requests[0].body).toEqual({milestone_id:milestone,delay_days:14,review_date:date});expect(stageEscalationNotice).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Stage Clause 44"));await screen.findByText("Actual clause excerpt");
  expect(stageEscalationNotice).toHaveBeenCalledWith({project_id:project,milestone_id:milestone,reason:proposal.rationale},date);
  expect(screen.getByText("Stage Clause 44")).toBeDisabled();expect(screen.getByText("Awaiting Officer Approval")).toBeVisible();
});
it("renders evidenced precedent, zero resolution days and requested language",async()=>{
  respond=()=>env({project_id:project,matched_precedents:[{source_project_id:"OTHER",district:"Agra",blocker_summary:"Opening",resolution_summary:"Cleared",days_to_resolve:0,evidence_id:23}],
    precautions:["Check record"],immediate_actions:[{priority:"48H",action:"Inspect",owner:"Engineer"}],verification_meter:null,rendered_language:"en"});
  mount(<ProjectIntelligence tab="precedents" {...{project,milestone}} items={[{milestone_id:milestone}]} select={()=>{}}/>,{language:"awa"});
  expect(await screen.findByRole("link",{name:"Evidence 23"})).toHaveAttribute("href",expect.stringContaining("/evidence/23?"));
  expect(requests[0].body.language).toBe("awa");expect(screen.getByText(/resolution · 0 days/)).toBeVisible();expect(screen.getByText(/Rendered language · English/)).toBeVisible();
});
it("shows C5 scorecards, clusters and linked samples",async()=>{
  respond=()=>env({review_date:date,headline_insight:"Utility work remains open",agency_scorecards:[{entity_name:"UPSTDC",entity_type:"AGENCY",projects_count:2,hidden_green_count:1,
    hidden_green_rate_pct:50,overdue_count:0,rupees_at_risk:2345,affected_districts:["Agra"],risk_tier:"HIGH"}],bottleneck_clusters:[{category:"Utility Shifting",open_blockers:1,projects_affected:1,districts:["Agra"],rupees_stalled:0,sample_project_ids:[project]}]});
  mount(<Systemic/>);expect(await screen.findByText("UPSTDC")).toBeVisible();expect(screen.getByRole("link",{name:project})).toHaveAttribute("href",expect.stringContaining("/projects/"+project));
});
it("shows observed C4/C14 failures and keeps original text on failed translation",async()=>{
  respond=({path})=>path==="/translate/view"?env({target_language:"hi",translated_text:"wrong 99",numbers_preserved:false,translation_available:true}):
    env({injected_payload:"Fixture payload",injection_detected:false,guard_triggered:[],blocked_claims:[],safe_verified_output:"",original_blocker_preserved:false});
  mount(<><ToolTimeline answer={{rendered_language:"awa",agent_trace:[{step:1,tool:"read",summary:"Inspect records",records_inspected:3,duration_ms:4,status:"error"}],
    verification_meter:{verified_claims:0,stripped_claims:1,rupee_exact:false,blocked_statements:["Unsupported claim"]}}}/><TranslatedText text="₹4,500"/><Firewall/></>,{language:"hi"});
  fireEvent.click(screen.getByText("Tool timeline and verification"));expect(screen.getByText("Unsupported claim")).toBeVisible();
  await screen.findByText(/verified translation unavailable/);expect(screen.getByText("₹4,500")).toBeVisible();expect(screen.queryByText("wrong 99")).toBeNull();
  fireEvent.click(screen.getByText("Run firewall demo"));expect(await screen.findByText("Original blocker preserved · No")).toBeVisible();
  expect(screen.getByText("No output reported")).toBeVisible();
});
it("displays the original field report as literal text on a numeric evidence route",async()=>{
  respond=()=>env({evidence_id:3,document_id:9,ordinal:1,document_version:1,source_type:"FIELD_REPORT",source_filename:"report.txt",source_effective_date:date,
    channel:"telegram",original_text:"<b>मौके पर जाँच</b>",association_status:"VERIFIED",project_id:project,applicable_milestone_ids:[milestone]});
  const tree=mount(<Evidence/>,{route:"/evidence/:evidenceId",path:"/evidence/3"});
  expect(await screen.findByText("<b>मौके पर जाँच</b>")).toBeVisible();expect(tree.container.querySelector("b")).toBeNull();
});
const projects=Array.from({length:10},(_,i)=>({project_id:"P"+i,name:"Project "+i,district:"Agra",milestone_count:1,register_statuses:["GREEN"],monitoring_category:null,
  open_blockers_count:0,upcoming_handovers_count:0,approved_rupees:i?1000:null,spent_rupees:0,utilization_pct:i?0:null}));
it.each([["directory",Directory],["finance",Financials]])("hydrates %s through pagination without per-project lookups",async(_label,Component)=>{
  respond=({path,params})=>path==="/projects"?env(params.offset===0?{...page(projects.slice(0,5),0,5),total:10}:{...page(projects.slice(5),5),total:10}):
    path==="/financials/summary"?env({total_projects:10,valid_projects:9,totals_scope:"KNOWN_DATA",approved_rupees:9000,spent_rupees:0,remaining_rupees:9000,utilization_pct:"0",
      projects:projects.map(p=>({project_id:p.project_id,approved_rupees:p.approved_rupees,spent_rupees:p.spent_rupees,remaining_rupees:p.approved_rupees,utilization_pct:p.utilization_pct,coverage_status:p.approved_rupees===null?"MISSING":"COMPLETE"}))}):env(page([]));
  mount(<Component/>);const table=await screen.findByRole("table",{name:/10 (matching|applicable) projects/});
  if(_label==="directory") fireEvent.click(screen.getByRole("button",{name:"Show all columns"}));
  expect(within(table).getAllByText("Not recorded").length).toBeGreaterThan(0);expect(within(table).getAllByText("₹0").length).toBeGreaterThan(0);
  fireEvent.click(screen.getByText("Next"));expect(await screen.findByText("P9")).toBeVisible();expect(requests.some(r=>/^\/(?:financials\/)?projects\//.test(r.path))).toBe(false);
});

it("stops feed polling when hidden, deauthorized or unmounted",async()=>{
  respond=()=>env({items:[]});
  const original=Object.getOwnPropertyDescriptor(document,"hidden");
  function visibility(value){
    Object.defineProperty(document,"hidden",{value,configurable:true});
    act(()=>document.dispatchEvent(new Event("visibilitychange")));
  }
  vi.useFakeTimers();
  try{
    visibility(false);
    const ui=mount(<Intake tab="channels"/>);
    const ticks=ms=>act(()=>vi.advanceTimersByTimeAsync(ms));
    await ticks(4050);
    expect(requests.filter(r=>r.path==="/channels/feed")).toHaveLength(2);
    visibility(true);const before=requests.length;await ticks(9000);expect(requests).toHaveLength(before);
    visibility(false);await ticks(4050);expect(requests.length).toBeGreaterThan(before);
    ui.authorize("");const stopped=requests.length;await ticks(9000);expect(requests).toHaveLength(stopped);
    ui.unmount();await ticks(8000);expect(requests).toHaveLength(stopped);
  }finally{
    vi.useRealTimers();if(original)Object.defineProperty(document,"hidden",original);else delete document.hidden;
  }
});
it("uses legacy financial detail only when summary rows are absent",async()=>{
  const row={...projects[0],approved_rupees:4500000,spent_rupees:0,remaining_rupees:4500000,utilization_pct:"0.0",coverage:"COMPLETE",physical_progress:[],citations:[]};
  respond=({path})=>path==="/projects"?env(page([projects[0]])):path==="/financials/summary"?env({total_projects:1,valid_projects:1,approved_rupees:4500000,spent_rupees:0,
    remaining_rupees:4500000,utilization_pct:"0.0",totals_scope:"COMPLETE"}):path==="/financials/projects/P0"?env(row):env(page([]));
  mount(<Financials/>);
  const table=await screen.findByRole("table",{name:"1 applicable projects"});
  await waitFor(()=>expect(within(table).getByText("0%")).toBeVisible());
  expect(requests.filter(r=>r.path==="/financials/projects/P0")).toHaveLength(1);
});
it("keeps the original when a translation changes a dated ID despite positive server flags",async()=>{
  respond=()=>env({target_language:"hi",translated_text:"SYN-P0007 · 2026-11-22 · ₹20",translation_available:true,numbers_preserved:true});
  mount(<TranslatedText text="SYN-P0006 · 2026-11-22 · ₹20"/>,{language:"hi"});
  await screen.findByText(/Original shown/);expect(screen.getByText(/SYN-P0006/)).toBeVisible();
});
it("renders successful translation with the original available",async()=>{
  respond=()=>env({target_language:"awa",translated_text:"बकाया ₹20",translation_available:true,numbers_preserved:true});
  mount(<TranslatedText text="Due ₹20"/>,{language:"awa"});
  expect(await screen.findByText("बकाया ₹20")).toBeVisible();fireEvent.click(screen.getByText("Original text"));expect(screen.getByText("Due ₹20")).toBeVisible();
});

it("debounces URL replay and uses API decisions for each eligible evidence date",async()=>{
  const src={evidence_id:8,document_id:2,ordinal:1,source_type:"PDF_PAGE",source_effective_date:"2026-11-22",quotation:"Still outstanding"};
  respond=({path,params})=>path.startsWith("/milestones/")?env({project_id:project,milestone_id:milestone,derived_monitoring_status:"OPEN",
    source_citations:params.review_date>="2026-11-22"?[src]:[]},params.review_date):env(page([]),params.review_date);
  function ReplayView(){
    const [params]=useSearchParams();
    return <ReviewContext.Provider value={{date:params.get("review_date"),riskWindow:14}}><output data-testid="date">{params.get("review_date")}</output><ReviewReplay/></ReviewContext.Provider>;
  }
  mount(<ReplayView/>,{path:"/?review_date=2026-11-24"});
  fireEvent.click(screen.getByText("Replay "+milestone));await screen.findByText("2026-11-22 · OPEN");
  const slider=screen.getByRole("slider");fireEvent.change(slider,{target:{value:"39"}});fireEvent.change(slider,{target:{value:"37"}});
  expect(screen.getByTestId("date")).toHaveTextContent("2026-11-24");
  await screen.findByText(/Fixture cannot replay/);expect(screen.getByTestId("date")).toHaveTextContent("2026-11-21");
  expect(requests.filter(r=>r.params?.review_date==="2026-11-23")).toHaveLength(0);
});

it("uses the dated staging query and preserves the verification task body",async()=>{
  const body={project_id:project,milestone_id:milestone,title:"Clause 24",description:"Review extension conditions"};
  respond=()=>env({action_id:9,action_type:"VERIFICATION_TASK",status:"PENDING_APPROVAL",clause_excerpt:null});
  await stageVerificationTask(body,date);expect(requests[0]).toMatchObject({path:"/agent/actions/stage-task",params:{review_date:date},body});
  expect(requests[0].body).not.toHaveProperty("review_date");
});
it("supports an older assistant rejecting the additive language field before execution",async()=>{
  respond=({body})=>body.language?{status:422,error:{code:"INVALID_REQUEST",message:"Invalid request"}}:env({answer_text:"Original response"});
  const controller=new AbortController();await askAssistant({question:"Review this milestone",review_date:date,language:"hi"},controller.signal);
  expect(requests.map(r=>r.body.language)).toEqual(["hi",undefined]);expect(requests[1].signal).toBe(controller.signal);
});
it("surfaces a changed draft without reporting evidence or refreshing monitoring data",async()=>{
  respond=({path})=>path.startsWith("/intake/drafts/")?env(draft):{status:409,error:{code:"DRAFT_CHANGED",message:"Draft changed"}};
  const {client}=mount(<Intake/>,{path:"/data?tab=field-intake&draft_id=draft%207"});
  const invalidate=vi.spyOn(client,"invalidateQueries");fireEvent.click(await screen.findByText("Confirm & File"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Stored record changed");expect(screen.queryByText(/INGESTED/)).toBeNull();expect(invalidate).not.toHaveBeenCalled();
});
