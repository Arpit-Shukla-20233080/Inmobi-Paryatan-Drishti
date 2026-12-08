import {expect,test} from "@playwright/test";

const injectedHost="me.kis.v2.scr.kaspersky-labs.com";
async function offline(page) {
  const unexpected=[],errors=[];
  page.on("pageerror",error=>errors.push(error.message));
  page.on("console",message=>{if(message.type()==="error") errors.push(message.text());});
  await page.route("**/*",route=>{
    const url=new URL(route.request().url());
    if(url.hostname===injectedHost) return route.fulfill({contentType:"application/javascript",body:""});
    if(!["localhost","127.0.0.1"].includes(url.hostname)) {unexpected.push(url.href);return route.abort();}
    return route.continue();
  });
  return {unexpected,errors};
}
async function capture(page,name,fullPage=true) {
  await page.mouse.move(2,2);
  if(fullPage) await page.evaluate(()=>globalThis.scrollTo({top:0,behavior:"instant"}));
  await page.screenshot({path:"../storage/benchmarks/phase16-"+name+".png",fullPage,animations:"disabled"});
}
const metrics=page=>page.getByLabel("Portfolio metrics");
const priority=page=>page.getByRole("region",{name:"Priority Risk Radar"});
async function ready(page) {
  await expect(metrics(page).getByText("70.55%",{exact:true})).toBeVisible();
  await expect(page.getByLabel("Select Varanasi district")).toBeVisible();
  await expect(priority(page).getByLabel("VAR-05-M1 priority alert")).toBeVisible();
}
async function chooseDistrict(page,name) {
  await page.getByRole("complementary",{name:"District and project list"}).getByRole("button",{name:new RegExp("^"+name)}).click();
}
async function chooseProject(page,id) {
  await page.getByRole("list",{name:"Applicable projects"}).getByRole("button",{name:new RegExp("^"+id)}).click();
}

test("live portfolio, fixed handover boundary, charts and offline geography",async({page})=>{
  const audit=await offline(page);
  await page.setViewportSize({width:1440,height:1000});
  const response=page.waitForResponse(r=>r.url().includes("/dashboard/summary?")&&r.ok());
  await page.goto("/");
  const {data}=await (await response).json();
  expect([data.total_projects,data.total_milestones,data.upcoming_milestones,data.hidden_green_milestones,
    data.decision_counts.INSUFFICIENT_EVIDENCE]).toEqual([12,21,2,1,5]);
  await ready(page);
  await expect(page.locator(".district")).toHaveCount(75);
  await expect(page.getByText("10 of 12",{exact:true})).toBeVisible();
  for(const [district,count] of [["Varanasi",7],["Ayodhya",3]]) {
    const marker=page.getByLabel("Select "+district+" district");
    await expect(marker).toHaveText(String(count));
  }
  await expect(priority(page).getByLabel("VAR-05-M1 priority alert")).toContainText("14 days");
  await expect(priority(page).getByLabel("VAR-05-M1 priority alert")).toContainText("Register AMBER");
  await expect(page.locator("#handover-deadlines").getByRole("listitem").filter({hasText:"VAR-05-M1"})).toContainText("Verified open blocker");
  const decision=page.getByRole("list",{name:"Milestone decisions values"});
  await expect(decision).toContainText("No confirmed risk14");
  await expect(decision).toContainText("Insufficient evidence5");
  await expect(decision).toContainText("Other handover risk1");
  const finances=page.locator("#financial-analytics");
  for(const value of ["₹8.32 crore","₹5.87 crore","₹2.45 crore"]) await expect(finances.getByText(value,{exact:true}).first()).toBeVisible();
  await capture(page,"desktop");
  await finances.scrollIntoViewIfNeeded();
  await capture(page,"financials",false);
  await page.getByRole("button",{name:"Compare districts"}).click();
  await expect(page.getByRole("table",{name:"District financial coverage and weighted utilization"})).toBeVisible();
  await expect(page.getByRole("row",{name:/Varanasi/})).toContainText("7 of 7");
  await expect(page.getByRole("row",{name:/Varanasi/}).getByRole("cell").nth(2)).toHaveText("2");
  expect(audit.unexpected).toEqual([]);
  expect(audit.errors).toEqual([]);
});

