import {act,fireEvent,render,screen,waitFor,within} from "@testing-library/react";
import {MemoryRouter} from "react-router";
import {QueryClient,QueryClientProvider} from "@tanstack/react-query";
import {beforeAll,beforeEach,expect,it,vi} from "vitest";
import App from "@/App";
import {ReviewContext} from "@/context";
import {askAssistant,read,warmAssistant} from "@/services/api";
import {Answer} from "@/features/assistant/Answer";
import AssistantPage from "@/features/assistant/AssistantPage";
import {AssistantSession} from "@/features/assistant/session";
import {assistantHref,assistantQuestion,boundedContext,isReleased,safeCitations} from "@/features/assistant/contracts";

vi.mock("@/services/api",()=>({api:{defaults:{baseURL:"http://127.0.0.1:8000/api/v1"}},read:vi.fn(),askAssistant:vi.fn(),warmAssistant:vi.fn()}));
vi.mock("@/features/investigation/PdfPage",()=>({default:({citedPage})=><div>PDF viewer fixture page {citedPage}</div>}));

const DAY="2026-11-24",scope={date:DAY,riskWindow:14,project:"T-01",milestone:"T-01-M2"};
const meta={source_revision:1,monitoring:"CURRENT",retrieval:"CURRENT"};
const original={evidence_id:15,document_id:2,ordinal:7,source_filename:"fixture.csv",source_type:"CSV_ROW",
  document_version:1,association_status:"VERIFIED",source_effective_date:"2026-11-23",project_id:"T-01",
  applicable_milestone_ids:["T-01-M2"],role:"REGISTER_STATUS",fields:{status:"green"}};
const originalPDF={...original,evidence_id:16,document_id:3,ordinal:2,source_filename:"fixture.pdf",source_type:"PDF_PAGE",
  page_text:"A blocked approach.",quotation:"A blocked approach.",original_source_offsets:[0,19],role:"BLOCKER_OPEN"};
const status={bge_ready:false,mcp_ready:false,qwen_ready:false,busy:false};
const project={project_id:"T-01",name:"Synthetic project",district:"Fixture district",milestone_count:1};
const milestone={milestone_id:"T-01-M2",milestone_name:"Fixture handover",project_id:"T-01",derived_monitoring_status:"INSUFFICIENT_EVIDENCE"};
const envelope=(data,date=DAY)=>({data,request_id:"fixture",review_date:date,data_revision:"fixture/1",freshness_status:"CURRENT",meta,warnings:[]});
const page=items=>({items,next_offset:null});
const released=(fields={})=>envelope({request_id:"fixture",answer_status:"ANSWERED",answer_text:"Released observation.",
  resolved_context:{project_id:"T-01",milestone_id:"T-01-M2",review_date:DAY,risk_window_days:14,previous_intent:"RISK_EXPLANATION"},
  intent:"RISK_EXPLANATION",retrieval_strategy:"HYBRID",citation_ids:["S1","S2"],
  citations:[{label:"S1",source:original,roles:[],excerpts:[]},{label:"S2",source:originalPDF,roles:[],excerpts:[originalPDF]}],
  claims:[{claim_id:"one",text:"Released observation.",validation_result:"SUPPORTED",citation_ids:["S1","S2"]},
    {claim_id:"rejected",text:"Rejected candidate details",validation_result:"CONTRADICTED",citation_ids:[]}],
  validation:{request_id:"fixture",validation_policy_version:"local-evidence/1",validation_status:"PASSED",supported_claims:1,
    validated_citation_count:2,validation_duration_ms:0.4,decisions:[{reason:"Private rejection diagnostic"}]},
  trace:[{stage:"tool",operation:"get_milestone",scope:{tool:"query_project_register",raw:"Internal prompt"},duration_ms:2}],
  tool_call_count:1,model_call_count:0,duration_ms:12,...fields});
const renderApp=(link="/assistant")=>render(<MemoryRouter initialEntries={[link]}><App/></MemoryRouter>);
const composer=()=>screen.findByRole("textbox",{name:/Ask about/});
async function enter(question) {
  const field=await composer();
  fireEvent.change(field,{target:{value:question}});
  fireEvent.click(screen.getByRole("button",{name:"Send",exact:true}));
}

