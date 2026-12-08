import {QueryClient,QueryClientProvider} from "@tanstack/react-query";
import {act,fireEvent,render,screen,waitFor,within} from "@testing-library/react";
import {MemoryRouter} from "react-router";
import {afterAll,afterEach,beforeAll,describe,expect,it,vi} from "vitest";
import {api,retryJob,upload} from "../src/services/api";
import {retainPublishedMonitoring} from "../src/services/queries";
import {ProcessingContext,activeJob,multipart,refreshPublished,revisionStamp,validateFiles} from "../src/features/data-management/contracts";
import {Uploads} from "../src/features/data-management/Uploads";
import {filterSources} from "../src/features/data-management/Sources";
import {JobStatus} from "../src/features/data-management/ProcessingJobs";

const limits={bytes_per_file:32,inspection_files:2,pages_per_inspection:20};
const pdf=(name="field-notes.pdf",body="%PDF-data")=>new File([body],name,{type:"application/pdf"});
const csv=()=>new File(["id,data"],"register.csv",{type:"text/csv"});
const id="12".repeat(16);
const date="2026-11-24";
const meta={source_revision:14,monitoring_revision:"baseline",retrieval_revision:"baseline",monitoring:"CURRENT",retrieval:"CURRENT"};
const envelope=(data,warnings=[])=>({data,warnings,request_id:"test",review_date:date,data_revision:"14/base/base",
  freshness_status:meta.monitoring,meta});
afterEach(()=>vi.restoreAllMocks());

beforeAll(()=>{
  HTMLDialogElement.prototype.showModal=function(){this.setAttribute("open","");};
  HTMLDialogElement.prototype.close=function(){this.removeAttribute("open");};
});
afterAll(()=>{
  delete HTMLDialogElement.prototype.showModal;
  delete HTMLDialogElement.prototype.close;
});

function workspace() {
  const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
  const accepted=vi.fn(),openJobs=vi.fn(),token="synthetic-token-local-only";
  const wrapper=({children})=><QueryClientProvider client={client}><MemoryRouter>
    <ProcessingContext.Provider value={{accepted,token}}>{children}</ProcessingContext.Provider>
  </MemoryRouter></QueryClientProvider>;
  render(<Uploads date={date} openJobs={openJobs}/>,{wrapper});
  return {accepted,openJobs,token};
}

