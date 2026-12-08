import {expect,test} from "@playwright/test";

test("local delivery headers, inert register text and original PDF rendering",async({page})=>{
  const outside=[];
  const violations=[];
  await page.exposeFunction("recordPolicyViolation",directive=>violations.push(directive));
  await page.addInitScript(()=>{
    globalThis.addEventListener("securitypolicyviolation",event=>globalThis.recordPolicyViolation(event.effectiveDirective));
  });
  await page.route("**/*",route=>{
    const {hostname}=new URL(route.request().url());
    if(["127.0.0.1","localhost"].includes(hostname)) return route.continue();
    outside.push(hostname);
    return route.abort();
  });
  const response=await page.goto("/");
  expect(response.headers()["x-frame-options"]).toBe("DENY");
  expect(response.headers()["referrer-policy"]).toBe("no-referrer");
  expect(response.headers()["x-content-type-options"]).toBe("nosniff");
  expect(response.headers()["content-security-policy"]).toContain("frame-ancestors 'none'");
  await expect(page.locator(".district")).toHaveCount(75);
  const marker="<em>Office copy</em>";
  await page.route(/\/api\/v1\/evidence\/7\?/,async route=>{
    const original=await route.fetch();
    const body=await original.json();
    body.data.fields.owner_role=marker;
    return route.fulfill({response:original,json:body});
  });
  await page.goto("/evidence/7");
  const cell=page.getByRole("cell",{name:marker,exact:true});
  await expect(cell).toBeVisible();
  await expect(cell.locator("em")).toHaveCount(0);
  await page.goto("/evidence/35");
  await expect(page.getByRole("img",{name:"Original PDF page 2"})).toBeVisible();
  // The workstation security agent may inject its own request into local pages.
  expect(outside.filter(host=>host!=="me.kis.v2.scr.kaspersky-labs.com")).toEqual([]);
  expect(violations.filter(value=>value==="worker-src"||value==="connect-src")).toEqual([]);
});
