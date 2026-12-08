import {QueryClient,QueryClientProvider} from "@tanstack/react-query";
import {fireEvent,render,screen,waitFor,within} from "@testing-library/react";
import {MemoryRouter} from "react-router";
import {afterAll,afterEach,beforeAll,describe,expect,it,vi} from "vitest";
import {api,reportPdf} from "../src/services/api";
import {ProcessingContext} from "../src/features/data-management/contracts";
import {makeConfiguration} from "../src/features/reports/ReportBuilder";
import {canApprove,ReportReview} from "../src/features/reports/ReportReview";
import {EvidenceLink,reportPath} from "../src/features/reports/presentation";

const id="a".repeat(64);
const date="2026-11-24";
const scope={date,riskWindow:14,link:(path,fields)=>path+"?"+new URLSearchParams(fields).toString()};
const evidence={number:1,evidence_id:72,document_id:12,filename:"field-notes.pdf",ordinal:2,version:3,source_type:"PDF_PAGE",
  source_date:"2026-11-23",project_id:"XX-01",milestone_ids:["XX-01-M1"],roles:["BLOCKER_OPEN"],quotation:"Gate obstructs the approach."};
const source=(data)=>({request_id:"fixture",review_date:date,data,warnings:[],meta:{}});
const fixture={report_id:2,revision_id:9,version:3,review_date:date,risk_window_days:14,state:"DRAFT",
  needs_refresh:false,superseded:false,sha256:id,data_revision:"1/base/base",generated_at:"2026-12-05T10:00:00Z",
  snapshot:{selected_actions:["gate/1"],commentary:"",configuration:{priority_limit:2},facts:{
    scope_label:"Fixture project", project_ids:["XX-01"],milestones:1,upcoming:1,hidden_green:1,insufficient:0,extraction_candidates:1,
    totals:{approved_rupees:100000,spent_rupees:40000,remaining_rupees:60000,utilization_pct:"40.00"},totals_scope:"COMPLETE",
    sources:[evidence],findings:[{key:"gate",project_id:"XX-01",milestone_id:"XX-01-M1",issue:"gate",classification:"HIDDEN_HANDOVER_RISK",
      register_status:"GREEN",register_date:"2026-11-20",inspection_date:"2026-11-23",
      planned_date:"2026-11-29",deadline:"2026-11-29",revised_date:null,days_remaining:5,owner_role:"engineer",refs:[1],
      actions:[{key:"gate/1",text:"Confirm clearance."}]}],finances:[],gaps:[],resolutions:[],
  }}};

beforeAll(()=>{
  HTMLDialogElement.prototype.showModal=function(){this.setAttribute("open","");};
  HTMLDialogElement.prototype.close=function(){this.removeAttribute("open");};
});
afterAll(()=>{
  delete HTMLDialogElement.prototype.showModal;
  delete HTMLDialogElement.prototype.close;
});
afterEach(()=>vi.restoreAllMocks());

function review(record=fixture,client=new QueryClient({defaultOptions:{queries:{retry:false}}})) {
  const reread=vi.fn(),onRevision=vi.fn();
  const view=render(<QueryClientProvider client={client}><MemoryRouter>
    <ProcessingContext.Provider value={{token:"synthetic-token",setToken:vi.fn()}}>
      <ReportReview record={record} context={scope} onRevision={onRevision} reread={reread}/>
    </ProcessingContext.Provider></MemoryRouter></QueryClientProvider>);
  return {...view,client,reread,onRevision};
}

