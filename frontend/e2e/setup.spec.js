import {expect,test} from "@playwright/test";
/* global document */

test("real dashboard, offline map, routing, date changes and desktop screenshot", async ({page})=>{
  const remote=[],consoleErrors=[];
  const injectedHost="me.kis.v2.scr.kaspersky-labs.com";
  page.on("pageerror",e=>consoleErrors.push(e.message));
  page.on("console",m=>{if(m.type()==="error") consoleErrors.push(m.text());});
  await page.route("**/*",route=>{
    const url=new URL(route.request().url());
    // The Windows security agent injects this script into loopback responses.
    if (url.hostname===injectedHost) return route.fulfill({contentType:"application/javascript",body:""});
    if (!["localhost","127.0.0.1"].includes(url.hostname)) {
      remote.push(url.hostname);
      return route.abort();
    }
    return route.continue();
  });
  const response=page.waitForResponse(r=>r.url().includes("/dashboard/summary")&&r.ok());
  await page.goto("/");
  const {data}=await (await response).json();
  expect([data.total_projects,data.total_milestones,data.upcoming_milestones,data.hidden_green_milestones,
    data.decision_counts.INSUFFICIENT_EVIDENCE,data.financial_totals.utilization_pct]).toEqual([12,21,2,1,5,"70.55"]);
  await expect(page.getByLabel("Portfolio metrics").getByText("70.55%")).toBeVisible();
  await expect(page.locator(".district")).toHaveCount(75);
  const legend=page.getByRole("list",{name:"Monitoring legend"});
  await expect(legend.getByText("Other handover risk",{exact:true})).toBeVisible();
  await expect(legend.getByText("No confirmed risk",{exact:true})).toBeVisible();
  await expect(page.getByLabel("Select Varanasi district")).toBeVisible();
  await page.screenshot({path:"../storage/benchmarks/phase15-desktop.png",fullPage:true});
  const shape=page.locator(".state-outline");
  const initial=await shape.getAttribute("d");
  await page.getByRole("button",{name:"Zoom in",exact:true}).click();
  await expect(shape).not.toHaveAttribute("d",initial);
  const map=page.locator(".leaflet-container");
  await map.scrollIntoViewIfNeeded();
  const box=await map.boundingBox();
  const pane=map.locator(".leaflet-map-pane");
  const beforePan=await pane.getAttribute("style");
  await page.mouse.move(box.x+100,box.y+140);
  await page.mouse.down(); await page.mouse.move(box.x+170,box.y+170,{steps:6}); await page.mouse.up();
  await expect(pane).not.toHaveAttribute("style",beforePan);
  await page.getByRole("button",{name:"Reset map view"}).click();
  await page.getByLabel("Select Varanasi district").click();
  await expect(page.getByRole("heading",{name:"Varanasi",exact:true})).toBeVisible();
  await expect(page.getByText("7 synthetic projects",{exact:false})).toBeVisible();
  await page.screenshot({path:"../storage/benchmarks/phase15-selection.png",fullPage:true});
  await page.getByRole("link",{name:"Risk Radar"}).click();
  await page.reload();
  await expect(page.getByRole("heading",{name:"Risk Radar",exact:true})).toBeVisible();
  await page.getByRole("link",{name:"Overview",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Portfolio Overview",exact:true})).toBeVisible();
  const asOf=page.waitForResponse(r=>r.url().includes("dashboard/summary?review_date=2026-11-22")&&r.ok());
  await page.getByLabel("Review date",{exact:true}).fill("2026-11-22");
  await asOf;
  await expect(page.getByText("22 November 2026")).toBeVisible();
  expect(remote).toEqual([]);expect(consoleErrors).toEqual([]);
});

for (const [name,width,height] of [["tablet",820,1180],["mobile",390,844]]) {
  test(name+" layout and drawer",async({page})=>{
    await page.setViewportSize({width,height});
    await page.goto("/");
    await expect(page.getByLabel("Portfolio metrics").getByText("70.55%")).toBeVisible();
    await expect(page.getByLabel("Select Varanasi district")).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(width);
    await page.screenshot({path:"../storage/benchmarks/phase15-"+name+".png",fullPage:true});
    await page.getByRole("button",{name:"Open navigation"}).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.getByRole("link",{name:"Data Centre",exact:true}).click();
    await expect(page.getByRole("heading",{name:"Data Centre",exact:true})).toBeVisible();
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(page.getByRole("button",{name:"Open navigation"})).toBeFocused();
  });
}

test("backend outage and AI degradation",async({page})=>{
  await page.route("**/api/v1/system/status",async route=>{
    const response=await route.fetch(), body=await response.json();
    await route.fulfill({response,json:{...body,ai_available:false,active_model:null}});
  });
  await page.goto("/");
  await expect(page.getByLabel("Workspace language")).toBeVisible();
  await expect(page.getByLabel("Portfolio metrics").getByText("70.55%")).toBeVisible();
  await page.route("**/api/v1/**",route=>route.abort());
  await page.reload();
  await expect(page.getByRole("alert").filter({hasText:"Monitoring data unavailable"}).first()).toBeVisible();
  await expect(page.getByRole("button",{name:"Try again"}).first()).toBeVisible();
  await expect(page.getByText("70.55%")).toHaveCount(0);
  await page.screenshot({path:"../storage/benchmarks/phase15-error.png",fullPage:true});
});
