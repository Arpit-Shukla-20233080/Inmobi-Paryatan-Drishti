import {expect as browserExpect,test} from "@playwright/test";
test.describe.configure({timeout:65000});
const expect=browserExpect.configure({timeout:15000});

const root="../storage/benchmarks/phase17-";
const date="2026-11-24";
const context=(extra={})=>new URLSearchParams({review_date:date,risk_window_days:"14",...extra}).toString();
const project=(id,extra={})=>"/projects/"+id+"?"+context(extra);
const pdfViewer=page=>page.getByRole("region",{name:"Original PDF viewer"});
const evidenceLink=(target,name)=>target.getByRole("link",{name}).first();
const pageCanvas=(target,n)=>target.getByRole("img",{name:"Original PDF page "+n});

async function offline(page) {
  const external=[], workers=[], mutations=[];
  page.on("worker",worker=>workers.push(worker.url()));
  page.on("request",request=>{if(request.method()!=="GET"&&request.url().includes("/api/v1/")) mutations.push(request.url());});
  await page.route("**/*",route=>{
    const host=new URL(route.request().url()).hostname;
    if(host==="me.kis.v2.scr.kaspersky-labs.com") return route.fulfill({contentType:"application/javascript",body:""});
    if(!["127.0.0.1","localhost"].includes(host)) {external.push(host);return route.abort();}
    return route.continue();
  });
  return {external,workers,mutations};
}

async function shot(page,name,fullPage=true) {
  await page.mouse.move(2,2);
  if(fullPage) await page.evaluate(()=>globalThis.scrollTo({top:0,behavior:"instant"}));
  await page.screenshot({path:root+name+".png",fullPage,animations:"disabled"});
}

async function timed(label,load,ready) {
  const from=Date.now();
  await load();
  await ready();
  console.log("PHASE17_TIMING",label,Date.now()-from);
}

test("live project inventory gives access to all twelve projects and filters unmapped records",async({page})=>{
  const audit=await offline(page);
  await page.setViewportSize({width:1440,height:1050});
  await timed("directory_ms",()=>page.goto("/projects"),()=>expect(page.getByRole("row",{name:/AYO-01.*Boat jetty/})
    .getByRole("cell").nth(5)).toHaveText("0"));
  const table=page.getByRole("table",{name:"12 matching projects"});
  await expect(table.getByRole("row")).toHaveCount(9);
  await expect(table.getByText("Register GREEN",{exact:true}).first()).toBeVisible();
  await shot(page,"directory");
  await page.getByRole("button",{name:"Next"}).click();
  await expect(table.getByRole("row")).toHaveCount(5);
  await page.getByLabel("District or region").selectOption("__unmapped__");
  await expect(page.getByRole("table",{name:"2 matching projects"})).toContainText("BUN-01");
  await expect(page.getByRole("table",{name:"2 matching projects"})).toContainText("BUN-02");
  await page.getByRole("searchbox",{name:"Project search"}).fill("heritage trail");
  await expect(page.getByRole("table",{name:"1 matching projects"})).toContainText("BUN-02");
  expect(audit.external).toEqual([]);
});