describe("upload validation and local operator acceptance",()=>{
  it("validates one CSV, multiple PDFs, safe extension, size, and filenames",()=>{
    expect(validateFiles("register",[csv()],limits)).toBeNull();
    expect(validateFiles("register",[csv(),csv()],limits)).toMatch(/one CSV/);
    expect(validateFiles("inspections",[pdf(),pdf("second.pdf")],limits)).toBeNull();
    expect(validateFiles("inspections",[pdf(),pdf(),pdf()],limits)).toMatch(/up to 2/);
    expect(validateFiles("inspections",[pdf("../field.pdf")],limits)).toMatch(/plain filename/);
    expect(validateFiles("inspections",[pdf("<img onerror='fetch()'>.pdf")],limits)).toMatch(/plain filename/);
    expect(validateFiles("inspections",[pdf("long.pdf","x".repeat(40))],limits)).toMatch(/smaller/);
    expect(validateFiles("inspections",[pdf("empty.pdf","")],limits)).toMatch(/empty/);
    expect(validateFiles("inspections",[csv()],limits)).toMatch(/Select a PDF/);
  });

  it("sends the exact opaque files and mapping under the authoritative multipart keys",async()=>{
    const request=vi.spyOn(api,"request").mockResolvedValue({status:202,data:envelope({job_id:id})});
    const first=csv(),second=pdf(),third=pdf("independent.pdf");
    const progress=vi.fn(), mapping='{"date_format":"YYYY-MM-DD"}';
    const register=multipart("register",[first],mapping);
    expect(register.get("file")).toBe(first);
    expect(register.get("column_mapping")).toBe(mapping);
    expect(multipart("inspections",[second,third],mapping).getAll("files")).toEqual([second,third]);
    await upload("register",register,"test-token",date,progress);
    expect(request).toHaveBeenCalledWith(expect.objectContaining({url:"/imports/register",method:"POST",data:register,
      params:{review_date:date},onUploadProgress:progress,headers:{"X-Operator-Token":"test-token"}}));
    await retryJob(id,"test-token");
    expect(request).toHaveBeenLastCalledWith(expect.objectContaining({url:"/jobs/"+id+"/retry",method:"POST"}));
    expect(()=>retryJob("../untrusted","test-token")).toThrow();
    expect(saveableBrowserCredentials()).toEqual([]);
  });

  it("applies the V2 column names and allocation scope together",async()=>{
    vi.spyOn(api,"request").mockResolvedValue({data:envelope(limits)});
    workspace();
    const button=await screen.findByRole("button",{name:"UP-Gov V2 Register Preset"});
    const field=screen.getByLabelText("Column mapping JSON");
    expect(field.value).toBe("");
    fireEvent.click(button);
    const preset=JSON.parse(multipart("register",[csv()],field.value).get("column_mapping"));
    expect(preset.financial_scope).toBe("milestone_allocated");
    expect(preset.columns).toMatchObject({milestone_name:"milestone",handover_date:"due_date",
      register_status:"status",register_date:"last_updated"});
  });

  it("supports multiple-file selection and removal before explicit confirmation",async()=>{
    const request=vi.spyOn(api,"request").mockResolvedValue({data:envelope(limits)});
    workspace();
    const input=await screen.findByLabelText("Choose PDFs",{exact:true});
    expect(input).toHaveAttribute("multiple");
    fireEvent.change(input,{target:{files:[pdf("alpha.pdf"),pdf("beta.pdf")]}});
    fireEvent.click(screen.getByRole("button",{name:"Remove beta.pdf"}));
    expect(screen.queryByText("beta.pdf")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button",{name:"Review PDF upload"}));
    const review=await screen.findByRole("dialog",{name:"Review inspection reports upload"});
    expect(within(review).getByText(date)).toBeInTheDocument();
    expect(within(review).getByText("alpha.pdf")).toBeInTheDocument();
    expect(request.mock.calls.filter(([config])=>config.method==="POST")).toHaveLength(0);
  });

  it("keeps the selected date and suppresses repeated acceptance while pending",async()=>{
    let settle;
    const request=vi.spyOn(api,"request").mockImplementation(config=>config.method==="POST"?
      new Promise(resolve=>{settle=resolve;}):Promise.resolve({data:envelope(limits)}));
    const {accepted,openJobs,token}=workspace();
    fireEvent.change(await screen.findByLabelText("Choose CSV",{exact:true}),{target:{files:[csv()]}});
    fireEvent.change(screen.getAllByLabelText("Upload review date")[0],{target:{value:"2026-11-23"}});
    fireEvent.click(screen.getByRole("button",{name:"Review CSV upload"}));
    const button=screen.getByRole("button",{name:"Submit register"});
    fireEvent.click(button);
    fireEvent.click(button);
    await waitFor(()=>expect(button).toBeDisabled());
    const posts=request.mock.calls.map(args=>args[0]).filter(item=>item.method==="POST");
    expect(posts).toHaveLength(1);
    expect(posts[0].params.review_date).toBe("2026-11-23");
    expect(posts[0].headers["X-Operator-Token"]).toBe(token);
    expect(screen.getByLabelText("Transferring files")).not.toHaveAttribute("value");
    await act(()=>settle({status:202,data:envelope({job_id:id,status:"COMPLETED"},["IDENTICAL_JOB_REUSED"])}));
    await waitFor(()=>expect(openJobs).toHaveBeenCalledWith(id,true));
    expect(accepted).toHaveBeenCalledTimes(1);
    expect(saveableBrowserCredentials()).toEqual([]);
  });

  it("reports uncertain acceptance and offers an explicit job lookup without retrying a POST",async()=>{
    const request=vi.spyOn(api,"request").mockImplementation(config=>config.method==="POST"?
      Promise.reject({code:"ERR_NETWORK"}):Promise.resolve({data:envelope(limits)}));
    const {openJobs}=workspace();
    fireEvent.change(await screen.findByLabelText("Choose PDFs",{exact:true}),{target:{files:[pdf()]}});
    fireEvent.click(screen.getByRole("button",{name:"Review PDF upload"}));
    fireEvent.click(screen.getByRole("button",{name:"Submit inspections"}));
    expect(await screen.findByRole("alert")).toHaveTextContent("Upload acceptance is uncertain");
    fireEvent.click(screen.getByRole("button",{name:"Inspect Processing Jobs"}));
    expect(openJobs).toHaveBeenCalledWith(null);
    expect(request.mock.calls.filter(([config])=>config.method==="POST")).toHaveLength(1);
  });
});

describe("scoped reads and publication",()=>{
  it("filters by authoritative source fields and tolerates unknown metadata",()=>{
    const first={filename:"field-notes.pdf",document_type:"INSPECTION_PDF",project_ids:["R1"],processing_status:"SUCCEEDED",
      first_source_date:"2026-11-20",last_source_date:date,document_id:3};
    const unknown={filename:"register.csv",document_type:"REGISTER_CSV",document_id:7};
    const filters={search:"NOTES",kind:"INSPECTION_PDF",project:"R1",status:"SUCCEEDED",day:"2026-11-21"};
    expect(filterSources([first,unknown],filters)).toEqual([first]);
    expect(filterSources([first,unknown],{search:"7"})).toEqual([unknown]);
    expect(filterSources([first,unknown],{...filters,day:"2026-11-25"})).toEqual([]);
  });

  it("invalidates scoped details and aggregate reads while leaving unrelated project details alone",async()=>{
    const client=new QueryClient(),page={review_date:date},related=["api","/projects/R1",page,null],
      unrelated=["api","/projects/R2",page,null],sources=["api","/sources",{...page,pages:"all"},null],
      aggregate=["api","/risks",page,null], generated=["api","/projects",{...page,pages:"all"},"old/base"],
      job=["api","/jobs/"+id,{}];
    [related,unrelated,sources,aggregate,generated,job].forEach(key=>client.setQueryData(key,{}));
    await refreshPublished(client,["R1"]);
    expect([related,sources,aggregate].every(key=>client.getQueryState(key).isInvalidated)).toBe(true);
    expect([unrelated,generated,job].every(key=>!client.getQueryState(key).isInvalidated)).toBe(true);
    const first=envelope({});
    expect(revisionStamp(first)).toBe(revisionStamp({...first,request_id:"different request"}));
    expect(revisionStamp(first)).not.toBe(revisionStamp({...first,meta:{...meta,retrieval:"PARTIAL"}}));
    client.clear();
  });

  it("labels warning, interrupted, blocked and skipped states and polls only active jobs",()=>{
    render(<>{["COMPLETED_WITH_WARNINGS","INTERRUPTED","BLOCKED","SKIPPED"].map(status=><JobStatus key={status} status={status}/>)}</>);
    for(const name of ["Completed with warnings","Interrupted","Blocked","Skipped"]) expect(screen.getByText(name)).toBeVisible();
    expect(["QUEUED","RUNNING","NEEDS_REVIEW","FAILED","COMPLETED"].map(activeJob)).toEqual([true,true,false,false,false]);
  });

  it("preserves the last published metrics while processing or stale and adopts the new publication",()=>{
    const published=envelope({upcoming_milestones:2});
    const preview={...envelope({upcoming_milestones:1}),meta:{...meta,monitoring:"PROCESSING"}};
    const interrupted={...preview,meta:{...preview.meta,monitoring:"STALE"}};
    const processing=retainPublishedMonitoring(preview,published);
    expect(processing.data.upcoming_milestones).toBe(1);
    expect(processing.lastPublished).toBe(published);
    expect(retainPublishedMonitoring(interrupted,processing).lastPublished).toBe(published);
    const next=envelope({upcoming_milestones:1});
    expect(retainPublishedMonitoring(next,processing)).toBe(next);
  });
});

function saveableBrowserCredentials() {
  return [...Object.keys(localStorage),...Object.keys(sessionStorage)].filter(name=>/operator|token/i.test(name));
}
