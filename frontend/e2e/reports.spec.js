import {expect,test} from "@playwright/test";
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {createHash} from "node:crypto";

const folder=process.env.PLAYWRIGHT_PHASE20_RUNTIME;
const offline=process.env.PLAYWRIGHT_PHASE20_OFFLINE;
const livePort=Number(process.env.PLAYWRIGHT_REPORT_PORT||5181);
const liveApiPort=Number(process.env.PLAYWRIGHT_REPORT_API_PORT||8011);
const artifacts=join(process.env.PLAYWRIGHT_ARTIFACT_DIR||"../storage/benchmarks","phase20-");
const date="2026-11-24";
const q="?review_date="+date+"&risk_window_days=14";
const heading=(page,name)=>page.getByRole("heading",{name,exact:true});
const reports=(port)=>"http://127.0.0.1:"+port+"/reports";
const hash=bytes=>createHash("sha256").update(bytes).digest("hex");
const routeFor=record=>"/reports/"+record.report_id+"/revisions/"+record.revision_id;
const saved=(record)=>q+"&report="+record.report_id+"&revision="+record.revision_id;

async function shot(page,name,fullPage=true) {
  await page.mouse.move(1,1);
  await page.screenshot({path:artifacts+name+".png",fullPage,animations:"disabled"});
}

async function guard(page,frontend,backend) {
  const blocked=[];
  await page.route("**/*",route=>{
    const url=new URL(route.request().url());
    if(url.hostname==="me.kis.v2.scr.kaspersky-labs.com") return route.fulfill({contentType:"application/javascript",body:""});
    if(url.hostname!=="127.0.0.1"||![frontend,backend].includes(Number(url.port))) {
      blocked.push(url.origin);
      return route.abort();
    }
    return route.continue();
  });
  return blocked;
}

function postResponse(page,path) {
  return page.waitForResponse(r=>new URL(r.url()).pathname===("/api/v1"+path)&&r.request().method()==="POST",{timeout:260000});
}

async function submit(page,path,button,code) {
  const start=Date.now(),request=postResponse(page,path);
  await page.getByRole("button",{name:button,exact:true}).click();
  const response=await request;
  const payload=await response.json();
  expect(response.status(),JSON.stringify(payload).slice(0,600)).toBe(code);
  return {data:payload.data,ms:Date.now()-start};
}

async function generate(page,url,token) {
  await page.goto(url+q+"&tab=create");
  await expect(heading(page,"Create weekly review brief")).toBeVisible();
  await page.getByLabel("Local operator token",{exact:true}).fill(token);
  return submit(page,"/reports","Generate draft",201);
}

function portfolio(row) {
  const facts=row.snapshot.facts;
  expect(facts.project_ids).toHaveLength(12);
  expect([facts.milestones,facts.upcoming,facts.hidden_green,facts.insufficient,facts.extraction_candidates]).toEqual([21,2,1,5,6]);
  expect(facts.totals).toMatchObject({approved_rupees:83200000,spent_rupees:58700000,
    remaining_rupees:24500000,utilization_pct:"70.55"});
  const ramp=facts.findings.find(item=>item.milestone_id==="VAR-07-M2");
  expect(ramp).toMatchObject({register_status:"GREEN",register_date:"2026-11-20",inspection_date:"2026-11-23",
    planned_date:"2026-11-30",revised_date:null,days_remaining:6,owner_role:"division engineer"});
  expect(facts.findings.find(item=>item.milestone_id==="VAR-05-M1")).toMatchObject({
    register_status:"AMBER",deadline:"2026-12-08",days_remaining:14,owner_role:"division engineer"});
  const refs=facts.sources.filter(item=>ramp.refs.includes(item.number));
  expect(refs.some(item=>item.filename==="register.csv"&&item.ordinal===7&&item.roles.includes("RESPONSIBLE_OWNER"))).toBe(true);
  expect(refs.some(item=>item.filename==="VAR-07_inspection.pdf"&&item.ordinal===2&&
    item.quotation?.startsWith("Stored materials block the ramp approach."))).toBe(true);
  const financial=facts.finances.find(item=>item.project_id==="BUN-01");
  expect(financial).toMatchObject({overrun_rupees:300000,utilization_pct:"105.00",owner_role:"division engineer"});
  expect(financial.progress.some(item=>item.scope==="MILESTONE"&&String(item.percent)==="25")).toBe(true);
}