test("district and project synchronized with risk filters and source preview",async({page})=>{
  await offline(page);
  await page.setViewportSize({width:1440,height:960});
  await page.goto("/");
  await ready(page);
  await chooseDistrict(page,"Varanasi");
  await expect(page.locator(".district.active")).toHaveCount(1);
  await expect(page.getByRole("list",{name:"Applicable projects"}).getByRole("button")).toHaveCount(7);
  await capture(page,"varanasi");
  await chooseProject(page,"VAR-07");
  const panel=page.getByRole("region",{name:"Selected project"});
  await expect(panel.getByText("Register GREEN",{exact:true})).toBeVisible();
  await expect(panel.getByText("Hidden handover risk",{exact:true})).toBeVisible();
  await expect(panel.getByText("2026-11-30").first()).toBeVisible();
  await expect(panel.getByRole("link",{name:"Ask AI about this project"})).toHaveAttribute("href",/project_id=VAR-07.*milestone_id=VAR-07-M2/);
  await panel.scrollIntoViewIfNeeded();
  await capture(page,"var07",false);
  await panel.getByRole("button",{name:/Page 2/}).click();
  await expect(page.getByRole("dialog",{name:"Source evidence"}).getByRole("link",{name:"Open original document"}))
    .toHaveAttribute("href",/documents\/13\/content#page=2$/);
  await page.getByRole("button",{name:"Close dialog"}).click();
  await metrics(page).getByRole("button",{name:/Upcoming handover risks/}).click();
  await expect(page.getByLabel("Select Varanasi district")).toHaveText("2");
  await expect(priority(page).getByRole("article")).toHaveCount(2);
  await capture(page,"priority-filter");
  await page.getByLabel("Original register status",{exact:true}).selectOption("AMBER");
  await expect(page.getByRole("region",{name:"Selected project"})).toHaveCount(0);
  await expect(page.getByRole("list",{name:"Applicable projects"}).getByRole("button")).toHaveCount(1);
  await expect(priority(page).getByLabel("VAR-05-M1 priority alert")).toBeVisible();
  await page.getByRole("button",{name:"Reset filters"}).click();
  await expect(page.getByLabel("Select Varanasi district")).toHaveText("7");
  await page.getByLabel("District or coverage").selectOption("Lucknow");
  await expect(page.getByText("No registered projects match this view.")).toBeVisible();
});

test("dedicated map and unmapped financial anomaly",async({page})=>{
  await offline(page);
  await page.setViewportSize({width:1440,height:960});
  await page.goto("/map");
  await expect(page.getByLabel("Select Ayodhya district")).toBeVisible();
  await expect(page.getByRole("heading",{name:"Project Map"})).toBeVisible();
  await capture(page,"project-map");
  await chooseDistrict(page,"Unmapped projects");
  await expect(page.getByRole("list",{name:"Applicable projects"}).getByRole("button")).toHaveCount(2);
  await expect(page.locator(".marker-host")).toHaveCount(0);
  await chooseProject(page,"BUN-01");
  const panel=page.getByRole("region",{name:"Selected project"});
  for(const value of ["₹60 lakh","₹63 lakh","₹3 lakh","105%"]) await expect(panel.getByText(value,{exact:true})).toBeVisible();
  await expect(panel.getByText(/Bundelkhand.*Unmapped/)).toBeVisible();
  await expect(panel.getByLabel("Selected milestone detail")).toBeVisible();
  await capture(page,"unmapped");
  await page.getByRole("link",{name:"Overview",exact:true}).click();
  await expect(page.getByLabel("BUN-01 financial anomaly")).toContainText("25% physical progress · milestone scope");
  await expect(priority(page).getByRole("article")).toHaveCount(0);
});

test("historical review swaps fixes and counts without carrying marks across dates",async({page})=>{
  await offline(page);
  await page.goto("/");
  await ready(page);
  const historical=page.waitForResponse(r=>r.url().includes("/dashboard/summary?review_date=2026-11-22")&&r.ok());
  await page.getByLabel("Review date",{exact:true}).fill("2026-11-22");
  const {data}=await (await historical).json();
  await expect(page.getByText("22 November 2026",{exact:true})).toBeVisible();
  await expect(metrics(page).getByRole("button",{name:/Upcoming handover risks/})).toContainText(String(data.upcoming_milestones));
  await expect(priority(page).getByLabel("VAR-07-M2 priority alert")).toHaveCount(0);
});

test("bounded polling refreshes monitoring data on a controlled revision change",async({page})=>{
  test.setTimeout(90000);
  await offline(page);
  let updated=false,projectRefreshes=0;
  const original=new Map();
  page.on("response",response=>{
    if(!updated&&response.ok()&&new URL(response.url()).pathname.includes("/api/v1/"))
      original.set(response.url(),response.json());
  });
  await page.route("**/api/v1/**",async route=>{
    if(!updated) return route.continue();
    const url=route.request().url();
    const saved=original.get(url);
    if(!saved) return route.continue();
    const body=structuredClone(await saved);
    const {pathname}=new URL(route.request().url());
    if(body.meta&&body.data_revision) {
      body.data_revision="phase16-fixture/revision-2";
      body.meta.monitoring_revision="controlled-revision-2";
      if(pathname.endsWith("/dashboard/summary")) {
        body.data.hidden_green_milestones=0;
        body.data.upcoming_milestones=1;
        body.data.decision_counts.NO_CONFIRMED_RISK++;
        body.data.decision_counts.CONFIRMED_RISK--;
      }
      if(pathname.endsWith("/risks")) {
        body.data.items=body.data.items.filter(r=>r.classification!=="HIDDEN_HANDOVER_RISK");
        body.data.total=body.data.items.length;
      }
      if(pathname.endsWith("/projects/VAR-05")) projectRefreshes++;
    }
    return route.fulfill({json:body,headers:{"Access-Control-Allow-Origin":"http://127.0.0.1:5173"}});
  });
  await page.goto("/");
  await ready(page);
  await priority(page).getByRole("button",{name:"Focus VAR-05"}).click();
  await expect(page.getByRole("region",{name:"Selected project"})).toContainText("VAR-05");
  updated=true;
  await expect(priority(page).getByRole("article")).toHaveCount(1,{timeout:65000});
  await expect(priority(page).getByLabel("VAR-05-M1 priority alert")).toBeVisible();
  await expect(page.getByRole("region",{name:"Selected project"})).toContainText("VAR-05");
  expect(projectRefreshes).toBeGreaterThan(0);
});

for(const width of [1280,1024,768,390]) {
  test("responsive dashboard at "+width+" pixels",async({page})=>{
    await offline(page);
    await page.setViewportSize({width,height:900});
    await page.goto("/");
    await ready(page);
    const overflow=await page.locator("html").evaluate(node=>node.scrollWidth>node.clientWidth);
    expect(overflow).toBe(false);
    if(width===768||width===390) await capture(page,width===768?"tablet":"mobile");
  });
}

test("local AI unavailable and backend outage leave clear monitoring states",async({page})=>{
  await offline(page);
  await page.route("**/api/v1/system/status",async route=>{
    const response=await route.fetch();
    await route.fulfill({response,json:{...await response.json(),ai_available:false}});
  });
  await page.goto("/");
  await ready(page);
  await expect(page.getByLabel("Workspace language")).toBeVisible();
  await page.route("**/api/v1/**",route=>route.abort());
  await page.reload();
  await expect(page.getByRole("alert").filter({hasText:"Monitoring data unavailable"}).first()).toBeVisible();
  await expect(page.getByText("Project view unavailable")).toBeVisible();
  await expect(page.getByText("Project list unavailable.")).toBeVisible();
  await expect(page.locator(".district")).toHaveCount(75);
  await expect(page.locator(".marker-host")).toHaveCount(0);
  await expect(metrics(page)).toHaveCount(0);
  await capture(page,"outage");
});
