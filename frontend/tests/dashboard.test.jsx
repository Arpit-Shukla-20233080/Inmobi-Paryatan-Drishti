import {fireEvent,render,screen,within,waitFor} from "@testing-library/react";
import {MemoryRouter} from "react-router";
import {beforeAll,beforeEach,expect,it,vi} from "vitest";
import App from "@/App";
import {read} from "@/services/api";
import {groupFacets,projectFacets,UNMAPPED} from "@/components/mapModel";
import {budgetSlices,decisionSlices,districtFinances,filterProjects,HANDOVERS,priorityAlerts,sameRevision} from "@/features/dashboard/model";

vi.mock("@/services/api",()=>({read:vi.fn(),api:{defaults:{baseURL:"http://localhost:8000/api/v1"}}}));
vi.mock("@/components/ProjectMap",()=>({default:({groups,onSelect})=><div>{groups.map(group=>
  <button type="button" key={group.id} onClick={()=>onSelect(group.id)}>Map group {group.id}: {group.items.length}</button>)}</div>}));

const projects=[{project_id:"TEST-1",district:"District A",name:"Fictional jetty",milestone_count:2},
  {project_id:"TEST-2",district:"District A",name:"Museum wing",milestone_count:1},
  {project_id:"TEST-3",district:"Region Z",name:"Visitor trail",milestone_count:1}];
const locations={"District A":{latitude:25,longitude:80,location_precision:"DISTRICT_LEVEL",location_source:"fixture"}};
const alerts=[
  {project_id:"TEST-1",milestone_id:"TEST-1-M1",classification:"HIDDEN_HANDOVER_RISK",original_register_status:"GREEN",days_remaining:6,deadline:"2026-11-30",citations:[]},
  {project_id:"TEST-2",milestone_id:"TEST-2-M1",classification:"OTHER_HANDOVER_RISK",original_register_status:"AMBER",days_remaining:14,deadline:"2026-12-08",citations:[]},
  {project_id:"TEST-3",milestone_id:null,classification:"FINANCIAL_ANOMALY",citations:[]},
];
const decision={project_id:"TEST-1",milestone_id:"TEST-1-M1",milestone_name:"Jetty handover",original_register_status:"GREEN",
  hidden_green_contradiction:true,derived_monitoring_status:"HIDDEN_HANDOVER_RISK",evidence_coverage_status:"COMPLETE",
  planned_due_date:"2026-11-30",effective_due_date:"2026-11-30",revised_due_date:null,days_remaining:6,
  blockers:[{blocker_id:1,state:"OPEN",issue:"Gate obstruction"}],source_citations:[]};
const totals={approved_rupees:9000000,spent_rupees:5000000,remaining_rupees:4000000,utilization_pct:"55.56",valid_projects:3,total_projects:3};
const summary={total_projects:3,total_milestones:4,upcoming_milestones:2,hidden_green_milestones:1,
  other_upcoming_milestones:1,decision_counts:{CONFIRMED_RISK:2,NO_CONFIRMED_RISK:1,INSUFFICIENT_EVIDENCE:1},
  financial_totals:totals,financial_anomalies:1,review_candidates:2};
const envelope=(data,day="2026-11-24",rev="one",fresh="CURRENT")=>({data,review_date:day,data_revision:rev,freshness_status:fresh,
  request_id:"unit",meta:{source_revision:3},warnings:[]});
const page=items=>({items,next_offset:null,total:items.length});
const setup=()=>render(<MemoryRouter><App/></MemoryRouter>);
beforeAll(async()=>{
  HTMLDialogElement.prototype.showModal=function(){this.setAttribute("open","");};
  HTMLDialogElement.prototype.close=function(){this.removeAttribute("open");};
  await import("@/features/Overview");});
