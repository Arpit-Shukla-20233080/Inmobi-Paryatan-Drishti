import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";
import {execFileSync} from "node:child_process";

const root=process.env.JURY_RUNTIME, api=process.env.JURY_API, date="2026-11-24";
test.skip(!root||!api,"Select a disposable jury runtime");
const py=path.resolve("../backend/.venv/Scripts/python.exe");
function credentials(){return JSON.parse(readFileSync(path.join(root,"credentials.json"),"utf8"));}
async function login(page,role) {
  expect(new URL(page.url()).hostname).toBe("127.0.0.1");
  await page.getByLabel("Session credential").fill(credentials()[role]);
  await page.getByRole("button",{name:"Open workspace"}).click();
}
async function ask(page,question) {
  await page.getByLabel("Assistant question").fill(question);
  const reply=page.waitForResponse(r=>r.url().includes("/officer/assistant?"),{timeout:120000});
  await page.getByRole("button",{name:"Send question"}).click();
  const response=await reply;
  expect(response.status()).toBe(200);
  const data=await response.json();
  await expect(page.getByRole("region",{name:"Assistant answer"}).last()).toContainText(data.message);
  return data;
}
test("state officer follows a serious finding through cited evidence and the frozen audit PDF",async({page,request})=>{
  test.setTimeout(420000);
  await page.goto("/");
  await login(page,"state");
  await expect(page.getByRole("heading",{name:"UP · state"})).toBeVisible({timeout:60000});
  const get=async(route,role="state")=>request.get(api+"/api/v1/officer/"+route+"?review_date="+date,
    {headers:{Authorization:"Bearer "+credentials()[role]}});
  const places=await (await get("projects")).json(), project=places.find(p=>p.project==="SYN-P0006");
  for(const name of [project.district,project.city,project.project]) await page.getByRole("link",{name,exact:true}).click();
  await page.getByRole("link",{name:/Case .*Structural QA.*review/i}).first().click();
  const caseId=Number(new URL(page.url()).pathname.split("/").pop());
  const first=await ask(page,"What’s actually wrong here?");
  expect(first.milestone).toBe("SYN-P0006-M02");
  expect(first.sources.some(r=>r.source_type==="PDF_PAGE")).toBe(true);
  if(process.env.JURY_OFFLINE==="1") expect(first.inference.error_code).toBeTruthy();
  else expect(first.inference.method).toBe("local_intent");
  await page.getByRole("link",{name:"Open conversation"}).click();
  await expect(page.getByRole("heading",{name:"What’s actually wrong here?"})).toBeVisible();
  for(const [question,topic] of [["Why does the deadline matter?","impact"],["What should I do first?","steps"],
      ["Who can authorize that?","authority"],["Has this happened before?","precedent"]]){
    expect((await ask(page,question)).topic).toBe(topic);
  }
  const finance=await ask(page,"How much has this project spent?");
  for (const source of [first.sources.find(r=>r.source_type==="PDF_PAGE"),finance.sources.find(r=>r.source_type==="CSV_ROW")]){
    const turn=page.getByRole("region",{name:"Assistant answer"}).nth(source.source_type==="PDF_PAGE"?0:5);
    await turn.locator("summary").filter({hasText:/^Evidence/}).click();
    await turn.locator('a[href*="/evidence/'+source.evidence_id+'?"]').click();
    await expect(page.getByRole("heading",{name:source.filename,exact:true})).toBeVisible();
    if(source.source_type==="PDF_PAGE"){
      await page.getByRole("button",{name:"Open original inspection page"}).click();
      await expect(page.getByRole("region",{name:"Inspection PDF viewer"}).locator("canvas")).toBeVisible();
    }
    await page.getByRole("link",{name:"Return to investigation"}).click();
    await expect(page.getByRole("region",{name:"Assistant answer"})).toHaveCount(6);
  }
  await page.getByRole("button",{name:"Generate audit report"}).click();
  await expect(page.getByRole("heading",{name:"Weekly Project Review Brief"})).toBeVisible();
  expect(await page.locator("#officer-content").innerText()).toContain("state officer · UP");
  await page.getByRole("button",{name:"Preview PDF"}).click();
  await expect(page.getByRole("region",{name:"Audit report PDF viewer"}).locator("canvas")).toBeVisible();
  await page.getByRole("button",{name:"Approve this revision"}).click();
  const download=page.waitForEvent("download");
  await page.getByRole("button",{name:"Download approved PDF"}).click();
  const file=await (await download).path();
  const pdf=execFileSync(py,["-c","from pypdf import PdfReader;import sys;print(PdfReader(sys.argv[1]).pages[0].extract_text().encode('ascii','replace').decode())",file],{encoding:"utf8"});
  expect(pdf).toContain("Case "+caseId);
  expect(pdf).toContain("State officer");
  const revision=new URL(page.url()).pathname;
  await page.getByRole("link",{name:"Reports",exact:true}).click();
  await page.locator('a[href^="'+revision+'?"]').click();
  await expect(page.getByRole("button",{name:"Download approved PDF"})).toBeVisible();
  const denied=await get("evidence/"+first.sources.find(r=>r.source_type==="PDF_PAGE").evidence_id,"project");
  expect(denied.status()).toBe(403);
  await page.getByRole("button",{name:"Switch identity"}).click();
  await login(page,"project");
  await page.getByRole("link",{name:"AI Assistant",exact:true}).click();
  await expect(page.getByRole("region",{name:"Assistant answer"})).toHaveCount(0);
  console.log("Case",caseId,"source IDs",first.sources.map(s=>s.evidence_id),"model",first.inference,"PDF",revision);
});

