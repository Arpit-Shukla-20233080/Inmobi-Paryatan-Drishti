import {fireEvent,render,screen,waitFor,within} from "@testing-library/react";
import {MemoryRouter} from "react-router";
import {beforeAll,beforeEach,describe,expect,it,vi} from "vitest";
import App from "@/App";
import {read} from "@/services/api";
import {monitoring,queryKey} from "@/services/queries";
import {formatMoney,formatPercent,StatusBadge,MetricCard} from "@/components/ui";
import {Building} from "lucide-react";
import {groupProjects,validLocation} from "@/components/mapModel";

vi.mock("@/services/api",()=>({read:vi.fn()}));
vi.mock("@/components/ProjectMap",()=>({default:()=> <div>Local map test surface</div>}));
const envelope=(data)=>({data,data_revision:"fixture/1",review_date:"2026-11-24",meta:{},warnings:[],freshness_status:"CURRENT"});
const dashboard={total_projects:3,total_milestones:8,hidden_green_milestones:1,upcoming_milestones:2,
  decision_counts:{INSUFFICIENT_EVIDENCE:4},financial_totals:{utilization_pct:"42.56"}};
function mount(path="/"){return render(<MemoryRouter initialEntries={[path]}><App/></MemoryRouter>);}
beforeAll(async()=>{await import("@/features/Overview");});
beforeEach(()=>{
  read.mockImplementation(async(path)=>path==="/system/status"? {storage_ready:true,ai_available:false}:
    path==="/dashboard/summary"?envelope(dashboard):path==="/assistant/status"?envelope({bge_ready:false}):
    envelope({items:[],next_offset:null}));
  vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({})})));
});
describe("application foundation",()=>{
  it("renders backend values while AI is unavailable",async()=>{
    mount();
    expect(await screen.findByRole("button",{name:/Budget utilization.*42\.56%/},{},{timeout:3000})).toBeVisible();
    expect(screen.queryByLabelText("System readiness")).toBeNull();
    expect(screen.getByLabelText("Workspace language")).toBeVisible();
    expect(screen.getAllByText("Data current")[0]).toBeVisible();
  });
  it("switches cache keys and API dates",async()=>{
    mount();
    const date=screen.getByLabelText("Review date");
    fireEvent.change(date,{target:{value:"2026-10-02"}});
    await waitFor(()=>expect(read).toHaveBeenCalledWith("/dashboard/summary",
      {review_date:"2026-10-02",risk_window_days:14},expect.anything(),true));
    expect(queryKey("/risks",monitoring("2026-10-02",14))).not.toEqual(queryKey("/risks",monitoring("2026-10-01",14)));
  });
  it("navigates with an active route and collapses the sidebar",async()=>{
    mount("/projects");
    const nav=within(screen.getAllByRole("navigation",{name:"Primary navigation"})[0]);
    expect(nav.getByRole("link",{name:"Projects"})).toHaveAttribute("aria-current","page");
    fireEvent.click(screen.getByRole("button",{name:"Collapse sidebar"}));
    expect(screen.getByRole("button",{name:"Expand sidebar"})).toBeVisible();
    fireEvent.click(nav.getByRole("link",{name:"Reports"}));
    expect(await screen.findByRole("heading",{name:"Reports"})).toBeVisible();
  });
  it("reports outages and supports retry",async()=>{
    read.mockRejectedValue(new Error("offline"));
    mount();
    expect(await screen.findByText("Monitoring data unavailable")).toBeVisible();
    expect(screen.getByRole("button",{name:"Try again"})).toBeVisible();
    expect(screen.queryByText("42.56%")).toBeNull();
  });
  it("renders empty results and invalid routes",async()=>{
    read.mockResolvedValue(envelope({...dashboard,total_projects:0}));
    const app=mount();
    expect(await screen.findByText("No projects for this review")).toBeVisible();
    app.unmount();
    mount("/missing-route");
    expect(screen.getByText("Unknown route")).toBeVisible();
  });
});
describe("formatting and map grouping",()=>{
  it("keeps missing values distinct from zero and formats integer rupees",()=>{
    expect(formatMoney(83200000)).toBe("₹8.32 crore");
    expect(formatMoney(400000)).toBe("₹4 lakh");
    expect(formatMoney(null)).toBe("—"); expect(formatPercent(null)).toBe("—"); expect(formatPercent("0")).toBe("0%");
    render(<MetricCard icon={Building} label="Unknown value"/>);
    expect(screen.getByText("—")).toBeVisible();
  });
  it("distinguishes original GREEN, hidden risk, no confirmed risk, and insufficient evidence",()=>{
    render(<>{["GREEN","HIDDEN_HANDOVER_RISK","NO_CONFIRMED_RISK","INSUFFICIENT_EVIDENCE"].map(s=><StatusBadge key={s} status={s}/>)}</>);
    expect(screen.getByText("Register GREEN")).toHaveClass("tone-teal");
    expect(screen.getByText("Hidden handover risk")).toHaveClass("tone-red");
    expect(screen.getByText("No confirmed risk")).toHaveClass("tone-teal");
    expect(screen.getByText("Insufficient evidence")).toHaveClass("tone-gray");
  });
  it("groups supported approximate locations and leaves region-only records unmapped",()=>{
    const location={latitude:30,longitude:80,location_precision:"DISTRICT_LEVEL",location_source:"local boundary"};
    expect(validLocation(location)).toBe(true);
    expect(validLocation({...location,latitude:91})).toBe(false);
    const result=groupProjects([{project_id:"one",district:"District"},{project_id:"two",district:"District"},
      {project_id:"three",district:"Region"}],{District:location},[{project_id:"one",classification:"HIDDEN_HANDOVER_RISK"}],new Set(["two"]));
    expect(result.groups[0]).toMatchObject({tone:"red",counts:{HIDDEN_HANDOVER_RISK:1,NO_CONFIRMED_RISK:1}});
    expect(result.unmapped[0]).toMatchObject({project_id:"three",location_precision:"UNMAPPED"});
  });
});