beforeEach(()=>{
  vi.stubGlobal("ResizeObserver",class {observe(){} unobserve(){} disconnect(){}});
  vi.stubGlobal("fetch",vi.fn(async name=>({ok:true,json:async()=>name.endsWith(".json")?locations:{features:[]}})));
  read.mockImplementation(async(path,params)=>{
    const day=params?.review_date;
    if(path==="/system/status") return {storage_ready:true,ai_available:false};
    if(path==="/assistant/status") return envelope({bge_ready:false});
    if(path==="/dashboard/summary") return envelope(summary,day);
    if(path==="/projects") return envelope(page(params.decision_status==="INSUFFICIENT_EVIDENCE"?[projects[0]]:
      params.decision_status==="NO_CONFIRMED_RISK"?[projects[2]]:projects),day);
    if(path==="/risks") return envelope(page(alerts),day);
    if(path==="/milestones/TEST-1-M1") return envelope(decision,day);
    if(path==="/projects/TEST-1") return envelope({...projects[0],financial:totals,milestones:page([decision])},day);
    return envelope(page([]),day);
  });
});

it("uses priority and uncertainty separately when a project has several decisions",()=>{
  const facets=projectFacets(projects,locations,alerts,new Set(["TEST-1","TEST-3"]),new Set(["TEST-1"]));
  const grouped=groupFacets(facets);
  expect(grouped.groups[0]).toMatchObject({tone:"red",uncertain:1,counts:{HIDDEN_HANDOVER_RISK:1,OTHER_HANDOVER_RISK:1}});
  expect(grouped.unmapped[0]).toMatchObject({project_id:"TEST-3",financial:true,location_precision:"UNMAPPED"});
  expect(filterProjects(facets,{search:"trail",district:UNMAPPED,category:"FINANCIAL_ANOMALY"})).toHaveLength(1);
  expect(filterProjects(facets,{search:"",district:"District A",category:"INSUFFICIENT_EVIDENCE"}).map(p=>p.project_id)).toEqual(["TEST-1"]);
});
it("preserves inclusive deadline and excludes financial anomalies from priority alerts",()=>{
  expect(priorityAlerts(alerts,new Set(projects.map(p=>p.project_id)),HANDOVERS).map(a=>a.days_remaining)).toEqual([6,14]);
});
it("validates exact proportions, incomplete budget values and overruns",()=>{
  expect(budgetSlices(totals).map(slice=>slice.value)).toEqual([5000000,4000000]);
  expect(budgetSlices({...totals,remaining_rupees:-50,overrun_rupees:50})).toBeNull();
  expect(budgetSlices({...totals,spent_rupees:null})).toBeNull();
});
it("keeps confirmed subtypes mutually exclusive",()=>{
  expect(decisionSlices(summary).map(item=>item.value)).toEqual([1,1,1,1]);
  expect(decisionSlices({...summary,hidden_green_milestones:3})).toBeNull();
});
it("compares complete project records without double-counting and uses weighted utilization",()=>{
  const p=projectFacets(projects,locations,alerts,new Set());
  const a={project_id:"TEST-1",coverage:"COMPLETE",approved_rupees:100,spent_rupees:90};
  const b={project_id:"TEST-2",coverage:"COMPLETE",approved_rupees:900,spent_rupees:90};
  const c={project_id:"TEST-3",coverage:"MISSING",approved_rupees:null,spent_rupees:null};
  expect(districtFinances([p[0],...p],[a,b,c],[alerts[0],...alerts])).toEqual([
    {district:"District A",projects:2,milestones:3,confirmed:2,complete:2,approved:1000,spent:180,utilization:18},
    {district:"Unmapped",projects:1,milestones:1,confirmed:0,complete:0,approved:0,spent:0,utilization:null}]);
  expect(districtFinances(p,[a,b,c],null)[0].confirmed).toBeNull();
});
it("requires consistent review dates, freshness and revision when joining portfolio responses",()=>{
  const v=envelope({});
  for(const other of [envelope({},"2026-11-22"),envelope({},v.review_date,"two"),envelope({},v.review_date,"one","STALE")]) {
    expect(sameRevision(v,other)).toBe(false);
  }
  expect(sameRevision(v,envelope({}))).toBe(true);
});
it("follows KPI filters, keeps portfolio totals visible and resets match scope",async()=>{
  setup();
  const metrics=await screen.findByLabelText("Portfolio metrics",{}, {timeout:4000});
  await screen.findByRole("button",{name:/Map group District A/});
  fireEvent.click(within(metrics).getByRole("button",{name:/Hidden GREEN risks/}));
  expect(await screen.findByRole("button",{name:"Map group District A: 1"})).toBeVisible();
  expect(screen.getByText("Portfolio-wide totals")).toBeVisible();
  expect(within(metrics).getByRole("button",{name:/Total projects/})).toHaveTextContent("3");
  fireEvent.click(screen.getByText(/^Filters/,{selector:"summary"}));
  fireEvent.click(screen.getByRole("button",{name:"Reset filters"}));
  expect(await screen.findByRole("button",{name:"Map group District A: 2"})).toBeVisible();
});
it("keeps list, project and scope synchronized and shows missing revised deadline",async()=>{
  setup();
  fireEvent.click(await screen.findByRole("button",{name:"Map group District A: 2"}));
  const list=screen.getByRole("list",{name:"Applicable projects"});
  fireEvent.click(within(list).getByRole("button",{name:/^TEST-1/}));
  const p=await screen.findByRole("dialog",{name:"Project intelligence"});
  fireEvent.click(await within(p).findByRole("button",{name:"Milestones",exact:true}));
  const status=await within(p).findByRole("region",{name:"Original versus derived status"});
  expect(await within(status).findByText("Register GREEN")).toBeVisible();
  expect(within(status).getByText("Hidden handover risk")).toBeVisible();
  expect(within(p).getByText("Verified revised deadline").parentElement).toHaveTextContent("Unavailable");
  fireEvent.click(within(p).getByRole("button",{name:"Close project"}));
  fireEvent.click(screen.getByText(/^Filters/,{selector:"summary"}));
  fireEvent.change(screen.getByRole("searchbox",{name:"Project search"}),{target:{value:"museum"}});
  await waitFor(()=>expect(within(list).queryByRole("button",{name:/^TEST-1/})).toBeNull());
  await waitFor(()=>expect(screen.queryByRole("dialog",{name:"Project intelligence"})).toBeNull());
});

