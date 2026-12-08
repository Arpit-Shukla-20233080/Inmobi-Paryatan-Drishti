import {test,expect} from "@playwright/test";

const project="SYN-P0006",milestone=project+"-M02";
const source={evidence_id:12,document_id:5,source_type:"PDF_PAGE",ordinal:1,source_filename:"inspection.pdf",document_version:1,
  source_effective_date:"2026-11-22",project_id:project,applicable_milestone_ids:[milestone],quotation:"Replacement is still pending.",role:"BLOCKER_OPEN",association_status:"VERIFIED"};
const row={project_id:project,name:"Chitrakoot signage",district:"Chitrakoot",milestone_count:1,register_statuses:["GREEN"],monitoring_category:"HIDDEN_HANDOVER_RISK",
  open_blockers_count:1,upcoming_handovers_count:1,approved_rupees:4500000,spent_rupees:0,utilization_pct:0};
const paged=items=>({items,offset:0,total:items.length,limit:50,next_offset:null});
const totals={total_projects:1,valid_projects:1,totals_scope:"COMPLETE",approved_rupees:4500000,spent_rupees:0,remaining_rupees:4500000,overrun_rupees:0,utilization_pct:"0"};
async function fixture(page){
  const calls=[];
  await page.route("**/api/v1/**",async route=>{
    const url=new URL(route.request().url()),path=url.pathname.slice(7),date=url.searchParams.get("review_date")??"2026-11-24";
    calls.push({path,date});
    let data=paged([]);
    if(path==="/dashboard/summary")data={total_projects:1,total_milestones:1,upcoming_milestones:1,hidden_green_milestones:1,financial_totals:totals,
      decision_counts:{HIDDEN_HANDOVER_RISK:1,INSUFFICIENT_EVIDENCE:0},financial_anomalies:0,review_candidates:0,open_blockers:1};
    if(path==="/projects")data=paged([row]);
    if(path==="/projects/"+project)data={...row,financial:totals,milestones:paged([{milestone_id:milestone,milestone_name:"Delivery",project_id:project,original_register_status:"GREEN",derived_monitoring_status:"HIDDEN_HANDOVER_RISK"}])};
    if(path==="/analytics/systemic-patterns")data={review_date:date,headline_insight:"One inspection awaits closure.",agency_scorecards:[],bottleneck_clusters:[]};
    if(path==="/milestones/"+milestone)data={project_id:project,milestone_id:milestone,review_date:date,derived_monitoring_status:date>="2026-11-22"?"HIDDEN_HANDOVER_RISK":"INSUFFICIENT_EVIDENCE",source_citations:date>="2026-11-22"?[source]:[]};
    if(path==="/financials/summary")data={...totals,projects:[{project_id:project,approved_rupees:4500000,spent_rupees:0,remaining_rupees:4500000,utilization_pct:0,coverage_status:"COMPLETE"}]};
    if(path==="/agent/actions")data={items:[],total:0,pending_count:0,executed_count:0};
    if(path==="/agent/tasks")data={items:[],total:0};
    await route.fulfill({json:path==="/system/status"?{storage_ready:true,ai_available:false}:{request_id:"fixture-browser",data,review_date:date,data_revision:"1/m1/r1",
      freshness_status:"CURRENT",meta:{source_revision:1,monitoring_revision:"m1",retrieval_revision:"r1",monitoring:"CURRENT",retrieval:"CURRENT"},warnings:[]}});
  });
  return calls;
}
for(const width of [390,1440]){
  test("officer navigation, dated replay and keyboard commands at "+width+"px",async({page})=>{
    await page.setViewportSize({width,height:900});const errors=[];page.on("pageerror",e=>errors.push(e.message));const calls=await fixture(page);
    await page.goto("/?review_date=2026-11-24&risk_window_days=14");
    await expect(page.getByLabel("Portfolio metrics").getByRole("button")).toHaveCount(4);
    await expect(page.locator(".leaflet-overlay-pane path.district-shape")).toHaveCount(75);
    const marker=page.locator(".map-scene .marker-host").first();await marker.focus();await expect(page.locator(".leaflet-tooltip")).toContainText("Chitrakoot");
    expect((await marker.boundingBox()).width).toBe(26);
    await page.getByText("Review history",{exact:true}).click();
    await page.getByText("Replay "+milestone,{exact:true}).click();
    await expect(page.getByRole("link",{name:"2026-11-22 · Evidence 12"})).toBeVisible();
    const slider=page.getByRole("slider");await slider.focus();await slider.press("ArrowLeft");await slider.press("ArrowLeft");await slider.press("ArrowLeft");
    await expect(page).toHaveURL(/review_date=2026-11-21/);await expect(page.getByText(/Fixture cannot replay/)).toBeVisible();
    expect(calls.some(c=>c.path==="/milestones/"+milestone&&c.date==="2026-11-21")).toBe(true);
    expect(await page.evaluate(()=>globalThis.document.documentElement.scrollWidth<=globalThis.innerWidth+1)).toBe(true);
    await page.keyboard.press("Control+k");const dialog=page.getByRole("dialog",{name:"Workspace commands"});await expect(dialog).toBeVisible();
    const search=dialog.getByRole("searchbox");await search.fill("Chitrakoot signage");await search.press("Tab");await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/inspect=SYN-P0006/);
    expect(new URL(page.url()).searchParams.get("review_date")).toBe("2026-11-21");
    await page.reload();
    const sheet=page.getByRole("dialog",{name:"Project intelligence"});
    await expect(sheet.getByRole("heading",{name:"Chitrakoot signage"})).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(sheet).toHaveCount(0);
    await page.goto("/financials?review_date=2026-11-21");await expect(page.getByRole("table",{name:"1 applicable projects"})).toBeVisible();
    await page.getByLabel("Workspace language").selectOption("awa");await page.reload();
    await expect(page.getByLabel("Workspace language")).toHaveValue("awa");
    await expect(page.getByRole("button",{name:/खोजा/})).toBeVisible();
    expect(await page.evaluate(()=>globalThis.document.documentElement.scrollWidth<=globalThis.innerWidth+1)).toBe(true);
    expect(errors).toEqual([]);
  });
}

