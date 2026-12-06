/* The app recovers a RAG request after reload, including when SSE is unavailable. */
const assert = require("node:assert/strict");
const path = require("node:path");
const runtime = process.env.DEMO_RUNTIME;
process.env.PLAYWRIGHT_BROWSERS_PATH = path.join(runtime, "cache/ms-playwright");
const { chromium } = require(path.join(runtime, "browser-test/node_modules/playwright"));

(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    const errors = [];
    const polls = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", request => { if (request.url().endsWith("/trace")) polls.push(request.url()); });
    await page.route("**/api/runs/*/events", route => route.abort());
    await page.goto(process.env.DEMO_URL || "http://127.0.0.1:18121");
    await page.locator("textarea").fill("/ask Where is parse defined and what does it return?");
    await page.getByRole("button", { name: "Send", exact: true }).click();
    await page.waitForFunction(() => !!localStorage.getItem("nhom20.pendingRun"));
    await page.reload();
    await page.getByLabel("Source citations").first().waitFor({ timeout: 40000 });
    assert.match(await page.locator(".citation-chip").first().innerText(), /sqlparse\/__init__\.py/);
    assert.ok(polls.length > 0);
    assert.deepEqual(errors, []);
    console.log("PASS: real RAG, browser reload, SSE disconnect and polling fallback.");
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
