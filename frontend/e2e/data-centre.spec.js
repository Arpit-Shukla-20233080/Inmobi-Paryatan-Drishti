import {test,expect} from "@playwright/test";
import {execFileSync} from "node:child_process";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";

const shots=join(process.env.PLAYWRIGHT_ARTIFACT_DIR||"../storage/benchmarks","phase19-");
const original=process.env.PLAYWRIGHT_BASE_URL||"http://127.0.0.1:5173";
const intakePort=process.env.PLAYWRIGHT_INTAKE_PORT||"5174";
const intakeApiPort=process.env.PLAYWRIGHT_INTAKE_API_PORT||"8001";
const isolated="http://127.0.0.1:"+intakePort;
const api="http://127.0.0.1:"+intakeApiPort+"/api/v1";
const runtime=process.env.PLAYWRIGHT_PHASE19_RUNTIME;
const context="?review_date=2026-11-24&risk_window_days=14";
const running=["QUEUED","RUNNING"];

async function shot(page,name,fullPage=true) {
  await page.mouse.move(1,1);
  if(fullPage) await page.evaluate(()=>globalThis.scrollTo({top:0,behavior:"instant"}));
  await page.screenshot({path:shots+name+".png",fullPage,animations:"disabled"});
}
async function restrict(page,port) {
  const outside=[];
  await page.route("**/*",route=>{
    const url=new URL(route.request().url());
    if(url.hostname==="me.kis.v2.scr.kaspersky-labs.com") return route.fulfill({contentType:"application/javascript",body:""});
    if(url.hostname!=="127.0.0.1"||!port.includes(url.port)) {outside.push(url.origin);return route.abort();}
    return route.continue();
  });
  return outside;
}
const heading=(page,name)=>page.getByRole("heading",{name,exact:true});
const metric=(page,name)=>page.getByRole("button",{name:new RegExp("^"+name)});
const panel=page=>page.getByRole("region",{name:"Selected project",exact:true});

test("read-only original source inventory, exact locations, and extraction review queue",async({page})=>{
  const outside=await restrict(page,["5173","8000"]);
  await page.setViewportSize({width:1440,height:990});
  const start=Date.now();
  await page.goto(original+"/data"+context);
  await expect(page.getByText("Exact source records",{exact:true}).locator("..")).toContainText("35");
  const overview=Date.now()-start;
  await expect(page.getByText("Project registers",{exact:true}).locator("..")).toContainText("1");
  await expect(page.getByText("Inspection PDFs",{exact:true}).locator("..")).toContainText("12");
  await expect(page.getByText("Extraction review candidates",{exact:true}).locator("..")).toContainText("6");
  await expect(page.getByText("No processing jobs yet",{exact:true})).toBeVisible();
  await shot(page,"data-overview");
  const libraryStart=Date.now();
  await page.getByRole("button",{name:"Source Library",exact:true}).click();
  await expect(page.getByRole("table",{name:"Original source documents"})).toBeVisible();
  console.log("PHASE19_BASELINE",JSON.stringify({overview_ms:overview,source_library_ms:Date.now()-libraryStart}));
  await expect(page.getByText("13 records",{exact:true})).toBeVisible();
  await shot(page,"source-library");
  await page.getByRole("button",{name:"Next",exact:true}).click();
  expect(await page.getByRole("table").getByRole("row").count()).toBe(4);
  await page.getByLabel("Source type",{exact:true}).selectOption("INSPECTION_PDF");
  await expect(page.getByText("12 records",{exact:true})).toBeVisible();
  await page.getByLabel("Verified project",{exact:true}).selectOption("VAR-07");
  await page.getByRole("link",{name:"VAR-07_inspection.pdf",exact:true}).click();
  await heading(page,"VAR-07_inspection.pdf").scrollIntoViewIfNeeded();
  await page.getByRole("link",{name:"Page 2",exact:true}).click();
  await expect(page.getByText(/Page 2/, {exact:false}).first()).toBeVisible();
  await page.goBack();
  await page.getByRole("button",{name:"Needs Review",exact:true}).click();
  await expect(page.locator(".data-review-counts")).toContainText("6 extraction review candidates");
  await expect(page.locator(".data-review-counts")).toContainText("5 insufficient-evidence milestone decisions");
  await expect(page.locator(".data-candidate")).toHaveCount(6);
  await expect(page.locator(".data-candidate blockquote").first()).toBeVisible();
  await shot(page,"needs-review");
  expect(outside).toEqual([]);
});

