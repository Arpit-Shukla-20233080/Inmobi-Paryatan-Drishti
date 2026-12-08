import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import path from "node:path";

const root = process.env.JURY_RUNTIME,
  api = process.env.JURY_API;
const date = "2026-11-24",
  offline = process.env.JURY_OFFLINE === "1";
test.skip(
  !root || !api || !process.env.JURY_REGISTER,
  "Requires an explicitly selected disposable local jury runtime",
);
test("contractor receipt to scoped decision, dated evidence and frozen PDF", async ({
  page,
  request,
  baseURL,
}) => {
  test.setTimeout(420000);
  page.setDefaultTimeout(30000);
  for (const url of [api, baseURL]) expect(new URL(url).hostname).toBe("127.0.0.1");
  const creds = JSON.parse(readFileSync(path.join(root, "credentials.json"), "utf8"));
  const h = (role) => ({ Authorization: "Bearer " + creds[role] });
  const url = (p) => api + "/api/v1/officer/" + p + (p.includes("?") ? "&" : "?") + "review_date=" + date;
  const btn = (name) => page.getByRole("button", { name, exact: true });
  const link = (name) => page.getByRole("link", { name, exact: true });
  const login = async (role) => {
    await page.getByLabel("Session credential").fill(creds[role]);
    await btn("Open workspace").click();
  };
  const watcher = await page.context().newPage();
  await watcher.goto("/");
  await watcher.getByLabel("Session credential").fill(creds.project);
  await watcher.getByRole("button", { name: "Open workspace" }).click();
  await expect(watcher.getByRole("heading", { name: "Officer inbox" })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await login("contractor");
  await page.getByLabel("Report language").selectOption("hi");
  const original =
    "SYN-P0001-M03, 2026-11-24: बिजली की लाइन हटाने का काम लंबित है। अनुमानित खर्च ₹12,500 है।";
  await page.getByLabel("Original field report").fill(original);
  if (offline) {
    await page.getByLabel("Filing method").selectOption("manual");
    await page.getByLabel("Form type").selectOption("S11");
    await page.getByLabel("Issue category").selectOption("Utility Shifting");
    await page.getByLabel("Work status").selectOption("OPEN_BLOCKER");
    await page.getByLabel("Milestone ID").fill("SYN-P0001-M03");
    await page.getByLabel("Observation date").fill(date);
    await page.getByLabel("Reported amount").fill("12500");
  }
  await btn("Review draft").focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Review field report" })).toBeVisible();
  await expect(page.getByLabel("Form type")).toHaveValue("S11");
  await page.getByLabel("Reported amount").fill("12000");
  await page.getByLabel("Evidence IDs").fill("3");
  await btn("Save corrections").click();
  await expect(btn("Confirm and file")).toBeEnabled();
  const filedResponse = page.waitForResponse(
    (r) => r.url().includes("/confirm?") && r.request().method() === "POST",
  );
  await btn("Confirm and file").click();
  const filed = await (await filedResponse).json(),
    id = filed.case_id,
    eid = filed.receipt.evidence_id;
  await expect(page.getByRole("heading", { name: "Filing receipt" })).toBeVisible();
  await expect(watcher.getByRole("link", { name: new RegExp("^Case " + id + " ·") })).toBeVisible({
    timeout: 45000,
  });
  await watcher.close();
  await expect(page.locator("blockquote")).toHaveText(original);
  expect(
    await page.evaluate(() => globalThis.document.documentElement.scrollWidth <= globalThis.innerWidth),
  ).toBe(true);
  const replay = await request.post(url("drafts/" + filed.draft_id + "/confirm"), {
    headers: h("contractor"),
    data: { revision: filed.revision, confirmed: true },
  });
  expect(await replay.json()).toEqual(filed);
  await link("My receipts").click();
  await page.locator('a[href*="/drafts/' + filed.draft_id + '?"]').click();
  await expect(page.getByText("review", { exact: true })).toBeVisible();
  await btn("Switch identity").click();
  await page.setViewportSize({ width: 1440, height: 960 });
  await login("project");
  await page.getByRole("link", { name: new RegExp("^Case " + id + " ·") }).click();
  await expect(page.getByText("demo-project", { exact: true }).last()).toBeVisible();
  await expect(page.getByText("lowest eligible active assignment", { exact: true })).toBeVisible();
  await expect(page.locator("blockquote").first()).toContainText(original);
  await link("Open filed evidence #" + eid).click();
  await expect(page.locator("blockquote")).toContainText("12000");
  await link("Return to investigation").click();
  async function ask(question) {
    await page.getByLabel("Assistant question").fill(question);
    const reply=page.waitForResponse(r=>r.url().includes("/officer/assistant?"),{timeout:120000});
    await btn("Send question").click();
    const res=await reply; expect(res.status()).toBe(200);
    return res.json();
  }
  const authority=await ask("Who can authorize that?");
  expect(authority.message).toContain("synthetic-s11-referral/1");
  expect(authority.message).toContain("needs verification");
  const finance=await ask("How much has the project spent?");
  expect(finance.topic).toBe("finance");
  expect(finance.message).toContain("2,400,678");
  expect(finance.sources.some(r=>r.source_type==="CSV_ROW")).toBe(true);
  if(offline) expect(finance.inference.error_code).toBeTruthy();
  await page.getByLabel("Review note").fill("Reviewed the field evidence and handover deadline.");
  await btn("Acknowledge case").click();
  await expect(btn("Acknowledge case")).toHaveCount(0);
  await page.getByLabel("Review note").fill("Officer review completed for the recorded finding.");
  await btn("Confirm verification handoff to demo-city").click();
  await expect(page.getByText("Read-only at this event and assignment.")).toBeVisible();
  await btn("Switch identity").click();
  await login("city");
  await page.getByRole("link", {name:new RegExp("^Case "+id+" ·")}).click();
  await page.getByLabel("Review note").fill("Verified the referred utility report.");
  await btn("Resolve case").click();
  await expect(page.getByText("Read-only at this event and assignment.")).toBeVisible();
  await btn("Generate audit report").first().click();
  await btn("Approve this revision").click();
  const download = page.waitForEvent("download");
  await btn("Download approved PDF").click();
  const artifact = await download;
  expect(
    readFileSync(await artifact.path())
      .subarray(0, 4)
      .toString(),
  ).toBe("%PDF");
  const briefPath = new URL(page.url()).pathname;
  await link("Reports").click();
  await expect(page.locator('a[href^="' + briefPath + '?"]')).toBeVisible();
  await page.getByRole("link", { name: "Audits", exact: true }).click();
  await page.goto("/officer/audits/district/Ayodhya?review_date=" + date);
  await login("project");
  await expect(page.getByRole("alert")).toContainText("Access denied");
  await btn("Switch identity").click();
  await login("state");
  await link("Audits").click();
  const python = path.resolve("../backend/.venv/Scripts/python.exe");
  const script =
    "import csv,json,sys;from decimal import Decimal;rows=list(csv.DictReader(open(sys.argv[1],encoding='utf-8-sig')));print(json.dumps([len({r['project_id'] for r in rows}),len(rows),*[int(sum(Decimal(r[k])*100000 for r in rows)) for k in ('approved_lakh','spent_lakh')]]))";
  const [count, ms, approved, spent] = JSON.parse(
    execFileSync(python, ["-c", script, process.env.JURY_REGISTER], { encoding: "utf8" }),
  );
  const facts = page.locator(".op-facts").first();
  const get = (k) =>
    facts
      .locator("div")
      .filter({ has: page.getByText(k, { exact: true }) })
      .locator("dd");
  for (const [k, v] of [
    ["Projects", count],
    ["Approved", "₹" + approved.toLocaleString("en-IN")],
    ["Spent", "₹" + spent.toLocaleString("en-IN")],
  ])
    await expect(get(k)).toHaveText(String(v), { timeout: 120000 });
  await link("Ayodhya").click();
  await expect(page.getByRole("heading", { name: "Ayodhya · district" })).toBeVisible();
  const city = (await (await request.get(url("projects"), { headers: h("project") })).json())[0].city;
  await link(city).click();
  await link("SYN-P0001").click();
  await page.locator('a[href*="/officer/evidence/"]').first().click();
  await expect(page).toHaveURL(/review_date=2026-11-24/);
  await expect(page.getByRole("table")).toBeVisible();
  console.log(
    "Audit",
    JSON.stringify({
      projects: count,
      milestones: ms,
      approved,
      spent,
      case: id,
      evidence: eid,
      revision: filed.revision,
      offline,
    }),
  );
});

test("an ambiguous Hindi draft requests clarification and recovers from a stale edit", async ({
  page,
  request,
  baseURL,
}) => {
  for (const url of [api, baseURL]) expect(new URL(url).hostname).toBe("127.0.0.1");
  const creds = JSON.parse(readFileSync(path.join(root, "credentials.json"), "utf8"));
  await page.goto("/officer");
  await page.getByLabel("Session credential").fill(creds.contractor);
  await page.getByRole("button", { name: "Open workspace" }).click();
  await page.getByLabel("Report language").selectOption("hi");
  await page
    .getByLabel("Original field report")
    .fill("SYN-P0001-M03, 2026-11-24: बिजली की लाइन की बाधा दूर हुई या अभी भी काम रुका है?");
  const response = page.waitForResponse(
    (r) => r.url().includes("/officer/drafts?") && r.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Review draft" }).click();
  const draft = await (await response).json();
  await expect(page.getByText("signal · " + draft.clarifications.signal)).toBeVisible();
  await expect(page.getByRole("button", { name: "Confirm and file" })).toBeDisabled();
  const edit = await request.post(
    api + "/api/v1/officer/drafts/" + draft.draft_id + "/correct?review_date=" + date,
    {
      headers: { Authorization: "Bearer " + creds.contractor },
      data: {
        revision: draft.revision,
        language: "hi",
        fields: { ...draft.fields, reported_amount_rupees: 400 },
      },
    },
  );
  expect(edit.ok()).toBe(true);
  await page.getByLabel("Reported amount").fill("500");
  await page.getByRole("button", { name: "Save corrections" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Another session saved" })).toBeVisible();
  await expect(page.getByLabel("Reported amount")).toHaveValue("400");
  await expect(page.getByRole("button", { name: "Confirm and file" })).toBeDisabled();
});