async function deliberateApproval(page,row,screenshot) {
  await page.getByRole("button",{name:"Review and approve",exact:true}).click();
  const dialog=page.getByRole("dialog",{name:"Approve exact revision "+row.version});
  const confirm=dialog.getByRole("button",{name:"Approve revision"});
  await expect(confirm).toBeDisabled();
  await dialog.getByLabel("Self-declared approver",{exact:true}).fill("Demonstration reviewing officer");
  await expect(confirm).toBeDisabled();
  await dialog.getByRole("checkbox").check();
  if(screenshot) await shot(page,screenshot,false);
  const approved=await submit(page,routeFor(row)+"/approve","Approve revision",200);
  expect(approved.data.approver_label).toBe("Demonstration reviewing officer");
  expect(approved.data.approved_at).toBeTruthy();
  expect(approved.data.pdf_available).toBe(false);
  await expect(page.getByText(/Approved by Demonstration reviewing officer/)).toBeVisible();
  return approved;
}

test("Reports route loads with the original runtime kept read-only",async({page})=>{
  await page.goto("/reports");
  await expect(heading(page,"Reports")).toBeVisible();
  await expect(heading(page,"Report history")).toBeVisible();
  await expect(page.getByText("No review briefs yet")).toBeVisible();
});

if(offline) test("original portfolio PDF, exact citations and deliberate approval work with Ollama unreachable",async({page,request})=>{
  test.setTimeout(125000);
  const url=reports(5180),api="http://127.0.0.1:8010/api/v1";
  const token=JSON.parse(readFileSync(join(offline,"operator.json"),"utf8")).token;
  const blocked=await guard(page,5180,8010);
  await page.setViewportSize({width:1440,height:1000});
  expect((await (await request.get(api+"/system/status")).json()).ollama_connected).toBe(false);
  // History needs a saved revision even when this test starts on a fresh disposable clone.
  const historySeed=await request.post(api+"/reports",{headers:{"X-Operator-Token":token},
    data:{scope:{kind:"PROJECT",project_ids:["BUN-01"]}}});
  expect(historySeed.status()).toBe(201);
  const start=Date.now();
  await page.goto(url);
  await expect(heading(page,"Report history")).toBeVisible();
  await expect(page.getByRole("table",{name:"Saved review briefs"})).toBeVisible();
  const loadMs=Date.now()-start;
  await shot(page,"report-history");
  await page.getByRole("link",{name:"Create review brief",exact:true}).click();
  await expect(page.getByLabel("Report scope",{exact:true})).toHaveValue("PORTFOLIO");
  await page.getByLabel("Local operator token",{exact:true}).fill(token);
  await shot(page,"scope-configuration");
  const created=await submit(page,"/reports","Generate draft",201);
  const initial=created.data;
  portfolio(initial);
  await expect(heading(page,"Weekly Project Review Brief")).toBeVisible();
  await expect(page.getByRole("article",{name:"VAR-07-M2 finding"})).toBeVisible();
  await shot(page,"generated-draft");
  expect((await request.get(api+routeFor(initial)+"/pdf")).status()).toBe(409);
  const action=page.getByRole("group",{name:"VAR-07-M2"}).getByRole("checkbox").first();
  await action.uncheck();
  await page.getByLabel("Unverified officer commentary").fill("Request a written update for the next review.");
  await expect(page.getByRole("button",{name:"Review and approve"})).toBeDisabled();
  await action.scrollIntoViewIfNeeded();
  await shot(page,"action-review",false);
  const finding=page.getByRole("article",{name:"VAR-07-M2 finding"});
  await finding.getByRole("link",{name:/register.csv row 7/}).click();
  await expect(page.getByText("Original CSV data row 7",{exact:true})).toBeVisible();
  await page.getByRole("link",{name:"Return to report revision"}).click();
  await expect(action).not.toBeChecked();
  await finding.getByRole("link",{name:/VAR-07_inspection.pdf page 2/}).click();
  await expect(page.getByRole("img",{name:"Original PDF page 2"})).toBeVisible();
  await expect(page.locator("blockquote.invest-quote")).toContainText("Stored materials block the ramp approach.");
  await shot(page,"report-original-evidence");
  await page.getByRole("link",{name:"Return to report revision"}).click();
  const revised=await submit(page,routeFor(initial)+"/revise","Save action review as new draft",201);
  expect(revised.data.version).toBe(initial.version+1);
  expect(revised.data.snapshot.selected_actions).toHaveLength(initial.snapshot.selected_actions.length-1);
  await expect(page).toHaveURL(new RegExp("[?&]revision="+revised.data.revision_id+"(?:&|$)"));
  await expect(page.getByText(/Portfolio .*Revision 2$/)).toBeVisible();
  const draftResponse=await request.get(api+routeFor(revised.data)+"/preview");
  expect(draftResponse.headers()["content-type"]).toContain("application/pdf");
  writeFileSync(artifacts+"draft.pdf",await draftResponse.body());
  const previewDraft=page.getByRole("button",{name:"Preview draft PDF",exact:true});
  await expect(previewDraft).toHaveCount(1);
  await previewDraft.click();
  await expect(page.getByRole("img",{name:"Review brief PDF page 1"})).toBeVisible();
  await page.getByRole("button",{name:"Close dialog"}).click();
  const approved=await deliberateApproval(page,revised.data,"approval-confirmation");
  const produced=await submit(page,routeFor(revised.data)+"/pdf","Generate approved PDF",200);
  expect(produced.data.pages).toBe(1);
  await page.getByRole("button",{name:"Preview approved PDF"}).click();
  await expect(page.getByRole("img",{name:"Review brief PDF page 1"})).toBeVisible();
  await shot(page,"approved-pdf-preview",false);
  await page.getByRole("button",{name:"Close dialog"}).click();
  await shot(page,"approved-report");
  const downloadStart=Date.now(),waitDownload=page.waitForEvent("download");
  await page.getByRole("button",{name:"Download approved PDF"}).click();
  const download=await waitDownload;
  await download.saveAs(artifacts+"approved-portfolio.pdf");
  const downloadMs=Date.now()-downloadStart;
  const bytes=readFileSync(artifacts+"approved-portfolio.pdf");
  expect(hash(bytes)).toBe(produced.data.sha256);
  expect(bytes.length).toBe(produced.data.bytes);
  const history=page.getByRole("table",{name:"Saved revisions"});
  await history.scrollIntoViewIfNeeded();
  await shot(page,"revision-history",false);
  await history.getByRole("link",{name:new RegExp("revision "+initial.version+"$")}).click();
  await expect(page.getByText(/This earlier revision retains/)).toBeVisible();
  expect(blocked).toEqual([]);
  const metrics={workspace_ms:loadMs,draft_ms:created.ms,validation_ms:initial.snapshot.validation_ms,
    approval_ms:approved.ms,render_ms:produced.data.render_ms,download_ms:downloadMs,bytes:bytes.length,pages:produced.data.pages,
    digest:produced.data.sha256,report_id:approved.data.report_id,revision:approved.data.version};
  writeFileSync(artifacts+"offline-results.json",JSON.stringify(metrics,null,2));
  console.log("PHASE20_OFFLINE",JSON.stringify(metrics));
});

