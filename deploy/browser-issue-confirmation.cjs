/* Approval/skip UI with isolated API fixtures; no model calls or repository writes. */
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

const repo = "/workspace/uit/nhom-20/backend/examples/sample_project";
const targets = {
  fix: ["bug", "fix", "bugfix_agent", "BugFixAgent"],
  feature: ["feature", "implement", "feature_agent", "FeatureAgent"],
  qa: ["question", "answer", "rag_agent", "QAAgent"],
  refactor: ["refactor", "implement", "safe_refactor_agent", "SafeRefactorAgent"],
  skip: ["feature", "implement", "feature_agent", "FeatureAgent"],
  approved: ["feature", "implement", "feature_agent", "FeatureAgent"],
  clarify: ["feature", "ask_user", null, null],
  reject: ["invalid", "reject", null, null],
  error: ["feature", "implement", "feature_agent", "FeatureAgent"],
};
const sessions = Object.fromEntries(Object.entries(targets).map(([id, [type, route, agent]]) => [id, {
  id, title: `Confirmation ${id}`, repo_path: repo,
  created_at: "2026-12-15T16:00:00Z", updated_at: "2026-12-15T16:00:01Z",
  messages: [
    { id: `${id}-user`, role: "user", content: "Create an issue first.", repo_path: repo },
    { id: `${id}-ticket`, role: "assistant", content: "Issue classified.", route: "issue_agent", repo_path: repo,
      issue_followup: agent ? { agent, decision: id === "approved" ? "approved" : "pending" } : undefined,
      result: { status: id === "clarify" ? "needs_user" : "completed", repo_path: repo, warnings: [], evidence: [],
        ticket: { type, route, priority: "P2", priority_reason: "New behavior", summary: "Support WELCOME10",
          affected_files: [], reproduction_steps: [], acceptance_criteria: ["WELCOME10 reduces subtotal by 10%"],
          missing_info: id === "clarify" ? ["Which module?"] : [], clarification_questions: [] } } },
  ],
}]));

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
  try {
    const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
    page.setDefaultTimeout(10000);
    const errors = [], requests = [], jobs = {};
    page.on("pageerror", error => errors.push(error.message));
    await page.route("**/api/**", route => {
      const path = new URL(route.request().url()).pathname;
      if (path === "/api/info") return route.fulfill({
        json: { default_repo_path: repo, llm: { provider: "openai_compatible", model: "gemma-4-26b", is_offline: false } },
      });
      if (path === "/api/sessions") return route.fulfill({ json: { sessions: Object.values(sessions).map(s => ({
        id: s.id, title: s.title, repo_path: repo, updated_at: s.updated_at, message_count: s.messages.length,
      })) } });
      if (path.startsWith("/api/sessions/")) return route.fulfill({ json: sessions[path.split("/")[3]] });
      if (path === "/api/runs") {
        const request = route.request().postDataJSON();
        requests.push(request);
        assert.equal(request.kind, "chat");
        const id = request.session_id, session = sessions[id], action = request.body.issue_action;
        assert.equal(action.message_id, `${id}-ticket`);
        if (id === "error") return route.fulfill({ status: 409, json: { error: "Approval could not start" } });
        const source = session.messages[1];
        source.issue_followup.decision = action.decision === "approve" ? "approved" : "skipped";
        const user = { id: `${id}-choice`, role: "user", content: request.body.content, repo_path: repo };
        const assistant = {
          id: `${id}-outcome`, role: "assistant", repo_path: repo,
          content: action.decision === "approve" ? `${targets[id][2]} completed` : "Đã bỏ qua bước xử lý tiếp theo.",
          route: action.decision === "approve" ? targets[id][2] : "issue_agent",
          result: action.decision === "approve" ? { status: "completed", warnings: [], trace: [] } : null,
        };
        session.messages.push(user, assistant);
        jobs[`run-${id}`] = { run_id: `run-${id}`, status: "completed", result: {
          user_message: user, assistant_message: assistant, session, pending_approvals: [],
        } };
        return route.fulfill({ json: { run_id: `run-${id}`, status: "running" } });
      }
      if (/\/api\/runs\/[^/]+\/events$/.test(path)) return route.abort();
      if (/\/api\/runs\/[^/]+\/trace$/.test(path)) return route.fulfill({ json: { trace: [] } });
      if (path.startsWith("/api/runs/")) return route.fulfill({ json: jobs[path.split("/")[3]] });
      return route.fulfill({ json: { approvals: [] } });
    });
    const open = async id => {
      await page.getByText(`Confirmation ${id}`, { exact: true }).click();
      await page.locator(`[data-message-id="${id}-ticket"]`).waitFor();
    };
    const panel = page.getByRole("region", { name: "Xác nhận xử lý phiếu issue", exact: true });
    await page.goto(process.env.DEMO_URL || "http://127.0.0.1:8000");
    for (const id of ["fix", "feature", "qa", "refactor"]) {
      await open(id);
      await panel.waitFor();
      assert((await panel.innerText()).includes(targets[id][3]));
      assert.equal(requests.length, ["fix", "feature", "qa", "refactor"].indexOf(id), "Do not execute before approval");
      await panel.getByRole("button", { name: /Có, thực hiện/ }).click();
      await page.locator(`[data-message-id="${id}-outcome"]`).waitFor();
      await panel.waitFor({ state: "hidden" });
      assert.equal(requests.at(-1).body.issue_action.decision, "approve");
    }
    await open("skip");
    await page.setViewportSize({ width: 390, height: 844 });
    await panel.waitFor();
    const size = await panel.evaluate(e => ({ scroll: e.scrollWidth, client: e.clientWidth }));
    assert(size.scroll <= size.client + 1, "Confirmation panel overflows on mobile");
    await panel.getByRole("button", { name: /Bỏ qua/ }).click();
    await page.locator('[data-message-id="skip-outcome"]').waitFor();
    await page.setViewportSize({ width: 1400, height: 1000 });
    await page.reload();
    await open("skip");
    assert.equal(await panel.count(), 0, "A skipped choice must survive reload");
    for (const id of ["approved", "clarify", "reject"]) {
      await open(id);
      assert.equal(await panel.count(), 0);
    }
    await open("error");
    await panel.getByRole("button", { name: /Có, thực hiện/ }).click();
    await page.getByText("Approval could not start", { exact: true }).waitFor();
    await panel.waitFor();
    assert.deepEqual(errors, []);
    console.log("PASS: explicit fix/feature/QA/refactor approval, skip persistence, mobile, errors and unavailable tickets.");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