test("operator inspection publishes one routed case event and outbox notification",async({page,request})=>{
  test.setTimeout(300000);
  await page.goto("/"); await login(page,"project");
  const headers={Authorization:"Bearer "+credentials().project};
  const apiGet=async(route)=>(await request.get(api+"/api/v1/officer/"+route+"?review_date="+date,{headers})).json();
  await page.getByRole("link",{name:"Operator uploads"}).click();
  await page.getByLabel("Local operator token").fill(readFileSync(path.join(root,"operator-token.txt"),"utf8").trim());
  await page.getByLabel("Inspection PDF").setInputFiles(path.join(root,"jury-utility-inspection.pdf"));
  const send=()=>page.getByRole("button",{name:"Confirm and upload inspection"}).click();
  await send();
  const publication=page.getByText("PUBLISH · COMPLETED",{exact:true});
  await expect(publication).toBeVisible({timeout:230000});
  const job=new URL(page.url()).searchParams.get("job");
  const fileLink=page.locator('a[href*="/officer/evidence/"]').first();
  const eid=Number((await fileLink.getAttribute("href")).match(/evidence\/(\d+)/)[1]);
  const find=async()=>(await apiGet("inbox")).filter(e=>e.facts.inputs?.evidence?.some(r=>r.evidence_id===eid));
  const events=await find();
  expect(events).toHaveLength(1);const event=events[0];
  expect(event.recipient).toBe("demo-project");expect(event.state).toBe("REVIEW");
  const deliveries=async()=>(await apiGet("delivery")).recent.filter(r=>r.event_id===event.event_id);
  expect(await deliveries()).toHaveLength(1);
  const accepted=page.waitForResponse(r=>r.url().includes("imports/inspections")&&r.request().method()==="POST");
  await send();expect((await (await accepted).json()).data.job_id).toBe(job);
  await expect(page.getByText(/Identical upload/)).toBeVisible();
  expect((await find()).map(e=>e.event_id)).toEqual([event.event_id]);
  expect(await deliveries()).toHaveLength(1);
  await page.getByRole("link",{name:"Open assigned inbox"}).click();
  await page.getByRole("link",{name:new RegExp("^Case "+event.case_id+" ·")}).click();
  await expect(page.getByText("Event "+event.event_id+" · PENDING (0 attempts)")).toBeVisible();
  await page.locator('a[href*="/evidence/'+eid+'?"]').first().click();
  await expect(page.locator("blockquote")).toContainText("east access gate");
  await page.getByRole("link",{name:"Return to investigation"}).click();
  execFileSync(py,["../scripts/jury_workspace.py",root,"--deliver-with-mock"],{stdio:"pipe"});
  await expect(page.getByText("Event "+event.event_id+" · SENT (1 attempts)")).toBeVisible({timeout:35000});
  console.log("Job",job,"case",event.case_id,"event",event.event_id,"page evidence",eid,"transport mock",await deliveries());
});