if(offline) for(const [name,width,height] of [["tablet",820,1180],["mobile",390,844]]) {
  test("Reports "+name+" scope and layout",async({page})=>{
    await guard(page,5180,8010);
    await page.setViewportSize({width,height});
    await page.goto(reports(5180)+q+"&tab=create");
    await page.getByLabel("Report scope",{exact:true}).selectOption("DISTRICT");
    await expect(page.getByRole("option",{name:"Varanasi",exact:true})).toHaveCount(1);
    await page.getByLabel("District",{exact:true}).selectOption("Varanasi");
    expect(await page.evaluate(()=>globalThis.document.documentElement.scrollWidth)).toBe(width);
    await shot(page,name);
  });
}

if(offline) test("project, district and focused risk navigation create scoped reports",async({page})=>{
  const token=JSON.parse(readFileSync(join(offline,"operator.json"),"utf8")).token;
  await guard(page,5180,8010);
  const origin="http://127.0.0.1:5180";
  await page.goto(origin+"/projects/VAR-07"+q);
  await page.getByRole("link",{name:"Create project brief"}).click();
  await expect(page.getByLabel("Project",{exact:true})).toHaveValue("VAR-07");
  await page.getByLabel("Local operator token",{exact:true}).fill(token);
  const project=(await submit(page,"/reports","Generate draft",201)).data;
  expect(project.snapshot.facts.project_ids).toEqual(["VAR-07"]);
  await page.goto(origin+"/risks"+q+"&risk_id=7");
  await page.getByRole("link",{name:"Create focused brief"}).click();
  await expect(page.getByLabel("Report scope",{exact:true})).toHaveValue("PRIORITIES");
  await page.getByLabel("Local operator token",{exact:true}).fill(token);
  const focus=(await submit(page,"/reports","Generate draft",201)).data;
  expect(focus.snapshot.facts.findings.map(item=>item.milestone_id)).toEqual(["VAR-07-M2"]);
  await page.goto(origin+"/reports"+q+"&tab=create");
  await page.getByLabel("Report scope",{exact:true}).selectOption("DISTRICT");
  await page.getByLabel("District",{exact:true}).selectOption("Varanasi");
  await page.getByLabel("Local operator token",{exact:true}).fill(token);
  const district=(await submit(page,"/reports","Generate draft",201)).data.snapshot.facts;
  expect(district.project_ids).toHaveLength(7);
  expect(district.totals.approved_rupees).not.toBe(83200000);
});

