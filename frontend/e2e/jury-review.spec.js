import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

const root = process.env.JURY_RUNTIME, api = process.env.JURY_API, date = "2026-11-24";
test.skip(!root || !api, "Select a disposable jury runtime");

test("conditional inspection observation remains available for review",async({page,request,baseURL})=>{
  test.setTimeout(200000);
  for (const origin of [api, baseURL]) expect(new URL(origin).hostname).toBe("127.0.0.1");
  const creds = JSON.parse(readFileSync(path.join(root, "credentials.json"), "utf8"));
  await page.goto("/officer/uploads?review_date="+date);
  await page.getByLabel("Session credential").fill(creds.project);
  await page.getByRole("button", {name:"Open workspace"}).click();
  const token=readFileSync(path.join(root,"operator-token.txt"),"utf8").trim();
  await page.getByLabel("Local operator token").fill(token);
  await page.getByLabel("Inspection PDF").setInputFiles(path.join(root,"jury-utility-review.pdf"));
  await page.getByRole("button",{name:"Confirm and upload inspection"}).click();
  await expect(page.getByText(/observation\(s\) require review/)).toBeVisible({timeout:150000});
  await expect(page.getByText("EVIDENCE_REVIEW",{exact:true})).toBeVisible({timeout:150000});
  const id=new URL(page.url()).searchParams.get("job");
  const job=(await (await request.get(api+"/api/v1/jobs/"+id,{headers:{"X-Operator-Token":token}})).json()).data;
  expect(job.status).toBe("NEEDS_REVIEW");
  expect(job.stage_results.EXTRACT.results.accepted.OPEN||0).toBe(0);
  const evidence=job.stage_results.ASSOCIATE.results.evidence_ids[0];
  await page.locator('a[href*="/evidence/'+evidence+'?"]').first().click();
  await expect(page.getByText(/Unconfirmed observation.*uncertain context/)).toBeVisible();
  await expect(page.locator("blockquote")).toContainText("If permission is delayed");
  await page.getByRole("link", {name:"Audits", exact:true}).click();
  await page.getByRole("button", {name:"Generate audit report"}).first().click();
  await expect(page.getByRole("alert")).toContainText("Monitoring is incomplete");
  console.log("Uncertain S01",job.status,job.error_code,"evidence",evidence);
});
