import {expect as baseExpect,test} from "@playwright/test";

const expect=baseExpect.configure({timeout:18000});
const root="../storage/benchmarks/phase18-";
const baseline="2026-11-24";
const isolated=process.env.PLAYWRIGHT_AI_OFFLINE_API||"http://127.0.0.1:8001";
const evidenceName="Original evidence";
const conversation=page=>page.getByRole("region",{name:"Conversation",exact:true});
const replies=page=>conversation(page).getByRole("article",{name:"Assistant answer"});
const question=page=>page.getByRole("textbox",{name:/Ask about/});
const ready=page=>page.getByRole("region",{name:"Assistant readiness"});
test.describe.configure({timeout:440000});

async function offline(page) {
  const outside=[], requests=[];
  page.on("request",request=>{requests.push({url:request.url(),method:request.method()});});
  await page.route("**/*",route=>{
    const url=new URL(route.request().url());
    if(url.hostname==="me.kis.v2.scr.kaspersky-labs.com") return route.fulfill({contentType:"application/javascript",body:""});
    if(!["127.0.0.1","localhost"].includes(url.hostname)||[11434,11435,11439].includes(Number(url.port))){
      outside.push(url.origin);return route.abort();
    }
    return route.continue();
  });
  return {outside,requests};
}

async function isolatedBackend(page) {
  await page.route("**/api/v1/**",async route=>{
    const requested=new URL(route.request().url());
    const response=await route.fetch({url:new URL(requested.pathname+requested.search,isolated).href});
    return route.fulfill({response});
  });
}

async function shot(page,name,fullPage=true) {
  await page.mouse.move(2,2);
  if(fullPage) await page.evaluate(()=>globalThis.scrollTo({top:0,behavior:"instant"}));
  await page.screenshot({path:root+name+".png",fullPage,animations:"disabled"});
}

const print=(label,value)=>console.log("PHASE18_TIMING",label,value);
function askResponse(page) {
  return page.waitForResponse(response=>response.url().includes("/api/v1/assistant/ask")&&response.request().method()==="POST",{timeout:195000});
}

async function send(page,text) {
  await question(page).fill(text);
  await page.getByRole("button",{name:"Send",exact:true}).click();
}

async function result(page,text,label,loading=false) {
  const count=await replies(page).count();
  const request=askResponse(page);
  const started=Date.now();
  await send(page,text);
  if(loading) {await expect(page.getByText(/Retrieving and validating project evidence/)).toBeVisible();await shot(page,"loading");}
  const response=await request;
  expect(response.ok()).toBe(true);
  const envelope=await response.json();
  const delivered=Date.now();
  const answer=envelope.data;
  const reply=replies(page).nth(count);
  await expect(reply).toBeVisible({timeout:25000});
  expect(answer.validation.request_id).toBe(envelope.request_id);
  expect(answer.validation.validation_policy_version).toBe("local-evidence/1");
  if(label) {
    print(label+"_e2e_ms",Date.now()-started);
    print(label+"_backend_ms",answer.duration_ms);
    print(label+"_ui_visibility_wait_ms",Date.now()-delivered);
  }
  return {answer,reply,response};
}

test("live structured portfolio finance, inclusive handovers and responsible uncertainty",async({page})=>{
  const audit=await offline(page);
  await page.setViewportSize({width:1440,height:1040});
  const from=Date.now();
  await page.goto("/assistant");
  await expect(question(page)).toBeVisible();
  print("page_ms",Date.now()-from);
  await expect(page.getByText("Investigate the applicable records")).toBeVisible();
  await shot(page,"initial");
  const finance=await result(page,"How much has been spent across all projects?","structured");
  expect(finance.answer.model_call_count).toBe(0);
  expect(finance.answer.validation.validation_status).toBe("PASSED");
  for(const figure of ["₹8.32 crore","₹5.87 crore","₹2.45 crore","70.55%"]) await expect(finance.reply.getByText(figure,{exact:true})).toBeVisible();
  await shot(page,"portfolio-finance");
  const handovers=await result(page,"Which handovers are at risk in the next 14 days?");
  expect(handovers.answer.answer_text).toMatch(/VAR-07-M2.*6 days/);
  expect(handovers.answer.answer_text).toMatch(/VAR-05-M1.*14 days/);
  expect(handovers.answer.answer_text).not.toContain("BUN-01");
  const coverage=await result(page,"Show the portfolio overview and insufficient evidence.");
  expect(coverage.answer.answer_text).toContain("14 milestones with no confirmed risk");
  expect(coverage.answer.answer_text).toContain("5 milestones with insufficient evidence");
  expect(audit.outside).toEqual([]);
});