for(const [name,width,height,tab] of [["tablet",820,1180,"sources"],["mobile",390,844,"upload"]]) {
  test("Data Centre "+name+" layout",async({page})=>{
    await restrict(page,["5173","8000"]);
    await page.setViewportSize({width,height});
    await page.goto(original+"/data"+context+"&tab="+tab);
    await expect(heading(page,"Data Centre")).toBeVisible();
    await expect(heading(page,tab==="upload"?"Inspection reports":"Source library")).toBeVisible();
    if(tab==="sources") await expect(page.getByText("13 records",{exact:true})).toBeVisible();
    expect(await page.evaluate(()=>globalThis.document.documentElement.scrollWidth)).toBe(width);
    await shot(page,name);
  });
}

if(runtime) test("real browser uploads resolve and open a handover risk and refresh assistant evidence",async({page,request})=>{
  test.setTimeout(510000);
  const browserContext=page.context();
  const map=await browserContext.newPage(), dashboard=await browserContext.newPage(), assistant=await browserContext.newPage();
  const outside=(await Promise.all([page,map,dashboard,assistant].map(p=>restrict(p,[intakePort,intakeApiPort]))));
  const token=JSON.parse(readFileSync(join(runtime,"operator.json"),"utf8")).token;
  const get=async(path,params)=>{
    const reply=await request.get(api+path,{params});
    expect(reply.ok(),path+" HTTP "+reply.status()).toBe(true);
    return reply.json();
  };
  const report={};
  const save=()=>writeFileSync(shots+"live-results.json",JSON.stringify(report,null,2));
  const counts=()=>JSON.parse(execFileSync("../backend/.venv/Scripts/python.exe",[
    "../scripts/phase19_browser_runtime.py","--snapshot",runtime],{encoding:"utf8"}));
  const response=async(p,path,method="POST")=>p.waitForResponse(r=>new URL(r.url()).pathname.endsWith(path)&&r.request().method()===method,{timeout:195000});
  const mapPath="/map"+context+"&project_id=VAR-07&milestone_id=VAR-07-M2";
  const dataPath="/data"+context;
  const riskPath="/risks"+context;
  await Promise.all([page,map,dashboard,assistant].map(p=>p.setViewportSize({width:1440,height:1000})));
  const before=await get("/dashboard/summary");
  expect(before.data.upcoming_milestones).toBe(2);
  expect(before.data.hidden_green_milestones).toBe(1);
  const initialRisks=(await get("/risks")).data.items;
  const originalAlert=initialRisks.find(r=>r.milestone_id==="VAR-07-M2"&&r.classification==="HIDDEN_HANDOVER_RISK");
  expect(originalAlert?.risk_id).toBeTruthy();
  await Promise.all([page.goto(isolated+dataPath+"&tab=upload"),map.goto(isolated+mapPath),
    dashboard.goto(isolated+"/"),assistant.goto(isolated+mapPath)]);
  await expect(metric(dashboard,"Upcoming handover risks")).toHaveText(/2/);
  await expect(panel(map).getByText("Hidden handover risk",{exact:true})).toBeVisible();
  const marker=map.getByRole("button",{name:/Select Varanasi district/});
  await expect(marker).toBeVisible();
  const markerPosition=()=>marker.evaluate(button=>button.closest(".leaflet-marker-icon")?.style.transform);
  const position=await markerPosition();
  expect(position).toBeTruthy();
  await shot(dashboard,"dashboard-before");
  await panel(assistant).getByRole("link",{name:"Ask AI about this project"}).click();
  const question=assistant.getByRole("textbox",{name:/Ask about/});
  await expect(question).toBeVisible();
  const answers=assistant.getByRole("article",{name:"Assistant answer"});
  async function ask(text) {
    const count=await answers.count();
    const start=Date.now(), replied=response(assistant,"/assistant/ask");
    await question.fill(text);
    await assistant.getByRole("button",{name:"Send",exact:true}).click();
    const envelope=await (await replied).json();
    await expect(answers.nth(count)).toBeVisible();
    expect(envelope.data.validation.validation_policy_version).toBe("local-evidence/1");
    expect(envelope.data.validation.validation_status).toBe("PASSED");
    return {answer:envelope.data,revision:envelope.data_revision,visible_ms:Date.now()-start,view:answers.nth(count)};
  }
  const oldAnswer=await ask("Show the blocker history for VAR-07-M2.");
  expect(oldAnswer.answer.answer_text).toContain("OPEN");

  const choose=async(...names)=>page.getByLabel("Choose PDFs",{exact:true}).setInputFiles(names.map(name=>join(runtime,name)));
  const operator=async()=>page.getByLabel("Local operator token",{exact:true}).fill(token);
  await expect(heading(page,"Project register")).toBeVisible();
  await shot(page,"csv-upload");
  await operator();
  await choose("ramp-resolution.pdf","safety-gate.pdf");
  await expect(page.getByRole("button",{name:"Remove safety-gate.pdf"})).toBeVisible();
  await shot(page,"multiple-pdf");
  await page.getByRole("button",{name:"Remove safety-gate.pdf"}).click();
  await page.getByRole("button",{name:"Review PDF upload",exact:true}).click();
  await expect(page.getByRole("dialog")).toContainText("2026-11-24");
  await shot(page,"upload-review");
  const uploadStart=Date.now();
  const acceptedEvent=response(page,"/imports/inspections");
  await page.getByRole("button",{name:"Submit inspections",exact:true}).click();
  const accepted=await acceptedEvent;
  expect(accepted.status()).toBe(202);
  report.resolution_accept_ms=Date.now()-uploadStart;
  const job=(await accepted.json()).data;
  expect(job.status).toBe("QUEUED");
  await expect(page.getByTestId("job-id")).toHaveText(job.job_id);
  await expect(page.getByRole("status").getByText("Running",{exact:true})).toBeVisible();
  await shot(page,"running-job");
  const mapResolved=panel(map).getByText("Resolved",{exact:true});
  const seenMap=mapResolved.waitFor({timeout:210000}).then(()=>Date.now());
  const seenDashboard=Promise.all([
    expect(metric(dashboard,"Upcoming handover risks")).toHaveText(/risks1$/,{timeout:210000}),
    expect(metric(dashboard,"Hidden GREEN risks")).toHaveText(/risks0$/,{timeout:210000}),
  ]).then(()=>Date.now());
  const settled=await finish(job,uploadStart);
  expect(settled.stage_results.EXTRACT.results.accepted.RESOLVED).toBe(1);
  expect(settled.stage_results.INDEX.results.newly_embedded).toBeGreaterThan(0);
  expect(settled.stage_results.PUBLISH.results.persistence[0].alerts_closed).toBeGreaterThan(0);
  report.resolution=settled;
  const published=Date.parse(settled.stage_results.PUBLISH.finished_at);
  report.dashboard_visible_after_publication_ms=(await seenDashboard)-published;
  report.map_visible_after_publication_ms=(await seenMap)-published;
  save();
  await expect(metric(dashboard,"Hidden GREEN risks")).toHaveText(/risks0$/);
  await expect(panel(map).getByRole("combobox",{name:/^Selected milestone/})).toHaveValue("VAR-07-M2");
  expect(await markerPosition()).toBe(position);
  await shot(page,"completed-job");
  await shot(dashboard,"dashboard-after");
  await shot(map,"updated-map");
  await page.reload();
  await expect(page.getByTestId("job-id")).toHaveText(job.job_id);
  await expect(page.getByTestId("job-id").locator("..").getByRole("status").getByText("Completed",{exact:true})).toBeVisible();
  expect((await get("/risks/"+originalAlert.risk_id)).data.state).toBe("CLOSED");
  const milestone=(await get("/milestones/VAR-07-M2")).data;
  expect(milestone.blockers.some(b=>b.state==="RESOLVED")).toBe(true);
  expect(milestone.revised_due_date).toBeNull();
  expect((await get("/milestones/VAR-07-M2",{review_date:"2026-11-23"})).data.blockers.some(b=>b.state==="OPEN")).toBe(true);
  await page.goto(isolated+riskPath+"&risk_id="+originalAlert.risk_id);
  await expect(page.getByText("Closed alert",{exact:true}).first()).toBeVisible();
  await expect(page.getByRole("link",{name:/VAR-07_inspection.pdf/}).first()).toBeVisible();
  await page.goto(await panel(map).getByRole("link",{name:"View project details"}).getAttribute("href").then(href=>isolated+href));
  await page.getByRole("button",{name:"Blocker history",exact:true}).click();
  await expect(page.getByText("Resolved",{exact:true}).first()).toBeVisible();

  await assistant.bringToFront();
  await expect(oldAnswer.view).toBeVisible();
  await expect(oldAnswer.view.getByText(/Earlier data revision/)).toBeVisible({timeout:45000});
  const history=await ask("Show the blocker history for VAR-07-M2.");
  expect(history.answer.answer_text).toContain("2026-11-24 RESOLVED");
  const updated=await ask("Find inspection passages about stored materials removal");
  const inspectionTrace=updated.answer.trace.find(item=>item.tool_name==="retrieve_inspection_evidence"||
    item.tool==="retrieve_inspection_evidence"||Number.isFinite(item.scope?.snapshot_refresh_ms));
  expect(inspectionTrace).toBeTruthy();
  expect(updated.answer.citations.some(c=>c.source.source_filename==="ramp-resolution.pdf"&&c.source.ordinal===1)).toBe(true);
  report.assistant={warm_visible_ms:updated.visible_ms,processing_ms:updated.answer.duration_ms,
    snapshot_refresh_ms:inspectionTrace.scope.snapshot_refresh_ms??null,trace:updated.answer.trace,revision:updated.revision};
  save();
  const citation=updated.view.getByRole("link",{name:/ramp-resolution.pdf/}).first();
  await citation.scrollIntoViewIfNeeded();
  await shot(assistant,"updated-assistant",false);
  await citation.click();
  await expect(assistant.getByText(/stored materials were removed from the ramp approach/i).first()).toBeVisible();
  await expect(assistant.locator("canvas").first()).toBeVisible();
  await shot(assistant,"updated-citation");

  const state=async()=>({sources:(await get("/sources")).data.total,summary:(await get("/dashboard/summary")).data,
    blockers:(await get("/blockers")).data.total,risks:(await get("/risks")).data.total});
  const afterResolution=await state(), recorded=counts();
  const duplicate=await sendPdf("ramp-resolution.pdf");
  expect(duplicate.data.job_id).toBe(job.job_id);
  expect(duplicate.warnings).toContain("IDENTICAL_JOB_REUSED");
  await expect(page.getByText(/Identical upload. The API returned the existing job/)).toBeVisible();
  expect(await state()).toEqual(afterResolution);
  expect(counts()).toEqual(recorded);
  report.duplicate={job_id:job.job_id,counts:recorded};
  await shot(page,"duplicate-upload");

  const openingStart=Date.now();
  const opened=await sendPdf("safety-gate.pdf");
  const opening=await finish(opened.data,openingStart);
  expect(opening.stage_results.EXTRACT.results.accepted.OPEN).toBe(1);
  expect(opening.stage_results.INDEX.results.newly_embedded).toBeGreaterThan(0);
  expect(opening.stage_results.RECONCILE.results.blockers_created).toBe(1);
  expect(opening.stage_results.PUBLISH.results.persistence[0].alerts_created).toBeGreaterThan(0);
  report.opening=opening;
  const newAlert=(await get("/risks")).data.items.find(r=>r.milestone_id==="VAR-07-M2"&&r.risk_id!==originalAlert.risk_id&&
    r.citations.some(c=>c.source_filename==="safety-gate.pdf"));
  expect(newAlert?.risk_id).toBeTruthy();
  expect(newAlert.state).toBe("ACTIVE");
  report.alerts={closed:originalAlert.risk_id,opened:newAlert.risk_id,newEvidence:newAlert.citations.find(c=>c.source_filename==="safety-gate.pdf")};
  save();
  await expect(metric(dashboard,"Upcoming handover risks")).toHaveText(/risks2$/,{timeout:45000});
  await expect(panel(map).getByText("Hidden handover risk",{exact:true})).toBeVisible({timeout:45000});
  expect(await markerPosition()).toBe(position);
  await page.goto(isolated+riskPath+"&risk_id="+newAlert.risk_id);
  await expect(page.getByRole("link",{name:/safety-gate.pdf/}).first()).toBeVisible();
  await shot(page,"new-alert");
  await page.getByRole("link",{name:/safety-gate.pdf/}).first().click();
  await expect(page.getByText(/A broken safety gate blocks the ramp handover/i).first()).toBeVisible();

  await assistant.goBack();
  await expect(question).toBeVisible();
  const gate=await ask("Find inspection passages about the broken safety gate");
  const refreshed=gate.answer.trace.find(item=>Number.isFinite(item.scope?.snapshot_refresh_ms));
  expect(refreshed).toBeTruthy();
  expect(gate.answer.citations.some(c=>c.source.source_filename==="safety-gate.pdf"&&c.source.ordinal===1)).toBe(true);
  report.assistant.refreshed={visible_ms:gate.visible_ms,snapshot_refresh_ms:refreshed.scope.snapshot_refresh_ms,revision:gate.revision};
  save();

  await page.goto(isolated+dataPath+"&tab=upload");
  await operator();
  await page.getByLabel("Choose CSV",{exact:true}).setInputFiles(join(runtime,"register-update.csv"));
  await page.getByRole("button",{name:"Review CSV upload"}).click();
  const registerStart=Date.now(), registerEvent=response(page,"/imports/register");
  await page.getByRole("button",{name:"Submit register"}).click();
  const register=await registerEvent;
  expect(register.status()).toBe(202);
  report.register_accept_ms=Date.now()-registerStart;
  report.register=await finish((await register.json()).data,registerStart);
  const registerDoc=report.register.stage_results.IMPORT.results.documents[0];
  const place=(await get("/documents/"+registerDoc+"/evidence")).data.items[0];
  const row=(await get("/evidence/"+place.evidence_id)).data;
  expect(row.fields.spent_lakh).toBe("80");
  expect((await get("/dashboard/summary")).data.financial_totals.spent_rupees).toBe(before.data.financial_totals.spent_rupees+100000);

  await page.goto(isolated+dataPath+"&tab=upload");
  await operator();
  await page.getByLabel("Choose PDFs",{exact:true}).setInputFiles({name:"malformed.pdf",mimeType:"application/pdf",buffer:Buffer.from("%PDF-broken")});
  await page.getByRole("button",{name:"Review PDF upload"}).click();
  const invalid=response(page,"/imports/inspections");
  await page.getByRole("button",{name:"Submit inspections"}).click();
  expect((await invalid).status()).toBe(422);
  await expect(page.locator(".data-feedback")).toBeVisible();
  report.invalid_source=(await (await invalid).json()).error.code;
  await choose("image-only.pdf");
  await page.getByRole("button",{name:"Review PDF upload"}).click();
  const scanned=response(page,"/imports/inspections");
  await page.getByRole("button",{name:"Submit inspections"}).click();
  expect((await scanned).status()).toBe(422);
  expect((await (await scanned).json()).error.code).toBe("UNSUPPORTED_PAGE");
  await expect(page.getByText(/Scanned pages require OCR outside this workspace/)).toBeVisible();
  report.scanned_source="UNSUPPORTED_PAGE";
  expect(outside.flat()).toEqual([]);
  report.final=await state();
  report.final_counts=counts();
  save();
  console.log("PHASE19_LIVE",JSON.stringify({resolution_accept_ms:report.resolution_accept_ms,
    dashboard_visible_ms:report.dashboard_visible_after_publication_ms,map_visible_ms:report.map_visible_after_publication_ms,
    assistant:report.assistant,alerts:report.alerts}));

  async function sendPdf(name) {
    await page.goto(isolated+dataPath+"&tab=upload");
    await operator();
    await choose(name);
    await page.getByRole("button",{name:"Review PDF upload",exact:true}).click();
    const accepted=response(page,"/imports/inspections");
    await page.getByRole("button",{name:"Submit inspections",exact:true}).click();
    const result=await accepted;
    expect(result.status()).toBe(202);
    return result.json();
  }

  async function finish(job,start) {
    const completed=page.getByTestId("job-id").locator("..").getByRole("status").getByText("Completed",{exact:true});
    await expect(completed).toBeVisible({timeout:210000});
    const result=(await get("/jobs/"+job.job_id)).data;
    expect(running).not.toContain(result.status);
    const timing={visible_ms:Date.now()-start,duration_ms:Date.parse(result.completed_at)-Date.parse(result.started_at)};
    console.log("PHASE19_JOB",job.job_type,job.job_id,JSON.stringify(result.stage_results),JSON.stringify(timing));
    return {...result,timing};
  }
});
