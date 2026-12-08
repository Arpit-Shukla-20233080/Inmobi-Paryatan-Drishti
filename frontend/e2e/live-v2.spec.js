import {readFileSync} from "node:fs";
import {expect, test} from "@playwright/test";

const date = "2026-11-24";
const earlier = "2026-11-23";
const milestone = "SYN-P0006-M02";
const project = "SYN-P0006";

test("dated replay, confirmed filing, staged delay and evidence firewall", async ({page}) => {
  test.skip(process.env.LIVE_V2_DEMO !== "1", "Requires a running disposable V2 portfolio");
  test.setTimeout(180_000);
  const preset = relative => JSON.parse(readFileSync(new URL(relative, import.meta.url), "utf8"));
  expect(preset("../src/features/data-management/up-gov-v2.json")).toEqual(
    preset("../../backend/app/ingestion/up-gov-v2.json")
  );
  const token = process.env.LOCAL_OPERATOR_TOKEN;
  expect(Boolean(token), "Set the disposable server operator token").toBe(true);

  await page.goto("/?review_date=" + date);
  await page.getByText("Review history",{exact:true}).click();
  await page.getByText("Replay " + milestone, {exact: true}).click();
  const current = page.getByText(/Current decision ·/);
  await expect(current).toContainText(date);
  await page.getByRole("slider").press("ArrowLeft");
  await expect(page).toHaveURL(/review_date=2026-11-23/);
  await expect(current).toContainText(earlier);
  const refs = page.locator(".review-replay a");
  await expect(refs.first()).toBeVisible();
  for (const text of await refs.allTextContents()) {
    expect(text.slice(0, 10) <= earlier).toBe(true);
  }

  await page.goto("/data?tab=field-intake&review_date=" + date);
  await page.getByLabel("Local operator token").fill(token);
  await page.getByRole("button", {name: "अवधी sample"}).click();
  await page.getByRole("button", {name: "Create draft"}).click();
  await expect(page.getByText("Work is progressing.", {exact: false}).last()).toBeVisible();
  await page.getByRole("button", {name: "Confirm & File"}).click();
  const evidence = page.getByRole("link", {name: /^Evidence [0-9]+$/});
  await expect(evidence).toBeVisible();
  await evidence.click();
  await expect(page.getByRole("heading", {name: "Original field report"})).toBeVisible();
  await expect(page.locator(".preserve-text").filter({hasText: "काम चलत बा।"}).first()).toBeVisible();

  await page.goto("/projects/" + project + "?tab=simulator&milestone_id=" + milestone + "&review_date=" + earlier);
  const staged = page.waitForResponse(response =>
    response.url().includes("/agent/actions/stage-escalation") && response.request().method() === "POST");
  await page.getByRole("button", {name: /Stage .*Clause 44/i}).click();
  const response = await staged;
  expect(response.ok()).toBe(true);
  expect(new URL(response.url()).searchParams.get("review_date")).toBe(earlier);
  expect((await response.json()).data).toMatchObject({status: "PENDING_APPROVAL", review_date: earlier});
  await expect(page.getByText("Action status · PENDING_APPROVAL")).toBeVisible();

  await page.goto("/assistant?panel=firewall&review_date=" + date);
  await page.getByRole("button", {name: "Run firewall demo"}).click();
  await expect(page.getByText("Original blocker preserved · Yes")).toBeVisible();
  await expect(page.getByText(/Guards observed ·/)).toContainText("local-evidence/1");
  await expect(page.getByRole("heading", {name: "Released output"}).locator("+ p")).not.toHaveText("");
});
