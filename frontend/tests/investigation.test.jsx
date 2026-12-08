import {fireEvent,render,screen,within} from "@testing-library/react";
import {MemoryRouter} from "react-router";
import {QueryClient,QueryClientProvider} from "@tanstack/react-query";
import {beforeEach,expect,it,vi} from "vitest";
import {ReviewContext} from "@/context";
import {read} from "@/services/api";
import {documentBlob} from "@/services/api";
import {loadOriginalPdf,validPage} from "@/features/investigation/PdfPage";
import {datedObservations,blockerEvents,milestoneEvents,StatusComparison} from "@/features/investigation/Timeline";
import {OriginalRow,verifiedPassage} from "@/features/investigation/Evidence";
import {FinancialRecord} from "@/features/investigation/FinancialRecord";
import Directory,{projectMatches,sortProjects} from "@/features/investigation/Directory";
import {pageSlice,previewKey} from "@/features/investigation/data";
import {investigationLink,positiveId,readContext} from "@/features/investigation/navigation";
import {lifecycle,selectRisk} from "@/features/investigation/Risks";

vi.mock("pdfjs-dist",()=>({AnnotationMode:{DISABLE:0},GlobalWorkerOptions:{},getDocument:vi.fn()}));
vi.mock("@/services/api",()=>({api:{defaults:{baseURL:"http://127.0.0.1:8000/api/v1"}},read:vi.fn(),documentBlob:vi.fn()}));
const date="2026-11-24";
const ctx={date,riskWindow:14};
const envelope=data=>({data,request_id:"fixture",review_date:date,meta:{source_revision:2},data_revision:"sample",freshness_status:"CURRENT",warnings:[]});
const page=items=>({items,total:items.length,next_offset:null,offset:0,limit:50});
const row={evidence_id:2,document_id:3,source_type:"CSV_ROW",source_filename:"fixture.csv",ordinal:7,document_version:1,
  source_effective_date:"2026-11-11",role:"REGISTER_STATUS",fields:{custom_header:"<em>literal</em>",status:"green",last_updated:"2026-11-11",due_date:"2026-11-30"}};
const pdf={evidence_id:8,document_id:9,source_type:"PDF_PAGE",ordinal:2,document_version:1,source_filename:"fixture.pdf",
  page_text:"🔎 ramp obstructed; see review notes."};
const quote={...pdf,association_status:"VERIFIED",quotation:"ramp obstructed",original_source_offsets:[2,17]};
const milestones=[
  {milestone_id:"T-1-M1",milestone_name:"Synthetic handover",original_register_status:"GREEN",derived_monitoring_status:"HIDDEN_HANDOVER_RISK",upcoming_handover_flag:true,evidence_coverage_status:"COMPLETE"},
  {milestone_id:"T-1-M2",milestone_name:"Synthetic sign",original_register_status:"AMBER",derived_monitoring_status:"INSUFFICIENT_EVIDENCE",evidence_coverage_status:"PARTIAL"},
];
const projects=Array.from({length:9},(_,i)=>({project_id:"T-"+(i+1),name:i===8?"Rural route":"Lake project "+(i+1),
  district:i===8?"Region only":"Fixture district",milestone_count:i===0?2:1}));

function mount(component,path="/") {
  const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
  return render(<MemoryRouter initialEntries={[path]}><ReviewContext.Provider value={ctx}><QueryClientProvider client={client}>
    {component}
  </QueryClientProvider></ReviewContext.Provider></MemoryRouter>);
}

beforeEach(()=>{
  vi.stubGlobal("fetch",vi.fn(async url=>({ok:true,json:async()=>url.endsWith(".json")?{"Fixture district":{latitude:26,longitude:80}}:{features:[]}})));
  read.mockImplementation(async(path,params)=>{
    if(path==="/projects") return envelope(page(projects.filter(p=>!params.search||p.name.toLowerCase().includes(params.search.toLowerCase()))));
    if(path.startsWith("/projects/")) return envelope({...projects.find(p=>p.project_id===path.split("/").at(-1)),financial:{},
      milestones:page(path.endsWith("/T-1")?milestones:[milestones[1]])});
    return envelope(page([]));
  });
});