test("switching identity discards an in-flight scoped answer (controlled delayed transport)",async({page})=>{
  await page.goto("/officer/audits/project/SYN-P0006?review_date="+date);
  await login(page,"state");
  let release;
  const wait=new Promise(resolve=>{release=resolve;});
  await page.route("**/officer/assistant?**",async route=>{
    await wait;
    await route.fulfill({json:{topic:"finding",message:"Delayed state-only answer",inference:{method:"dated_lookup"}}}).catch(()=>{});
  });
  await page.getByLabel("Assistant question").fill("What is the issue?");
  const sent=page.waitForRequest(r=>r.url().includes("/officer/assistant?")&&r.method()==="POST");
  await page.getByRole("button",{name:"Send question"}).click(); await sent;
  await expect(page.getByText("Checking the local model and dated records…")).toBeVisible();
  await page.getByRole("button",{name:"Switch identity"}).click();
  await login(page,"project");
  await page.getByRole("link",{name:"AI Assistant",exact:true}).click();
  release();
  await expect(page.getByLabel("Assistant question")).toBeVisible();
  await expect(page.getByText("What is the issue?",{exact:true})).toHaveCount(0);
  await expect(page.getByText("Delayed state-only answer")).toHaveCount(0);
});


test("persisted upload survives restart, replay and two dated evaluations",async({page,request})=>{
  const job=process.env.JURY_RECOVER_JOB;
  test.skip(!job,"Run after restarting the API with the published job on the same disposable workspace");
  test.setTimeout(100000);
  const uri="/officer/uploads?review_date="+date+"&job="+job;
  await page.goto(uri);await login(page,"project");
  const token=readFileSync(path.join(root,"operator-token.txt"),"utf8").trim();
  await page.getByLabel("Local operator token").fill(token);
  await page.getByRole("button",{name:"Open saved job"}).click();
  await expect(page.getByText("PUBLISH · COMPLETED",{exact:true})).toBeVisible();
  await expect(page.getByText("INDEX · COMPLETED",{exact:true})).toBeVisible();
  const url=api+"/api/v1/officer/";
  const headers={Authorization:"Bearer "+credentials().project};
  async function recorded(){
    const events=await (await request.get(url+"inbox?review_date="+date,{headers})).json();
    const matching=events.filter(e=>e.actor==="job/"+job);
    expect(matching).toHaveLength(1);
    const e=matching[0];
    const outbox=await (await request.get(url+"delivery",{headers})).json();
    expect(outbox.transport).toBe("TEST_MOCK");
    const alerts=outbox.recent.filter(r=>r.event_id===e.event_id);
    expect(alerts).toHaveLength(1);
    expect(alerts[0]).toMatchObject({status:"SENT",attempts:1});
    return [e.case_id,e.event_id,alerts[0].id];
  }
  const before=await recorded();
  await page.getByLabel("Inspection PDF").setInputFiles(path.join(root,"jury-utility-inspection.pdf"));
  await page.getByRole("button",{name:"Confirm and upload inspection"}).click();
  await expect(page.getByText(/Identical upload/)).toBeVisible();
  expect(new URL(page.url()).searchParams.get("job")).toBe(job);
  const env={...process.env,STORAGE_ROOT:root,DATABASE_URL:"sqlite:///"+path.join(root,"demo.sqlite").replaceAll("\\","/"),
    OFFICER_MODE:"true",TELEGRAM_DELIVERY_ENABLED:"true",TELEGRAM_TRANSPORT_MOCK:"true"};
  for(let i=0;i<2;i++) execFileSync(py,["../scripts/officer_operations.py","tick","--date",date],{env,stdio:"pipe"});
  expect(await recorded()).toEqual(before);
  console.log("Restart and repeated evaluation retained case / event / delivery",before);
});