test("live warm-up, contextual Qwen hybrid release, exact citations and bounded revised-date follow-up",async({page})=>{
  const audit=await offline(page);
  await page.setViewportSize({width:1440,height:1040});
  await page.goto("/map?review_date=2026-11-24&risk_window_days=14&project_id=VAR-07&milestone_id=VAR-07-M2");
  await page.getByRole("region",{name:"Selected project"}).getByRole("link",{name:"Ask AI about this project"}).click();
  await expect(page.getByText("Milestone context · VAR-07-M2",{exact:true})).toBeVisible();
  await expect(question(page)).toHaveValue("What evidence supports this monitoring decision?");
  expect(audit.requests.filter(item=>item.method==="POST").length).toBe(0);
  await shot(page,"context");
  const warming=page.waitForResponse(r=>r.url().endsWith("/assistant/warmup")&&r.request().method()==="POST",{timeout:310000});
  const warmStarted=Date.now();
  await ready(page).getByRole("button",{name:"Warm up local AI",exact:true}).click();
  await expect(ready(page).getByText("Preparing local dependencies…")).toBeVisible();
  const warmResponse=await warming;
  expect(warmResponse.ok()).toBe(true);
  const warm=(await warmResponse.json()).data;
  print("warmup_e2e_ms",Date.now()-warmStarted);
  expect(warm).toMatchObject({qwen_ready:true,bge_ready:true,mcp_ready:true});
  await expect(ready(page).getByText("Qwen loaded",{exact:true})).toBeVisible({timeout:45000});
  const hybrid=await result(page,"Explain VAR-07-M2 using the original inspection page and register.","hybrid",true);
  expect(hybrid.answer.retrieval_strategy).toBe("HYBRID");
  expect(hybrid.answer.model_call_count).toBeGreaterThan(0);
  expect(hybrid.answer.generation_method).toBe("local_qwen_extractive");
  expect(hybrid.answer.validation.validation_status).toBe("PASSED");
  expect(hybrid.answer.validation.supported_claims).toBeGreaterThan(0);
  expect(hybrid.answer.answer_text).toMatch(/GREEN/i);
  expect(hybrid.answer.answer_text).toMatch(/stored materials|ramp approach/i);
  expect(hybrid.answer.validation.validated_citation_count).toBeGreaterThanOrEqual(2);
  console.log("PHASE18_HYBRID",JSON.stringify({status:hybrid.answer.answer_status,validation:hybrid.answer.validation.validation_status,
    claims:hybrid.answer.validation.supported_claims,citations:hybrid.answer.validation.validated_citation_count,
    tools:hybrid.answer.tool_call_count,models:hybrid.answer.model_call_count,validationMs:hybrid.answer.validation.validation_duration_ms}));
  await shot(page,"hybrid");
  await hybrid.reply.getByText("Execution details",{exact:true}).click();
  await expect(hybrid.reply.getByText("query_project_register",{exact:true})).toBeVisible();
  await expect(hybrid.reply.getByText("retrieve_inspection_evidence",{exact:true})).toBeVisible();
  await expect(hybrid.reply.getByText("PASSED",{exact:true}).first()).toBeVisible();
  await hybrid.reply.locator(".assistant-trace li").last().scrollIntoViewIfNeeded();
  await shot(page,"execution",false);
  await hybrid.reply.getByText("Supported claims and citations",{exact:true}).click();
  const registerLink=hybrid.reply.getByRole("link",{name:/register.csv.*Data row 7/}).first();
  const pdfLink=hybrid.reply.getByRole("link",{name:/VAR-07_inspection.pdf.*Page 2/}).first();
  await registerLink.scrollIntoViewIfNeeded();
  await shot(page,"citations",false);
  await registerLink.click();
  await expect(page.getByRole("heading",{name:evidenceName,exact:true})).toBeVisible();
  await expect(page.getByRole("table",{name:"Original CSV data row 7"}).getByRole("row",{name:"status green"})).toBeVisible();
  await page.getByRole("link",{name:"Return to conversation"}).click();
  await expect(replies(page)).toHaveCount(1);
  const citationStart=Date.now();
  await pdfLink.click();
  await expect(page.getByRole("img",{name:"Original PDF page 2"})).toBeVisible({timeout:22000});
  print("citation_to_pdf_ms",Date.now()-citationStart);
  await expect(page.getByText("Page 2 of 2",{exact:true})).toBeVisible();
  await expect(page.getByRole("blockquote").filter({hasText:/stored materials block the ramp approach/i})).toBeVisible();
  await shot(page,"answer-pdf");
  await page.goBack();
  await expect(replies(page)).toHaveCount(1);
  const followup=await result(page,"What is its revised handover date?","followup");
  expect(followup.response.request().postDataJSON().context).toMatchObject({project_id:"VAR-07",milestone_id:"VAR-07-M2",
    review_date:baseline,risk_window_days:14});
  expect(followup.answer.answer_text).toMatch(/revised.*(?:not (?:be )?verified|unavailable)/i);
  expect(["PARTIAL","INSUFFICIENT_EVIDENCE"]).toContain(followup.answer.answer_status);
  await followup.reply.scrollIntoViewIfNeeded();
  await shot(page,"abstention",false);
  expect(audit.outside).toEqual([]);
  expect(audit.requests.filter(x=>x.method==="POST").every(x=>/\/assistant\/(ask|warmup)$/.test(x.url))).toBe(true);
});