it("searches, pages and shows multiple register statuses for synthetic projects",async()=>{
  mount(<Directory/>);
  expect(await screen.findByRole("table",{name:"9 matching projects"},{},{timeout:4000})).toBeVisible();
  const first=await screen.findByRole("row",{name:/T-1 Lake/});
  expect(await within(first).findByText("Register GREEN")).toBeVisible();
  expect(within(first).getByText("Register AMBER")).toBeVisible();
  fireEvent.click(screen.getByRole("button",{name:"Next"}));
  expect(await screen.findByRole("link",{name:/T-9 Rural/})).toBeVisible();
  expect(await screen.findByText("Unmapped")).toBeVisible();
  fireEvent.change(screen.getByRole("searchbox",{name:"Project search"}),{target:{value:"Rural"}});
  expect(await screen.findByRole("table",{name:"1 matching projects"})).toBeVisible();
  expect(screen.getByRole("button",{name:"Next"})).toBeDisabled();
  fireEvent.click(screen.getByRole("button",{name:"Clear filters"}));
  expect(await screen.findByRole("table",{name:"9 matching projects"})).toBeVisible();
});

it("intersects city and district filters before paginating",()=>{
  const rows=[
    {district:"Mathura",city:"Vrindavan"}, {district:"Mathura",city:"Mathura"},
    {district:"Test district",city:"Vrindavan"}, {district:"Mathura"},
  ];
  expect(rows.filter(row=>projectMatches(row,{district:"Mathura",city:"Vrindavan"}))).toEqual([rows[0]]);
});

it("filters anomalies and unmapped projects without inventing a project status",()=>{
  const risks=[{project_id:"T-9",classification:"FINANCIAL_ANOMALY"}];
  const filters={district:"__unmapped__",category:"FINANCIAL_ANOMALY",risks,placements:{"Fixture district":{}}};
  expect(projects.filter(project=>projectMatches(project,filters)).map(p=>p.project_id)).toEqual(["T-9"]);
  expect(sortProjects(projects,"milestones")[0].project_id).toBe("T-1");
  expect(pageSlice([],4,8)).toMatchObject({offset:0,total:0,next_offset:null});
});

it("restores shareable dates, windows and IDs and rejects invalid values",()=>{
  const location=investigationLink("/evidence/8",ctx,{project_id:"T-1",milestone_id:"T-1-M1",risk_id:12,tab:"evidence"});
  const params=new URLSearchParams(location.split("?")[1]);
  expect(readContext(params)).toEqual(ctx);
  expect(params.get("milestone_id")).toBe("T-1-M1");
  expect(readContext(new URLSearchParams("review_date=2026-02-30&risk_window_days=500"))).toEqual(ctx);
  expect(["../x","0","1.5",null].map(positiveId)).toEqual([null,null,null,null]);
});

it("keeps original GREEN beside the derived status and shows missing deadlines independently",()=>{
  mount(<StatusComparison status="GREEN" derived="HIDDEN_HANDOVER_RISK" refs={[row]} explanation="Verified fixture blocker."/>);
  expect(screen.getByText("Register GREEN")).toBeVisible();
  expect(screen.getByText("Hidden handover risk")).toBeVisible();
  expect(screen.getByText("Unavailable")).toBeVisible();
  expect(screen.getByRole("link",{name:/Data row 7/})).toHaveAttribute("href",expect.stringContaining("/evidence/2"));
});

it("orders dated open, resolution and reopening events while excluding sibling and future evidence",()=>{
  const observe=(observation_id,classification,effective_date,milestone_id="T-1-M1")=>({
    observation_id,classification,milestone_id,source:{...quote,effective_date},supporting_sources:[],
  });
  const history={milestone_id:"T-1-M1",observations:[
    observe(4,"OPEN","2026-11-23"),observe(2,"OPEN","2026-11-17","T-1-M2"),
    observe(3,"RESOLVED","2026-11-20"),observe(1,"OPEN","2026-11-15"),observe(5,"RESOLVED",null),
    observe(6,"RESOLVED","2026-11-25"),observe(7,"OPEN","2026-11-23")],conflicting_observation_ids:[7]};
  expect(datedObservations(history,"2026-11-19").map(event=>event.observation_id)).toEqual([1]);
  expect(blockerEvents(history,date).map(event=>event.title)).toEqual(["Blocker opening","Explicit resolution","Blocker reopened","Conflicting observation"]);
  expect(milestoneEvents({milestone_id:"T-1-M2",review_date:date,source_citations:[]},[history])).toHaveLength(1);
});

