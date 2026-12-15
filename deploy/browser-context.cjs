/* Browser regression check against a built UI; API fixtures never modify real chats. */
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

const summary = {
  Goal: "Ship the parser", Constraints: "Use snake_case", "Completed steps": "Reproduced the bug",
  "Current state": "Patch needs approval", "Open risks & next steps": "Run tests",
};
const task = {
  task_id: "run:1", agent: "bugfix_agent", user_message: "Fix parser",
  action: "Reproduce in sandbox", expected_outcome: "Verified diff",
  history: [], repository_memory: { naming: "snake_case" },
};
const receipts = [
  { role: "orchestrator", content: JSON.stringify(task) },
  { role: "subagent_bugfix", content: JSON.stringify({
    task_id: "run:1", status: "needs_user", reply: "Approve the verified patch",
  }) },
];
const detail = id => ({
  id, title: id === "full" ? "Context browser test" : "Empty context test", repo_path: null,
  created_at: "2026-12-15T15:00:00Z", updated_at: "2026-12-15T15:00:00Z",
  messages: id === "full" ? [
    { id: "u1", role: "user", content: "Fix parser", created_at: "2026-12-15T15:00:00Z" },
    { id: "a1", role: "assistant", content: "Patch needs approval", created_at: "2026-12-15T15:00:01Z" },
  ] : [],
  orchestrator_context: {
    repo_path: null, messages: id === "full" ? [{ role: "summary", content: JSON.stringify(summary) }, ...receipts] : [],
    execution_messages: id === "full" ? receipts : [], estimated_tokens: id === "full" ? 350 : 0,
    context_window: 16000, compaction_budget: 9600, is_processing: false,
  },
});

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
  try {
    const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
    page.setDefaultTimeout(10000);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    let fail = false;
    await page.route("**/api/**", async route => {
      const path = new URL(route.request().url()).pathname;
      if (path === "/api/info") return route.fulfill({
        json: { llm: { provider: "openai_compatible", model: "qwen", is_offline: false } },
      });
      if (path === "/api/sessions") return route.fulfill({
        json: { sessions: ["full", "empty"].map(id => ({
          id, title: detail(id).title, updated_at: detail(id).updated_at, message_count: detail(id).messages.length,
        })) },
      });
      if (path.startsWith("/api/sessions/")) {
        return route.fulfill(fail
          ? { status: 500, json: { error: "Context refresh failed" } }
          : { json: detail(path.split("/")[3]) });
      }
      return route.fulfill({ json: { approvals: [] } });
    });
    await page.goto(process.env.DEMO_URL || "http://127.0.0.1:8000");
    // Local builds intentionally do not automatically restore the newest session.
    await page.getByText("Context browser test", { exact: true }).click();
    const button = page.getByRole("button", { name: "Xem context của Orchestrator" });
    await button.click();
    const dialog = page.getByRole("dialog", { name: "Context của Orchestrator" });
    await dialog.getByText("Ship the parser", { exact: true }).waitFor();
    assert.equal(await dialog.locator(".context-pair").count(), 1);
    await dialog.locator(".context-pair").getByText("orchestrator", { exact: true }).click();
    await dialog.locator(".context-pair").getByText("Reproduce in sandbox", { exact: true }).waitFor();
    await dialog.locator(".context-pair").getByText("subagent_bugfix", { exact: true }).click();
    await dialog.locator(".context-pair").getByText("Approve the verified patch", { exact: true }).waitFor();
    assert.match(await dialog.locator(".context-budget").innerText(), /350/);
    fail = true;
    await dialog.getByRole("button", { name: "Làm mới", exact: true }).click();
    await dialog.getByRole("alert").filter({ hasText: "Context refresh failed" }).waitFor();
    assert.equal(await dialog.getByText("Ship the parser", { exact: true }).count(), 1);
    fail = false;
    await dialog.getByRole("button", { name: "Làm mới", exact: true }).click();
    await page.waitForFunction(() => !document.querySelector(".context-dialog-content [role=alert]"));
    await page.setViewportSize({ width: 390, height: 844 });
    const sizes = await dialog.evaluate(element => ({
      width: element.getBoundingClientRect().width, scroll: element.scrollWidth, client: element.clientWidth,
    }));
    assert(sizes.width <= 390 && sizes.scroll <= sizes.client + 1);
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "hidden" });
    await page.setViewportSize({ width: 1400, height: 900 });
    await page.getByText("Empty context test", { exact: true }).click();
    await button.click();
    await dialog.getByText("Chưa có context. Gửi một tin nhắn để bắt đầu.", { exact: true }).waitFor();
    assert.equal(await dialog.locator(".context-pair").count(), 0);
    assert.deepEqual(errors, []);
    console.log("PASS: summary, paired receipts, refresh errors/recovery, mobile layout, Escape and session isolation.");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