test("the portfolio opens officer access in its own sidebar at the current date",async({page})=>{
  await fixture(page);
  await page.goto("/?review_date=2026-11-21&risk_window_days=21");
  const origin=new URL(page.url()).origin;
  await page.getByRole("link",{name:"Review assigned cases"}).click();
  await expect(page).toHaveURL(origin+"/officer?review_date=2026-11-21&risk_window_days=21");
  await expect(page.getByLabel("Session credential")).toBeVisible();
  await page.getByRole("navigation",{name:"Primary navigation"}).getByRole("link",{name:"Overview"}).click();
  await expect(page.getByRole("heading",{name:"Portfolio Overview"})).toBeVisible();
});

test("district selection opens a URL-backed project drawer and preserves map context",async({page})=>{
  await fixture(page);
  await page.goto("/map?review_date=2026-11-24");
  await expect(page.getByRole("list",{name:"Applicable projects"})).toHaveCount(0);
  await page.getByRole("button",{name:"Select Chitrakoot district",exact:true}).click();
  const entry=page.getByRole("list",{name:"Applicable projects"}).getByRole("button",{name:/SYN-P0006/});
  await entry.click();
  const sheet=page.getByRole("dialog",{name:"Project intelligence"});
  await expect(sheet.getByRole("heading",{name:"Chitrakoot signage"})).toBeVisible();
  await expect(page).toHaveURL(/inspect=SYN-P0006/);
  await page.goBack();
  await expect(sheet).toHaveCount(0);
  await expect(entry).toBeVisible();
  await entry.click();
  await page.keyboard.press("Escape");
  await expect(entry).toBeFocused();
});


test("fresh dashboard exposes the assistant composer and recovers from a busy first ask",async({page})=>{
  await fixture(page);
  let requests=0;
  await page.route("**/api/v1/assistant/ask",route=>{
    requests++;
    return route.fulfill({status:429,json:{error:{code:"ASSISTANT_BUSY",message:"Local queue full"},retryable:true}});
  });
  await page.setViewportSize({width:1280,height:720});
  await page.goto("/");
  await page.getByRole("button",{name:/AI Assistant/}).first().click();
  const dock=page.getByRole("complementary",{name:"AI Assistant"});
  await expect(dock).toHaveCSS("position","fixed");
  const send=dock.getByRole("button",{name:"Run AI command"});
  await expect(send).toBeInViewport();
  await dock.getByLabel("Ask AI Assistant").fill("What requires attention?");
  await send.click();
  await expect(dock.getByRole("alert")).toContainText("busy");
  await dock.getByRole("button",{name:"Retry question"}).click();
  await expect.poll(()=>requests).toBe(2);
});


test("signed-in dashboard, directory and case enter the authorized assistant (transport fixture)",async({page})=>{
  const publicCalls=await fixture(page), scoped=[];
  await page.route("**/api/v1/officer/**",async route=>{
    const request=route.request(), endpoint=new URL(request.url()).pathname.split("/officer/")[1];
    expect(request.headers().authorization).toBe("Bearer synthetic-browser-credential");
    let data;
    if(endpoint==="session") data={principal:"test-state",role:"officer",language:"en",assignments:[{level:"state",key:"UP",category:"*"}]};
    if(endpoint==="cases/7") data={condition:"blocker/1",category:"Structural QA",project,milestone,actionable:false,
      history:[{event_id:42,state:"REVIEW",recipient:"test-state",facts:{severity:"HIGH",inputs:{},routing:{},policy:"officer-review/1"}}]};
    if(endpoint==="delivery") data={enabled:false,recent:[]};
    if(endpoint==="assistant"){const body=request.postDataJSON();scoped.push(body);
      data={topic:"finding",message:"Verified fixture observation",notes:[],events:[],sources:[],inference:{method:"dated_lookup"}};}
    await route.fulfill({json:data||[]});
  });
  await page.goto("/officer/cases/7?review_date=2026-11-24");
  await page.getByLabel("Session credential").fill("synthetic-browser-credential");
  await page.getByRole("button",{name:"Sign in",exact:true}).click();
  await page.getByLabel("Assistant question").fill("What is wrong here?");
  await page.getByRole("button",{name:"Send question"}).click();
  await expect(page.getByText("Verified fixture observation")).toBeVisible();
  await page.locator(".topbar").getByRole("button",{name:/AI Assistant/}).click();
  await expect(page.getByText("Verified fixture observation")).toBeVisible();
  expect(scoped[0]).toMatchObject({case_id:7,milestone_id:milestone,key:project,conversation:true});
  await page.getByRole("navigation",{name:"Primary navigation"}).getByRole("link",{name:"Projects",exact:true}).click();
  await page.getByRole("link",{name:"AI Assistant for "+project,exact:true}).click();
  await page.getByLabel("Assistant question").fill("What requires attention?");
  await page.getByRole("button",{name:"Send question"}).click();
  await expect(page.getByText("Verified fixture observation")).toBeVisible();
  expect(scoped[1]).toMatchObject({key:project,level:"project",conversation:true});
  expect(scoped[1].case_id).toBeUndefined();
  expect(publicCalls.some(c=>c.path==="/assistant/ask")).toBe(false);
});