beforeAll(async()=>{await import("@/features/assistant/AssistantPage");});
beforeEach(()=>{
  vi.clearAllMocks();
  read.mockImplementation(async(path,params)=>{
    if(path==="/system/status") return {storage_ready:true,ai_available:false};
    if(path==="/assistant/status") return envelope(status);
    if(path==="/projects") return envelope(page([project]),params?.review_date);
    if(path==="/projects/T-01/milestones") return envelope(page([milestone]),params?.review_date);
    if(path==="/milestones/T-01-M2") return envelope({...milestone,source_citations:[original,originalPDF]},params?.review_date);
    if(path==="/evidence/15") return envelope(original,params?.review_date);
    if(path==="/evidence/16") return envelope(originalPDF,params?.review_date);
    return envelope({},params?.review_date);
  });
  askAssistant.mockResolvedValue(released());
  warmAssistant.mockResolvedValue(envelope({...status,bge_ready:true,mcp_ready:true}));
});

it("starts empty and inserts a suggested question only after an explicit click",async()=>{
  renderApp();
  expect(await screen.findByText("Investigate the applicable records")).toBeVisible();
  const field=await composer();
  expect(screen.getByRole("button",{name:"Send",exact:true})).toBeDisabled();
  fireEvent.change(field,{target:{value:"   "}});
  expect(screen.getByRole("button",{name:"Send",exact:true})).toBeDisabled();
  fireEvent.click(screen.getByRole("button",{name:/approved budget has been spent/}));
  expect(field).toHaveValue("How much of the approved budget has been spent?");
  expect(askAssistant).not.toHaveBeenCalled();
});

it("pre-fills an allowlisted contextual suggestion and sends only bounded dated context across turns",async()=>{
  renderApp(assistantHref(scope,{...scope,preset:"explain",from:"map"}));
  const field=await composer();
  await waitFor(()=>expect(field).toHaveValue("What evidence supports this monitoring decision?"));
  await waitFor(()=>expect(screen.getByRole("button",{name:"Send",exact:true})).toBeEnabled());
  fireEvent.click(screen.getByRole("button",{name:"Send",exact:true}));
  await screen.findByRole("article",{name:"Assistant answer"});
  expect(askAssistant.mock.calls[0][0]).toMatchObject({selected_project_id:"T-01",selected_milestone_id:"T-01-M2",review_date:DAY,risk_window_days:14});
  await enter("What is its revised date?");
  await waitFor(()=>expect(screen.getAllByRole("article",{name:"Assistant answer"})).toHaveLength(2));
  const followup=askAssistant.mock.calls[1][0];
  expect(followup.context).toEqual({project_id:"T-01",milestone_id:"T-01-M2",review_date:DAY,risk_window_days:14,previous_intent:"RISK_EXPLANATION"});
  expect(followup).not.toHaveProperty("selected_project_id");
  expect(Object.keys(followup).sort()).toEqual(["context","language","question","review_date","risk_window_days"]);
});

it("blocks invalid scope until the officer deliberately clears it",async()=>{
  renderApp("/assistant?project_id=UNKNOWN&milestone_id=INVALID");
  expect(await screen.findByText(/could not be verified/)).toBeVisible();
  await enter("Show status");
  expect(askAssistant).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("Project",{exact:true}),{target:{value:""}});
  await waitFor(()=>expect(screen.getByText("Portfolio context")).toBeVisible());
  await enter("Show portfolio expenditure");
  await screen.findByRole("article",{name:"Assistant answer"});
  expect(askAssistant.mock.calls[0][0]).not.toHaveProperty("selected_project_id");
});