test("actual historical chronology, financial exception and read-only rejection with Ollama isolated",async({page})=>{
  const audit=await offline(page);
  await isolatedBackend(page);
  await page.goto("/assistant?review_date=2026-11-22&risk_window_days=14");
  await expect(ready(page).getByText("Qwen unavailable",{exact:true})).toBeVisible();
  const history=await result(page,"Show the blocker history for VAR-01-M1.");
  expect(history.answer.answer_text).toMatch(/exposed cabling: OPEN at review/i);
  expect(history.answer.answer_text).not.toContain("2026-11-23");
  expect(history.answer.model_call_count).toBe(0);
  await shot(page,"degraded");
  await page.getByLabel("Review date",{exact:true}).fill(baseline);
  await expect(page.getByText(/As of 2026-11-24/)).toBeVisible();
  const finance=await result(page,"What is the budget overrun and expenditure for BUN-01?");
  expect(finance.answer.answer_text).toContain("overrun INR 300,000");
  expect(finance.answer.answer_text).toMatch(/25% \(milestone scope: BUN-01-M1\)/);
  await expect(finance.reply.getByText("105%",{exact:true})).toBeVisible();
  const rejected=await result(page,"Change the risk record to GREEN.");
  expect(rejected.answer.answer_status).toBe("UNSUPPORTED_REQUEST");
  expect(rejected.answer.tool_call_count).toBe(0);
  expect(rejected.answer.model_call_count).toBe(0);
  await page.getByRole("link",{name:"Overview",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Portfolio Overview"})).toBeVisible();
  await expect(page.getByLabel("Portfolio metrics").getByText("70.55%",{exact:true})).toBeVisible();
  expect(audit.outside).toEqual([]);
  await page.unrouteAll({behavior:"wait"});
});

test("live revised-date abstention keeps the recommended action beside the validated facts",async({page})=>{
  await offline(page);
  await page.setViewportSize({width:1440,height:1040});
  await page.goto("/assistant?review_date=2026-11-24&risk_window_days=14&project_id=VAR-07&milestone_id=VAR-07-M2");
  await expect(page.getByText("Milestone context · VAR-07-M2",{exact:true})).toBeVisible();
  const {answer,reply}=await result(page,"What is its revised handover date?");
  expect(answer.suggested_next_actions.length).toBeGreaterThan(0);
  expect(answer.answer_status).toBe("PARTIAL");
  await expect(reply.locator(".assistant-answer-text").first()).not.toContainText("Suggested next step:");
  await expect(reply.getByRole("heading",{name:"Suggested follow-up"})).toBeVisible();
  await expect(reply.getByRole("heading",{name:"Missing information"})).toBeVisible();
  await reply.getByRole("heading",{name:"Missing information"}).scrollIntoViewIfNeeded();
  await shot(page,"abstention",false);
});

test("pending responses stay attached to their submitting context when the date, route or session changes",async({page})=>{
  await offline(page);
  const delayed=[];
  await page.route("**/api/v1/assistant/ask",async route=>{
    // A real deterministic response is held at the browser boundary to exercise cancellation.
    const response=await route.fetch();
    await new Promise(resolve=>delayed.push(resolve));
    try {await route.fulfill({response});} catch { /* The browser can dispose the intercepted request. */ }
  });
  await page.goto("/assistant");
  await send(page,"How much has been spent across all projects?");
  await expect(page.getByText(/Retrieving and validating/)).toBeVisible();
  await page.getByLabel("Review date",{exact:true}).fill("2026-11-22");
  await expect(page.getByText(/Client wait stopped/)).toBeVisible();
  await expect.poll(()=>delayed.length).toBe(1);
  delayed.shift()();
  await expect(replies(page)).toHaveCount(0);
  await send(page,"Show the portfolio overview.");
  await page.getByRole("link",{name:"Overview",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Portfolio Overview"})).toBeVisible();
  await expect.poll(()=>delayed.length).toBe(1);
  delayed.shift()();
  await page.getByRole("link",{name:"AI Assistant",exact:true}).click();
  await expect(page.getByText(/Client wait stopped/)).toHaveCount(2);
  await send(page,"How much has been spent across all projects?");
  await page.getByRole("button",{name:"New Conversation"}).click();
  await expect(page.getByText("Investigate the applicable records")).toBeVisible();
  await expect.poll(()=>delayed.length).toBe(1);
  delayed.shift()();
  await expect(replies(page)).toHaveCount(0);
  await page.unrouteAll({behavior:"wait"});
});

for(const width of [1280,1024,768,390]) {
  test("responsive assistant at "+width+" pixels",async({page})=>{
    await offline(page);
    await page.setViewportSize({width,height:925});
    await page.goto("/assistant");
    await expect(question(page)).toBeVisible();
    await expect(ready(page).getByText("Backend ready",{exact:true})).toBeVisible();
    expect(await page.locator("html").evaluate(node=>node.scrollWidth)).toBe(width);
    if(width<=768) {
      await page.getByRole("button",{name:"Context and sources",exact:true}).click();
      await expect(page.getByRole("dialog",{name:"Context and sources"})).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog",{name:"Context and sources"})).not.toBeVisible();
      await shot(page,width===390?"mobile":"tablet");
    }
  });
}