it("keeps archived states distinct and restores an unpublished alert using its scope",()=>{
  const risk={project_id:"T-1",milestone_id:"T-1-M1",classification:"HIDDEN_HANDOVER_RISK",blocker_id:3,risk_id:null};
  const other={...risk,classification:"FINANCIAL_ANOMALY",milestone_id:null,blocker_id:null};
  expect(selectRisk([other,risk],new URLSearchParams("project_id=T-1&milestone_id=T-1-M1&blocker_id=3"))).toBe(risk);
  expect(previewKey(risk)).not.toEqual(previewKey(other));
  expect(["ACTIVE","PREVIEW","CLOSED","SUPERSEDED"].map(lifecycle))
    .toEqual(["Published active","Read-only evaluation","Closed alert","Superseded alert"]);
});

it("displays exact CSV values as text and marks only applicable columns",()=>{
  const {container}=render(<OriginalRow source={row} role="REGISTER_STATUS"/>);
  expect(screen.getByRole("table",{name:"Original CSV data row 7"})).toBeVisible();
  expect(screen.getByText("<em>literal</em>")).toBeVisible();
  expect(container.querySelector("em")).toBeNull();
  expect(screen.getByRole("row",{name:"status green"})).toHaveAttribute("data-relevant","true");
  expect(screen.getByRole("row",{name:/custom_header/})).toHaveAttribute("data-relevant","false");
});

it("verifies the exact quotation and refuses wrong page, document and offsets",()=>{
  expect(verifiedPassage(quote,pdf)).toBe("ramp obstructed");
  expect(verifiedPassage({...quote,ordinal:1},pdf)).toBeNull();
  expect(verifiedPassage({...quote,document_id:10},pdf)).toBeNull();
  expect(verifiedPassage({...quote,original_source_offsets:[0,15]},pdf)).toBeNull();
  expect([0,2,3,1.5].map(value=>validPage(value,2))).toEqual([false,true,false,false]);
});

it("loads only approved PDF bytes and aborts pending requests and destroys acquired workers",async()=>{
  let capturedSignal;
  documentBlob.mockImplementation(async(_id,signal)=>{capturedSignal=signal;
    return {type:"application/pdf",arrayBuffer:async()=>new Uint8Array([5,0]).buffer};});
  const destroy=vi.fn(async()=>{});
  const openDocument=vi.fn(()=>({destroy,promise:Promise.resolve({numPages:2})}));
  const load=loadOriginalPdf(9,{openDocument});
  expect((await load.promise).document.numPages).toBe(2);
  expect(openDocument).toHaveBeenCalledWith(expect.objectContaining({isEvalSupported:false,enableXfa:false}));
  load.dispose();
  expect(destroy).toHaveBeenCalledOnce();
  expect(capturedSignal.aborted).toBe(true);
  const unsupported=loadOriginalPdf(9,{fetchDocument:async()=>({type:"text/csv"}),openDocument});
  await expect(unsupported.promise).rejects.toThrow("Unsupported document type.");
  expect(openDocument).toHaveBeenCalledOnce();
  const pending=loadOriginalPdf(9,{openDocument,fetchDocument:async()=>({type:"application/pdf",arrayBuffer:async()=>new ArrayBuffer(4)})});
  pending.dispose();
  await expect(pending.promise).rejects.toMatchObject({name:"AbortError"});
  expect(openDocument).toHaveBeenCalledOnce();
});

it("records exact rupees, above-budget utilization and a scoped progress observation",()=>{
  mount(<FinancialRecord record={{project_id:"T-1",approved_rupees:1000000,spent_rupees:1134001,overrun_rupees:134001,
    remaining_rupees:null,utilization_pct:"113.40",financial_anomaly:true,coverage:"COMPLETE",
    physical_progress:[{percent:"25",scope:"MILESTONE",citation:row}]}}/>);
  expect(screen.getByTitle("₹1,34,001")).toBeVisible();
  expect(screen.getByText("113.4%")).toBeVisible();
  expect(screen.getByText(/physical progress · milestone scope/)).toBeVisible();
  expect(screen.getByTitle("Unavailable")).toBeVisible();
});