it("prevents duplicate submissions and discards an interrupted response when the review date changes",async()=>{
  let resolve;
  askAssistant.mockImplementationOnce(()=>new Promise(done=>{resolve=done;}));
  renderApp();
  const field=await composer();
  fireEvent.change(field,{target:{value:"Waiting for original context"}});
  const form=field.closest("form");
  fireEvent.submit(form);fireEvent.submit(form);
  expect(askAssistant).toHaveBeenCalledTimes(1);
  await screen.findByText(/Retrieving and validating/);
  const signal=askAssistant.mock.calls[0][1];
  fireEvent.change(screen.getByLabelText("Review date",{exact:true}),{target:{value:"2026-11-22"}});
  await waitFor(()=>expect(signal.aborted).toBe(true));
  await act(async()=>{resolve(released({answer_text:"Obsolete answer"}));});
  expect(screen.queryByText("Obsolete answer")).toBeNull();
  expect(screen.getByText("Waiting for original context")).toBeVisible();
  expect(screen.getByText(/Client wait stopped/)).toBeVisible();
  fireEvent.click(screen.getByRole("button",{name:"New Conversation"}));
  expect(screen.queryByText("Waiting for original context")).toBeNull();
});

it("shows a client timeout and retries explicitly without adding a duplicate turn",async()=>{
  askAssistant.mockRejectedValueOnce(Object.assign(new Error("timeout"),{code:"CLIENT_TIMEOUT"}));
  renderApp();
  await enter("Show portfolio expenses");
  expect(await screen.findByRole("alert")).toHaveTextContent("client deadline");
  fireEvent.click(screen.getByRole("button",{name:"Retry question"}));
  await screen.findByRole("article",{name:"Assistant answer"});
  expect(askAssistant).toHaveBeenCalledTimes(2);
  expect(screen.getAllByRole("article",{name:"Your question"})).toHaveLength(1);
});

it("rejects envelopes without the matching validation release policy",async()=>{
  askAssistant.mockResolvedValueOnce(released({validation:null,answer_text:"Unreleased draft"}));
  renderApp();
  await enter("Show budget");
  expect(await screen.findByRole("alert")).toHaveTextContent("A validated response was unavailable");
  expect(screen.queryByText("Unreleased draft")).toBeNull();
  expect(isReleased(released({request_id:"wrong"}))).toBe(false);
});

it("opens exact linked originals and preserves the conversation in memory",async()=>{
  renderApp();
  await enter("Explain the handover");
  let answer=await screen.findByRole("article",{name:"Assistant answer"});
  fireEvent.click(within(answer).getByRole("link",{name:/fixture.csv.*Data row 7/}));
  expect(await screen.findByRole("table",{name:"Original CSV data row 7"})).toBeVisible();
  fireEvent.click(screen.getByRole("link",{name:"Return to conversation"}));
  answer=await screen.findByRole("article",{name:"Assistant answer"});
  fireEvent.click(within(answer).getByRole("link",{name:/fixture.pdf.*Page 2/}));
  expect(await screen.findByText("PDF viewer fixture page 2")).toBeVisible();
  expect(screen.getByRole("heading",{name:"Verified quotation"})).toBeVisible();
  fireEvent.click(screen.getByRole("link",{name:"Return to conversation"}));
  expect(await screen.findByText("Explain the handover")).toBeVisible();
});

it("prevents duplicate warm-ups and keeps deterministic questions usable when Qwen is unavailable",async()=>{
  let resolve;
  warmAssistant.mockImplementationOnce(()=>new Promise(done=>{resolve=done;}));
  renderApp();
  fireEvent.click(await screen.findByText("Local AI service status"));
  const ready=await screen.findByRole("region",{name:"Assistant readiness"});
  expect(await within(ready).findByText("Qwen unavailable")).toBeVisible();
  expect(await within(ready).findByText("Semantic retrieval not warmed")).toBeVisible();
  const warm=within(ready).getByRole("button",{name:"Warm up local AI"});
  fireEvent.click(warm);fireEvent.click(warm);
  expect(warmAssistant).toHaveBeenCalledTimes(1);
  expect(within(ready).getByText("Preparing local dependencies…")).toBeVisible();
  await act(async()=>{resolve(envelope({...status,bge_ready:true}));});
  await waitFor(()=>expect(within(ready).getByText(/Warm-up finished/)).toBeVisible());
  await enter("How much has been spent?");
  expect(await within(await screen.findByRole("article",{name:"Assistant answer"})).findByText("Deterministic")).toBeVisible();
});