it("preserves the project list when local geography fails and reports precision as unavailable",async()=>{
  vi.mocked(fetch).mockResolvedValue({ok:false});
  setup();
  expect(await screen.findByText("Geographic inventory unavailable")).toBeVisible();
  const list=await screen.findByRole("list",{name:"Applicable projects"});
  expect(within(list).queryByText(/district unresolved/)).toBeNull();
  expect(screen.queryByRole("button",{name:/Unmapped projects/})).toBeNull();
  fireEvent.click(within(list).getByRole("button",{name:/^TEST-1/}));
  const panel=await screen.findByRole("dialog",{name:"Project intelligence"});
  expect(await within(panel).findByText(/Location precision unavailable/)).toBeVisible();
});

it.each(["PROCESSING","STALE"])("shows %s explicitly without treating prior alerts as current",async freshness=>{
  const defaultRead=read.getMockImplementation();
  read.mockImplementation(async (...args)=>{
    const response=await defaultRead(...args);
    return args[0].startsWith("/dashboard") ? {...response,freshness_status:freshness}:response;
  });
  setup();
  expect(await screen.findByText("Monitoring is "+freshness.toLowerCase()+" for this review.")).toBeVisible();
  expect(await screen.findByText("Priority alerts unavailable for this revision.")).toBeVisible();
});

it("keeps a missing KPI unavailable rather than displaying a zero",async()=>{
  const defaultRead=read.getMockImplementation();
  read.mockImplementation(async (...args)=>{
    const response=await defaultRead(...args);
    if(args[0]==="/dashboard/summary") return {...response,data:{...response.data,total_projects:null}};
    return response;
  });
  setup();
  const metrics=await screen.findByLabelText("Portfolio metrics");
  expect(within(metrics).getByRole("button",{name:/Total projects/})).toHaveTextContent("—");
});