test("live hidden GREEN evidence opens exact CSV row and renders original PDF page two using the local worker",async({page})=>{
  const audit=await offline(page);
  await page.setViewportSize({width:1440,height:1050});
  const start=project("VAR-07",{milestone_id:"VAR-07-M2",tab:"milestones"});
  await timed("project_ms",()=>page.goto(start),()=>expect(page.getByRole("region",{name:"Original versus derived status"})).toBeVisible());
  const comparison=page.getByRole("region",{name:"Original versus derived status"});
  await expect(comparison.getByText("Register GREEN",{exact:true})).toBeVisible();
  await expect(comparison.getByText("Hidden handover risk",{exact:true})).toBeVisible();
  await expect(page.getByText("Days remaining",{exact:true}).locator("..")).toContainText("6");
  await expect(page.getByText("Verified revised deadline",{exact:true}).locator("..")).toContainText("Unavailable");
  await shot(page,"project");
  await comparison.scrollIntoViewIfNeeded();
  await shot(page,"hidden-green",false);
  await evidenceLink(comparison,/register.csv/).click();
  const row=page.getByRole("table",{name:"Original CSV data row 7"});
  await expect(row.getByRole("row",{name:"status green"})).toBeVisible();
  await expect(row.getByRole("row",{name:"status green"})).toHaveAttribute("data-relevant","true");
  await expect(row.getByRole("row",{name:"due_date 2026-11-30"})).toBeVisible();
  await expect(row.getByRole("row",{name:"milestone_id VAR-07-M2"})).toBeVisible();
  await shot(page,"csv-row");
  await page.goBack();
  const metadata=page.waitForResponse(r=>/\/evidence\/35\?/.test(r.url())&&r.ok());
  await evidenceLink(comparison,/VAR-07_inspection.pdf/).click();
  const received=await metadata;
  await received.finished();
  const metadataMs=received.request().timing().responseEnd;
  await expect(pageCanvas(page,2)).toBeVisible({timeout:15000});
  const exact=await pageCanvas(page,2).evaluate(canvas=>{
    const pixels=canvas.getContext("2d").getImageData(0,0,canvas.width,canvas.height).data;
    let marks=0;
    for(let i=0;i<pixels.length;i+=4) if(pixels[i]<180&&pixels[i+3]>0) marks++;
    return marks;
  });
  expect(exact).toBeGreaterThan(100);
  await expect(page.getByText("Verified quotation")).toBeVisible();
  await expect(page.getByRole("blockquote").filter({hasText:"Stored materials block the ramp approach"})).toBeVisible();
  await expect(pdfViewer(page).getByText("Page 2 of 2",{exact:true})).toBeVisible();
  await expect(page.getByRole("link",{name:"Open original document"})).toHaveAttribute("href",/\/documents\/13\/content#page=2$/);
  for(const [label,attribute] of [["evidence_metadata_ms",null],["pdf_fetch_ms","data-fetch-ms"],["pdf_parse_ms","data-parse-ms"],["pdf_first_page_ms","data-render-ms"]]) {
    const value=attribute?Number(await pdfViewer(page).getAttribute(attribute)):metadataMs;
    expect(value).toBeGreaterThanOrEqual(0);
    console.log("PHASE17_TIMING",label,value);
  }
  await shot(page,"pdf-page-2");
  await pdfViewer(page).getByRole("button",{name:"Previous page"}).click();
  await expect(pageCanvas(page,1)).toBeVisible();
  console.log("PHASE17_TIMING","pdf_subsequent_page_ms",Number(await pdfViewer(page).getAttribute("data-render-ms")));
  await pdfViewer(page).getByRole("button",{name:"Next page"}).click();
  await expect(pageCanvas(page,2)).toBeVisible();
  await pdfViewer(page).getByRole("button",{name:"Fit page"}).click();
  await expect(pdfViewer(page).getByRole("button",{name:"Fit page"})).toHaveAttribute("aria-pressed","true");
  expect(audit.external).toEqual([]);
  expect(audit.mutations).toEqual([]);
  expect(audit.workers.some(url=>url.includes("pdf.worker"))).toBe(true);
});

test("live risk radar retains inclusive boundary and keeps five insufficient decisions separate from six candidates",async({page})=>{
  await offline(page);
  await page.setViewportSize({width:1440,height:1050});
  await timed("risk_ms",()=>page.goto("/risks"),()=>expect(page.getByRole("table",{name:/applicable alerts/})).toBeVisible());
  await expect(page.getByRole("button",{name:/Confirmed upcoming handovers/})).toContainText("2");
  await expect(page.getByRole("button",{name:/Hidden GREEN contradictions/})).toContainText("1");
  await page.getByLabel("Alert classification").selectOption("OTHER_HANDOVER_RISK");
  await page.getByRole("link",{name:/Investigate VAR-05-M1/}).click();
  const detail=page.getByRole("region",{name:"Selected risk"});
  await expect(detail.getByText("Days remaining").locator("..")).toContainText("14");
  await expect(detail.getByText("Other handover risk",{exact:true}).first()).toBeVisible();
  await shot(page,"risk-radar");
  await expect(page.getByRole("button",{name:/Insufficient-evidence decisions/})).toContainText("5");
  await page.getByRole("button",{name:"Clear project"}).click();
  await page.getByRole("button",{name:"Extraction review candidates"}).click();
  await expect(page.getByText("6 candidate records in this scope")).toBeVisible();
  await page.goBack();
  await page.goBack();
  await expect(detail).toBeVisible();
  await page.getByLabel("Review date",{exact:true}).fill("2026-11-22");
  await expect(page.getByText(/The saved alert uses 2026-11-24/)).toBeVisible();
  await expect(page.getByRole("region",{name:"Selected risk"})).toHaveCount(0);
});

test("live timelines preserve original resolution dates, cross-source events and sibling milestone isolation",async({page})=>{
  await offline(page);
  await page.goto(project("VAR-01",{tab:"blockers",review_date:"2026-11-22"}));
  await expect(page.getByRole("heading",{name:"exposed cabling"})).toBeVisible();
  await expect(page.getByText("Open",{exact:true})).toBeVisible();
  await expect(page.getByText("Explicit resolution",{exact:true})).toHaveCount(0);
  await page.getByLabel("Review date",{exact:true}).fill("2026-11-24");
  await expect(page.getByText("Explicit resolution",{exact:true})).toBeVisible();
  await expect(page.getByText("Resolved",{exact:true})).toBeVisible();
  await shot(page,"var01-timeline");
  await page.goto(project("VAR-04",{tab:"blockers"}));
  const timeline=page.getByRole("list").filter({hasText:"Blocker opening"});
  await expect(timeline.getByText("Explicit resolution",{exact:true})).toBeVisible();
  await expect(timeline.locator(":scope > li").filter({hasText:"Blocker opening"})
    .getByRole("link",{name:/VAR-04_inspection.pdf.*Page 1/})).toBeVisible();
  await expect(timeline.locator(":scope > li").filter({hasText:"Explicit resolution"})
    .getByRole("link",{name:/register.csv.*Data row 4/})).toBeVisible();
  await shot(page,"var04-cross-source");
  await page.goto(project("VAR-03",{milestone_id:"VAR-03-M1",tab:"blockers"}));
  await expect(page.getByText("No applicable canonical blockers.")).toBeVisible();
  await page.getByLabel("Milestone scope").selectOption("VAR-03-M2");
  await expect(page.getByRole("heading",{name:"missing fixings"})).toBeVisible();
  await expect(page.getByRole("blockquote").filter({hasText:"block the railing handover"})).toBeVisible();
});

test("live finances retains portfolio totals and BUN-01 milestone-scoped progress",async({page})=>{
  const audit=await offline(page);
  await page.setViewportSize({width:1440,height:1050});
  await timed("financials_ms",()=>page.goto("/financials"),()=>expect(page.getByRole("table",{name:/12 applicable projects/})
    .getByText("105%",{exact:true})).toBeVisible());
  await expect(page.getByText("₹8.32 crore",{exact:true}).first()).toBeVisible();
  await expect(page.getByText("70.55%",{exact:true}).first()).toBeVisible();
  await expect(page.getByRole("table",{name:/12 applicable projects/}).getByText("105%",{exact:true})).toBeVisible();
  await expect(page.getByLabel("Approved and expended budget by project")).toBeVisible();
  await shot(page,"financials");
  await page.getByRole("button",{name:"BUN-01",exact:true}).click();
  const finance=page.getByRole("region",{name:"BUN-01 financial details"});
  for (const value of ["₹60 lakh","₹63 lakh","₹3 lakh","105%"]) await expect(finance.getByText(value,{exact:true})).toBeVisible();
  await expect(finance.getByText(/25% physical progress · milestone scope/)).toBeVisible();
  await finance.scrollIntoViewIfNeeded();
  await shot(page,"bun01",false);
  await page.getByRole("button",{name:"Compare districts"}).click();
  await expect(page.getByRole("table",{name:"District financial coverage and weighted utilization"})).toContainText("Unmapped");
  expect(audit.external).toEqual([]);
});

test("map, project, risk and evidence deep links preserve context through back, forward and refresh",async({page})=>{
  const audit=await offline(page);
  await page.goto("/map?"+context({project_id:"VAR-07",milestone_id:"VAR-07-M2"}));
  await expect(page.locator(".district")).toHaveCount(75);
  const selection=page.getByRole("region",{name:"Selected project"});
  await expect(selection.getByText("Register GREEN",{exact:true})).toBeVisible();
  await selection.getByRole("link",{name:"View project details"}).click();
  await expect(page.getByRole("heading",{name:"Visitor centre access ramp",exact:true})).toBeVisible();
  await page.getByRole("link",{name:/Investigate hidden handover risk/}).click();
  const risk=page.getByRole("region",{name:"Selected risk"});
  await expect(risk).toBeVisible();
  await evidenceLink(risk,/VAR-07_inspection.pdf/).click();
  await expect(pageCanvas(page,2)).toBeVisible();
  await page.reload();
  await expect(pageCanvas(page,2)).toBeVisible();
  await page.goBack();
  await expect(risk).toBeVisible();
  await page.goForward();
  await expect(pageCanvas(page,2)).toBeVisible();
  await page.getByRole("link",{name:"Project evidence and comparison"}).click();
  await expect(page.getByRole("heading",{name:"Compare original sources"})).toBeVisible();
  await expect(page.getByRole("table",{name:"Original CSV data row 7"})).toBeVisible();
  await expect(pageCanvas(page,2)).toBeVisible();
  await shot(page,"evidence-comparison");
  await page.getByRole("link",{name:"AI Assistant",exact:true}).click();
  await expect(page.getByText("Milestone context · VAR-07-M2")).toBeVisible();
  expect(audit.mutations).toEqual([]);
});

test("source cutoff, unknown IDs and controlled failure paths disclose unavailable content",async({page})=>{
  await offline(page);
  await page.goto("/projects/FICTIONAL-NOT-FOUND");
  await expect(page.getByText("Project not found",{exact:true})).toBeVisible();
  await page.goto("/evidence/unknown");
  await expect(page.getByRole("alert")).toContainText("Invalid evidence identifier");
  await page.goto("/evidence/99999");
  await expect(page.getByRole("alert")).toContainText("Evidence not found");
  await page.goto("/evidence/35?"+context({review_date:"2026-11-22"}));
  await expect(page.getByRole("alert")).toContainText("outside the selected review date");
  const cors={"Access-Control-Allow-Origin":"http://127.0.0.1:5173"};
  await page.route("**/documents/13/content",route=>route.fulfill({status:404,headers:cors,contentType:"application/json",body:"{}"}));
  await page.goto("/evidence/35?"+context({project_id:"VAR-07",milestone_id:"VAR-07-M2"}));
  await expect(page.getByRole("alert")).toContainText("Original PDF unavailable or unreadable");
  await page.unroute("**/documents/13/content");
  await page.route("**/documents/13/content",route=>route.fulfill({headers:cors,contentType:"application/pdf",body:"invalid PDF bytes"}));
  await page.reload();
  await expect(page.getByRole("alert")).toContainText("Original PDF unavailable or unreadable");
  await page.unroute("**/documents/13/content");
  await page.route(/\/api\/v1\/evidence\/35\?/,async route=>{
    const response=await route.fetch();
    const envelope=await response.json();
    return route.fulfill({response,json:{...envelope,data:{...envelope.data,ordinal:3}}});
  });
  await page.reload();
  await expect(page.getByRole("alert")).toContainText("The cited page is outside this original document");
  await expect(page.getByRole("img",{name:/Original PDF page/})).toHaveCount(0);
  await page.route("**/api/v1/**",route=>route.abort());
  await page.goto("/projects");
  await expect(page.getByRole("alert").filter({hasText:"Monitoring data unavailable"}).first()).toBeVisible();
});

for(const width of [1280,1024,768,390]) {
  test("live responsive investigation at "+width+" pixels",async({page})=>{
    await offline(page);
    await page.setViewportSize({width,height:900});
    if(width===390) {
      await page.route("**/api/v1/system/status",async route=>{
        const response=await route.fetch();
        return route.fulfill({response,json:{...await response.json(),ai_available:false}});
      });
      await page.goto("/evidence/35?"+context({project_id:"VAR-07",milestone_id:"VAR-07-M2"}));
      await expect(page.getByLabel("Workspace language")).toBeVisible();
      await expect(pageCanvas(page,2)).toBeVisible();
      await shot(page,"mobile-evidence");
    } else {
      await page.goto(project("VAR-07",{milestone_id:"VAR-07-M2",tab:"milestones"}));
      await expect(page.getByRole("region",{name:"Original versus derived status"})).toBeVisible();
      if(width===768) await shot(page,"tablet-project");
    }
    expect(await page.locator("html").evaluate(node=>node.scrollWidth)).toBe(width);
  });
}