it.each([["ANSWERED","Answered"],["PARTIAL","Partial answer"],["INSUFFICIENT_EVIDENCE","Insufficient evidence"],
  ["NOT_FOUND","Record not found"],["CLARIFICATION_REQUIRED","Clarification needed"],["UNSUPPORTED_REQUEST","Unsupported request"],
  ["SERVICE_UNAVAILABLE","Service unavailable"]])("renders %s without hidden diagnostics or executable markup",(code,label)=>{
  const response=released({answer_status:code,answer_text:"<script>unsafe</script>\nSuggested next step: Confirm through the recorded owner role.",missing_information:["Applicable source date"],
    clarification_question:code==="CLARIFICATION_REQUIRED"?"Which project did you mean?":null,
    suggested_next_actions:["Confirm through the recorded owner role."]});
  const {container}=render(<MemoryRouter><Answer turn={{id:"fixture",scope,response}}/></MemoryRouter>);
  expect(screen.getByText(label,{exact:true})).toBeVisible();
  expect(screen.getByText("<script>unsafe</script>")).toBeVisible();
  expect(container.querySelector("script")).toBeNull();
  expect(screen.queryByText("Rejected candidate details")).toBeNull();
  expect(screen.queryByText("Private rejection diagnostic")).toBeNull();
  expect(screen.queryByText("Internal prompt")).toBeNull();
  expect(screen.getByText("Applicable source date")).toBeVisible();
  expect(screen.getByText("Confirm through the recorded owner role.")).toBeVisible();
  expect(container.querySelector(".assistant-answer-text")).not.toHaveTextContent("Suggested next step:");
  if(code==="CLARIFICATION_REQUIRED") expect(screen.getByText("Which project did you mean?")).toBeVisible();
});

it("filters citation identity and reuses only a compatible bounded response context",()=>{
  const current=released();
  expect(boundedContext(current,{...scope,date:"2026-11-22"})).toBeNull();
  expect(boundedContext(current,{...scope,riskWindow:30})).toBeNull();
  expect(safeCitations({...current.data,citation_ids:["S1","unsafe"],citations:[...current.data.citations,
    {label:"unsafe",source:{...original,evidence_id:"https://fixture.invalid"}}]}).map(item=>item.label)).toEqual(["S1"]);
  expect(assistantQuestion("  Explain T-02-M1  ",scope,boundedContext(current,scope)).question).toBe("Explain T-02-M1");
});

it("refreshes the selected monitoring summary when the dashboard publishes a new revision",async()=>{
  const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<MemoryRouter initialEntries={["/assistant?project_id=T-01&milestone_id=T-01-M2"]}>
    <QueryClientProvider client={client}><ReviewContext.Provider value={{date:DAY,riskWindow:14}}>
      <AssistantSession><AssistantPage/></AssistantSession>
    </ReviewContext.Provider></QueryClientProvider>
  </MemoryRouter>);
  const panel=await screen.findByRole("region",{name:"Context and sources"});
  await within(panel).findByText("Insufficient evidence",{exact:true});
  await enter("Explain the applicable decision");
  await screen.findByRole("article",{name:"Assistant answer"});
  const lookup=read.getMockImplementation();
  read.mockImplementation((path,params,...args)=>path==="/projects/T-01/milestones"?
    Promise.resolve({...envelope(page([{...milestone,derived_monitoring_status:"NO_CONFIRMED_RISK"}])),data_revision:"fixture/2"}):
    lookup(path,params,...args));
  await act(async()=>{client.setQueryData(["api","/dashboard/summary",{review_date:DAY,risk_window_days:14}],{
    ...envelope({}),data_revision:"fixture/2",
  });});
  expect(await within(panel).findByText("No confirmed risk",{exact:true})).toBeVisible();
  expect(screen.getByText(/Earlier data revision/)).toBeVisible();
});

