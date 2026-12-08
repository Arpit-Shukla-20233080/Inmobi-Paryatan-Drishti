import {expect, test} from "@playwright/test";

test.use({permissions:["microphone"], launchOptions:{args:["--use-fake-device-for-media-stream"]}});

test("records a clip into an editable Awadhi draft", async ({page}) => {
  let posted = 0;
  await page.route("**/api/v1/assistant/voice/awa/transcribe", route => {
    expect(route.request().headers()["content-type"]).toBe("application/octet-stream");
    posted = route.request().postDataBuffer().length;
    return route.fulfill({json:{text:"कितना पइसा खरच भवा"}});
  });
  await page.goto("/assistant");
  await page.getByRole("combobox", {name:"Workspace language"}).selectOption("awa");
  const draft = page.locator("#assistant-question");
  await draft.fill("S01");
  await page.getByRole("button", {name:"Record question"}).click();
  const stop = page.getByRole("button", {name:"Stop recording"});
  await expect(stop).toBeVisible();
  await page.waitForTimeout(900); // Capture an actual clip from Chromium's synthetic microphone.
  await stop.click();
  await expect(draft).toHaveValue("S01 कितना पइसा खरच भवा");
  expect(posted).toBeGreaterThan(8000);
  await draft.fill("corrected transcript");
  await expect(draft).toHaveValue("corrected transcript");
});