describe("report editor, immutable preview and source links",()=>{
  it("sends only configuration and selected entity identities",()=>{
    const fields={kind:"PRIORITIES",projects:["XX-01"],risk:9,milestone:"XX-01-M1",date,window:"14",limit:"2"};
    expect(makeConfiguration(fields)).toEqual({scope:{kind:"PRIORITIES",project_ids:["XX-01"],risk_ids:[9]},
      review_date:date,risk_window_days:14,priority_limit:2});
    expect(makeConfiguration({...fields,kind:"DISTRICT",district:"Varanasi"}).scope).toEqual({kind:"DISTRICT",district:"Varanasi"});
    expect(makeConfiguration({...fields,kind:"PORTFOLIO"}).scope).toEqual({kind:"PORTFOLIO"});
  });

  it("renders dated facts, uncertainty and validated evidence navigation",()=>{
    review();
    const finding=screen.getByRole("article",{name:"XX-01-M1 finding"});
    expect(within(finding).getByText("Register GREEN")).toBeVisible();
    expect(within(finding).getByText("Unverified")).toBeVisible();
    expect(within(finding).getByText("engineer")).toBeVisible();
    const link=within(finding).getByRole("link",{name:/Open source 1/});
    expect(link).toHaveAttribute("href",expect.stringMatching(/^\/evidence\/72\?/));
    expect(link.getAttribute("href")).toContain("report_revision=9");
    expect(link.getAttribute("href")).not.toContain("Gate obstructs");
  });

  it("holds unsaved corrective actions across evidence navigation and requires a new revision",()=>{
    const first=review();
    fireEvent.click(screen.getByRole("checkbox",{name:"Confirm clearance."}));
    expect(screen.getByRole("button",{name:"Review and approve"})).toBeDisabled();
    expect(screen.getByRole("button",{name:"Preview draft PDF"})).toBeDisabled();
    first.unmount();
    review(fixture,first.client);
    expect(screen.getByRole("checkbox",{name:"Confirm clearance."})).not.toBeChecked();
    expect(screen.getByRole("button",{name:"Save action review as new draft"})).toBeEnabled();
  });

  it("requires explicit confirmation and sends the approval to the exact revision with its hash",async()=>{
    const request=vi.spyOn(api,"request").mockResolvedValue({data:source({...fixture,state:"APPROVED"})});
    const {reread}=review();
    fireEvent.click(screen.getByRole("button",{name:"Review and approve"}));
    const dialog=screen.getByRole("dialog",{name:"Approve exact revision 3"});
    const submit=within(dialog).getByRole("button",{name:"Approve revision"});
    fireEvent.change(within(dialog).getByLabelText("Self-declared approver"),{target:{value:"Synthetic reviewer"}});
    expect(submit).toBeDisabled();
    fireEvent.click(within(dialog).getByRole("checkbox"));
    fireEvent.click(submit);
    await waitFor(()=>expect(reread).toHaveBeenCalled());
    expect(request).toHaveBeenCalledWith(expect.objectContaining({url:"/reports/2/revisions/9/approve",method:"POST",
      data:{expected_sha256:id,approver_label:"Synthetic reviewer",confirmed:true},headers:{"X-Operator-Token":"synthetic-token"}}));
  });

  it("blocks approval for stale and earlier drafts and routes refresh to the selected revision",async()=>{
    const request=vi.spyOn(api,"request").mockResolvedValue({data:source({...fixture,revision_id:10})});
    const {onRevision}=review({...fixture,needs_refresh:true});
    expect(canApprove({...fixture,superseded:true},false,false)).toBe(false);
    expect(screen.getByRole("button",{name:"Review and approve"})).toBeDisabled();
    fireEvent.click(screen.getByRole("button",{name:"Refresh draft"}));
    await waitFor(()=>expect(onRevision).toHaveBeenCalledWith(expect.objectContaining({data:expect.objectContaining({revision_id:10})})));
    expect(request).toHaveBeenCalledWith(expect.objectContaining({url:"/reports/2/revisions/9/refresh",method:"POST"}));
  });

  it("accepts PDF bytes from revision routes and rejects other paths or media",async()=>{
    const call=vi.spyOn(api,"request").mockResolvedValue({data:new Blob(["bad"],{type:"text/html"})});
    await expect(reportPdf("/etc/passwd")).rejects.toThrow("Invalid report PDF reference");
    expect(()=>reportPath("../secret",2)).toThrow();
    expect(call).not.toHaveBeenCalled();
    await expect(reportPdf("/reports/2/revisions/9/preview")).rejects.toThrow("Invalid PDF format");
    expect(call).toHaveBeenCalledWith(expect.objectContaining({responseType:"blob"}));
  });

  it("renders unsafe filenames as inert source text",()=>{
    render(<MemoryRouter><EvidenceLink record={fixture} context={scope} source={{...evidence,filename:"<img src=x>.pdf"}}/></MemoryRouter>);
    expect(screen.getByText(/<img src=x>/)).toBeVisible();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });
});