if(folder) test("a live inspection publication blocks stale approval and preserves the approved original PDF",async({page,request})=>{
  test.setTimeout(440000);
  const blocked=await guard(page,livePort,liveApiPort);
  const origin="http://127.0.0.1:"+livePort,url=reports(livePort),api="http://127.0.0.1:"+liveApiPort+"/api/v1";
  const token=JSON.parse(readFileSync(join(folder,"operator.json"),"utf8")).token;
  const headers={"X-Operator-Token":token};
  await page.setViewportSize({width:1440,height:1000});
  const initial=(await generate(page,url,token)).data;
  portfolio(initial);
  const approved=(await deliberateApproval(page,initial)).data;
  const rendered=await submit(page,routeFor(approved)+"/pdf","Generate approved PDF",200);
  const original=await (await request.get(api+routeFor(approved)+"/pdf")).body();
  expect(hash(original)).toBe(rendered.data.sha256);
  const pending=(await submit(page,routeFor(approved)+"/refresh","Create new draft revision",201)).data;
  expect(pending.snapshot.facts.upcoming).toBe(2);
  await page.goto(origin+"/data"+q+"&tab=upload");
  await page.getByLabel("Local operator token",{exact:true}).fill(token);
  await page.getByLabel("Choose PDFs",{exact:true}).setInputFiles(join(folder,"ramp-clearance.pdf"));
  await page.getByRole("button",{name:"Review PDF upload",exact:true}).click();
  const accepted=await submit(page,"/imports/inspections","Submit inspections",202);
  await expect(page.getByTestId("job-id").locator("..").getByRole("status").getByText("Completed",{exact:true})).toBeVisible({timeout:250000});
  const job=(await (await request.get(api+"/jobs/"+accepted.data.job_id)).json()).data;
  expect(job.stage_results.EXTRACT.results.accepted.RESOLVED).toBe(1);
  expect(job.stage_results.INDEX.results.newly_embedded).toBeGreaterThan(0);
  expect(job.stage_results.PUBLISH.results.persistence[0].alerts_closed).toBe(1);
  await page.goto(url+saved(pending));
  await expect(page.getByText(/Monitoring changed or is incomplete/)).toBeVisible();
  await expect(page.getByRole("button",{name:"Review and approve"})).toBeDisabled();
  await shot(page,"stale-draft");
  const rejected=await request.post(api+routeFor(pending)+"/approve",{headers,data:{
    expected_sha256:pending.sha256,confirmed:true,approver_label:"Blocked attempt",
  }});
  expect(rejected.status()).toBe(409);
  expect((await rejected.json()).error.code).toBe("REPORT_DRAFT_STALE");
  await page.getByLabel("Local operator token",{exact:true}).fill(token);
  const refreshed=(await submit(page,routeFor(pending)+"/refresh","Refresh draft",201)).data;
  expect([refreshed.snapshot.facts.upcoming,refreshed.snapshot.facts.hidden_green]).toEqual([1,0]);
  const resolutions=refreshed.snapshot.facts.resolutions;
  const ramp=resolutions.find(item=>item.milestone_id==="VAR-07-M2");
  expect(ramp.date).toBe(date);
  const exact=refreshed.snapshot.facts.sources.find(item=>ramp.refs.includes(item.number)&&item.filename==="ramp-clearance.pdf");
  expect(exact.ordinal).toBe(1);
  await expect(page.getByRole("button",{name:"Review and approve"})).toBeEnabled();
  await page.getByText(/Verified blocker resolutions/).click();
  await page.getByRole("link",{name:/ramp-clearance.pdf page 1/}).click();
  await expect(page.getByRole("img",{name:"Original PDF page 1"})).toBeVisible();
  const older=(await (await request.get(api+routeFor(pending))).json()).data;
  expect(older.superseded).toBe(true);
  expect(older.snapshot.facts.upcoming).toBe(2);
  const preserved=(await (await request.get(api+routeFor(approved))).json()).data;
  expect(preserved.sha256).toBe(approved.sha256);
  expect(preserved.snapshot).toEqual(approved.snapshot);
  expect(await (await request.get(api+routeFor(approved)+"/pdf")).body()).toEqual(original);
  expect(blocked).toEqual([]);
  const info={approved_digest:rendered.data.sha256,stale_code:"REPORT_DRAFT_STALE",job_id:job.job_id,
    publication:job.stage_results.PUBLISH.finished_at,resolution_evidence:exact.evidence_id,
    before:pending.snapshot.facts.upcoming,after:refreshed.snapshot.facts.upcoming,
    old_revision:pending.version,refreshed_revision:refreshed.version};
  writeFileSync(artifacts+"live-results.json",JSON.stringify(info,null,2));
  console.log("PHASE20_LIVE",JSON.stringify(info));
});
