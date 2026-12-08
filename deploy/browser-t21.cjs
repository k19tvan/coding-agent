/* Verify the reviewer, repository memory, and checkpoint UI against the deployed backend. */
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const runtime = process.env.DEMO_RUNTIME;
process.env.PLAYWRIGHT_BROWSERS_PATH = path.join(runtime, "cache/ms-playwright");
const { chromium } = require(path.join(runtime, "browser-test/node_modules/playwright"));

(async () => {
  const repo = fs.mkdtempSync(path.join(runtime, "tmp/t21-browser-"));
  fs.mkdirSync(path.join(repo, ".agent_memory"));
  fs.mkdirSync(path.join(repo, "tests"));
  fs.writeFileSync(path.join(repo, "tests/test_base.py"), "def test_ok():\n    assert True\n");
  fs.writeFileSync(path.join(repo, ".agent_memory/repo_conventions.json"),
    JSON.stringify({ test: "pytest -q", style: "snake_case" }));
  fs.writeFileSync(path.join(repo, "series.py"), "\n".repeat(8) +
    "def total(items):\n    for i in range(len(items) + 1):\n        consume(items[i])\n");
  const diff = fs.readFileSync(path.join(__dirname, "../backend/evals/cases_uc06_review.jsonl"), "utf8")
    .trim().split("\n").map(JSON.parse).find(item => item.id === "logic-boundary").diff;
  const browser = await chromium.launch();
  try {
    const baseURL = process.env.DEMO_URL || "http://127.0.0.1:18124";
    const page = await browser.newPage({ baseURL, viewport: { width: 1440, height: 1050 } });
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto("/");
    await page.locator(".composer-open-folder-btn").click();
    const folderPath = page.getByLabel("Folder Path");
    await folderPath.fill(repo);
    await folderPath.press("Enter");
    await folderPath.waitFor({ state: "detached" });
    const send = async text => {
      await page.locator("textarea").fill(text);
      await page.getByRole("button", { name: "Send", exact: true }).click();
    };
    await send("/review\n" + diff);
    const panel = page.getByLabel("Diff review", { exact: true });
    await panel.getByText("Changes requested", { exact: true }).waitFor();
    await panel.getByRole("button", { name: "series.py:10", exact: true }).click();
    await panel.locator('[data-review-line="series.py:10"][data-review-selected="true"]').waitFor();
    await panel.getByRole("tab", { name: "Unified Diff" }).click();
    await panel.locator('.agy-diff-unified [data-review-line="series.py:10"]').waitFor();
    await panel.getByRole("tab", { name: "Trước / Sau" }).click();
    const row = panel.locator('.agy-diff-split [data-review-line="series.py:10"]');
    const code = await row.locator("code").boundingBox();
    const note = await row.locator(".agy-diff-review-note").boundingBox();
    assert.ok(code && note && note.y >= code.y + code.height - 1);
    await panel.getByRole("button", { name: "Open source" }).click();
    await page.locator('.code-line[data-line-number="10"][data-highlighted="true"]').waitFor();
    await page.screenshot({ path: path.join(runtime, "logs/t21-v2-review-diff.png") });

    await send("/memory");
    await page.getByRole("heading", { name: "Repository memory" }).waitFor();
    const conventions = page.getByRole("table", { name: "Saved conventions" });
    await conventions.getByText("pytest -q").waitFor();
    await page.getByRole("button", { name: "Delete test", exact: true }).click();
    await conventions.getByText("pytest -q").waitFor({ state: "detached" });
    await conventions.getByText("snake_case").waitFor();
    await page.getByLabel("Key", { exact: true }).fill("test_note");
    await page.getByLabel("Value", { exact: true }).fill("Run the unit tests");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await conventions.getByText("manual", { exact: true }).waitFor();
    await conventions.getByText("Run the unit tests", { exact: true }).waitFor();
    await page.screenshot({ path: path.join(runtime, "logs/t21-v2-repo-memory.png") });

    await page.getByRole("link", { name: "Back to chat" }).click();
    await send("/plan");
    await page.getByLabel("Repository path").fill(repo);
    await page.getByLabel("Title", { exact: true }).fill("Record every step");
    const started = page.waitForResponse(response => new URL(response.url()).pathname === "/api/tasks" &&
      response.request().method() === "POST", { timeout: 60_000 });
    await page.getByRole("button", { name: "Start task", exact: true }).click();
    const startResponse = await started;
    assert.equal(startResponse.status(), 200, await startResponse.text());
    await page.getByText("1 of 2 done", { exact: true }).waitFor();
    await page.getByText("Blocked", { exact: true }).waitFor();
    await page.screenshot({ path: path.join(runtime, "logs/t21-v2-plan-blocked.png") });

    await page.reload();
    await page.getByText("1 of 2 done", { exact: true }).waitFor();
    await page.getByRole("button", { name: "Resume task", exact: true }).click();
    await page.getByText("2 of 2 done", { exact: true }).waitFor();
    await page.getByText("Completed", { exact: true }).waitFor();
    await page.getByRole("heading", { name: "Task changes" }).waitFor();
    const taskId = new URL(page.url()).searchParams.get("task");
    const response = await page.request.get(`/api/tasks/${taskId}`);
    const report = await response.json();
    assert.equal(fs.readFileSync(path.join(report.workspace, "feature/log.py"), "utf8"), "STEP S1\nSTEP S2\n");
    assert.ok(!fs.existsSync(path.join(repo, "feature/log.py")));
    assert.equal(report.plan.conventions.test_note, "Run the unit tests");
    await page.screenshot({ path: path.join(runtime, "logs/t21-v2-plan-completed.png") });
    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(await page.locator("main").evaluate(el => el.scrollWidth <= el.clientWidth));

    await page.setViewportSize({ width: 1440, height: 1050 });
    await page.goto(`?${new URLSearchParams({ memory: repo })}`);
    const learned = conventions.getByRole("row").filter({ hasText: "test_command" });
    await learned.getByText("pytest -q", { exact: true }).waitFor();
    await learned.getByText(taskId, { exact: true }).waitFor();
    await page.screenshot({ path: path.join(runtime, "logs/t21-v2-repo-memory.png") });
    const freshResponse = await page.request.post("/api/tasks", {
      data: { title: "Check learned conventions", repo_path: repo },
    });
    assert.equal(freshResponse.status(), 200, await freshResponse.text());
    const fresh = await freshResponse.json();
    assert.equal(fresh.plan.conventions.test_command, "pytest -q");

    assert.deepEqual(errors, []);
    console.log("PASS: T11 finding anchor in both diff modes, source line 10, memory save/delete, checkpoint reload and resume, and narrow plan layout.");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
