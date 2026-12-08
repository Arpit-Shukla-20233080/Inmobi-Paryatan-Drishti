import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

const runtime = process.env.DASHBOARD_REPORT_RUNTIME;
test.skip(!runtime, "Requires a locally selected synthetic dashboard and officer API");

test("preview stays painted across resize and zoom, and can reopen", async ({page,baseURL}) => {
  expect(new URL(baseURL).hostname).toBe("127.0.0.1");
  test.skip(!process.env.DASHBOARD_DRAFT, "Choose a saved draft to preview");
  await page.goto("/reports?report=" + process.env.DASHBOARD_DRAFT);
  const preview = page.getByRole("button",{name:"Preview draft PDF"});
  await preview.click();
  const dialog = page.getByRole("dialog",{name:"Draft PDF preview"});
  const canvas = dialog.locator("canvas");
  await expect(canvas).toBeVisible();
  await dialog.evaluate(node => {
    const sheet = node.querySelector(".pdf-sheet");
    sheet.dataset.blanks = "0";
    new globalThis.MutationObserver(() => {
      if (!sheet.querySelector("canvas")) sheet.dataset.blanks = "1";
    }).observe(sheet,{childList:true});
  });
  await dialog.getByRole("button",{name:"Zoom in"}).click();
  await page.setViewportSize({width:780,height:640});
  await dialog.getByRole("button",{name:"Fit width"}).click();
  await expect.poll(() => canvas.evaluate(el => el.getBoundingClientRect().width)).toBeLessThan(780);
  await expect(dialog.locator(".pdf-sheet")).toHaveAttribute("data-blanks","0");
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await preview.click();
  await expect(canvas).toBeVisible();
});

test("state officer creates and previews all three jurisdiction audits from Reports", async ({page,baseURL}) => {
  test.setTimeout(150000);
  expect(new URL(baseURL).hostname).toBe("127.0.0.1");
  const {state} = JSON.parse(readFileSync(path.join(runtime,"credentials.json"),"utf8"));
  await page.goto("/reports");
  for (const [level,key] of [["State","UP"],["District","Chitrakoot"],["City","Chitrakoot Dham Karwi"]]) {
    await page.getByRole("link",{name:level+" audit",exact:true}).click();
    if (level === "State") {
      await page.getByLabel("Session credential").fill(state);
      await page.getByRole("button",{name:"Sign in",exact:true}).click();
    }
    await page.getByRole("combobox",{name:level,exact:true}).selectOption(key);
    const response = page.waitForResponse(r=>r.url().includes("/brief?") && r.request().method()==="POST");
    await page.getByRole("button",{name:"Generate audit report",exact:true}).click();
    const result = await response;
    expect(result.status()).toBe(200);
    const draft = await result.json();
    expect(draft.snapshot.officer).toMatchObject({level:level.toLowerCase(),key});
    await page.getByRole("button",{name:"Preview PDF",exact:true}).click();
    await expect(page.locator(".pdf-sheet canvas")).toBeVisible({timeout:20000});
    console.log(level, key, "draft", draft.revision_id, "projects", draft.snapshot.facts.project_ids.length);
    await page.getByRole("link",{name:"Reports",exact:true}).first().click();
  }
});
