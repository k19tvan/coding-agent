/* UC-01 ticket rendering against a built UI; fixtures do not modify saved chats. */
const { chromium } = require("playwright");
const assert = require("node:assert/strict");

const ticket = {
  type: "bug", priority: "P1", priority_reason: "Checkout fails for a valid discount.",
  summary: "FIXED100K produces a negative total.",
  affected_files: ["services/order_service.py", "services/payment_service.py"],
  reproduction_steps: ["Create an order worth 50000 VND.", "Apply FIXED100K.", "Calculate the total."],
  acceptance_criteria: ["The final total must not be negative."],
  missing_info: [], route: "fix", clarification_questions: [],
};
const cases = {
  bug: {
    title: "Complete issue ticket", route: "issue_agent", status: "completed", ticket,
    content: "Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests.",
  },
  clarify: {
    title: "Clarification issue ticket", route: "issue_agent", status: "needs_user",
    ticket: { ...ticket, affected_files: [], reproduction_steps: [], missing_info: ["The failing file is unknown."],
      clarification_questions: ["Which file fails?"], route: "ask_user" },
    content: "Which file fails?",
  },
  reject: {
    title: "Rejected issue ticket", route: "issue_agent", status: "completed",
    ticket: { ...ticket, type: "invalid", priority: "P3", affected_files: [], reproduction_steps: [],
      route: "reject", summary: "This request is unrelated to code." },
    content: "This request is unrelated to code.",
  },
  legacy: {
    title: "Legacy issue ticket", status: "completed", ticket: { type: "bug", summary: "Legacy ticket" },
    content: "Legacy ticket",
  },
  rag: {
    title: "Repository question", route: "rag_agent", status: "completed",
    ticket: { ...ticket, type: "question", route: "answer" }, content: "The order service computes totals.",
  },
  patch: {
    title: "Sandbox patch report", route: "bugfix_agent", status: "completed", ticket: null,
    content: "A patch was verified in the sandbox.",
    bugfix_report: {
      status: "success", files: ["services/order_service.py"],
      diff: "--- a/services/order_service.py\n+++ b/services/order_service.py\n@@ -1 +1 @@\n-return subtotal - 100000\n+return max(0, subtotal - 100000)\n",
    },
  },
};
const detail = id => ({
  id, title: cases[id].title, repo_path: null,
  created_at: "2026-12-15T16:00:00Z", updated_at: "2026-12-15T16:00:01Z",
  messages: [
    { id: `${id}-user`, role: "user", content: "Classify this issue.", created_at: "2026-12-15T16:00:00Z" },
    { id: `${id}-assistant`, role: "assistant", content: cases[id].content,
      route: cases[id].route, created_at: "2026-12-15T16:00:01Z",
      result: { status: cases[id].status, ticket: cases[id].ticket,
        bugfix_report: cases[id].bugfix_report, warnings: [], evidence: [] } },
  ],
});

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
  try {
    const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
    page.setDefaultTimeout(10000);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.route("**/api/**", route => {
      const path = new URL(route.request().url()).pathname;
      if (path === "/api/info") return route.fulfill({
        json: { llm: { provider: "openai_compatible", model: "gemma-4-26b", is_offline: false } },
      });
      if (path === "/api/sessions") return route.fulfill({
        json: { sessions: Object.keys(cases).map(id => ({
          id, title: cases[id].title, updated_at: detail(id).updated_at, message_count: 2,
        })) },
      });
      if (path.startsWith("/api/sessions/")) return route.fulfill({ json: detail(path.split("/")[3]) });
      return route.fulfill({ json: { approvals: [] } });
    });
    await page.goto(process.env.DEMO_URL || "http://127.0.0.1:8000");
    const select = async id => {
      await page.getByText(cases[id].title, { exact: true }).click();
      await page.locator(`[data-message-id="${id}-assistant"]`).waitFor();
      return page.locator(`[data-message-id="${id}-assistant"] .ticket`);
    };
    const card = await select("bug");
    await card.getByText("Phiếu issue — UC-01", { exact: true }).waitFor();
    for (const heading of ["Loại (type)", "Ưu tiên (priority)", "Nhánh xử lý (route)"]) {
      assert.equal(await card.getByRole("columnheader", { name: heading, exact: true }).count(), 1);
    }
    for (const field of ["affected_files", "reproduction_steps", "acceptance_criteria", "missing_info"]) {
      assert.equal(await card.getByRole("heading").filter({ hasText: field }).count(), 1);
    }
    for (const text of [ticket.summary, ticket.priority_reason, ...ticket.reproduction_steps, ...ticket.acceptance_criteria]) {
      assert.equal(await card.getByText(text, { exact: true }).count(), 1);
    }
    assert.equal(await card.getByRole("button", { name: /services\/order_service\.py/ }).count(), 1);
    await card.getByText("Không có thông tin cần bổ sung.", { exact: true }).waitFor();
    await page.setViewportSize({ width: 390, height: 844 });
    const sizes = await card.evaluate(element => ({ scroll: element.scrollWidth, client: element.clientWidth }));
    assert(sizes.scroll <= sizes.client + 1, "Ticket overflows on mobile");
    await page.setViewportSize({ width: 1400, height: 900 });
    const clarify = await select("clarify");
    await clarify.getByText("The failing file is unknown.", { exact: true }).waitFor();
    await clarify.getByText("Which file fails?", { exact: true }).waitFor();
    await clarify.getByText("Chưa xác định được tệp ảnh hưởng.", { exact: true }).waitFor();
    const reject = await select("reject");
    await reject.getByText("This request is unrelated to code.", { exact: true }).waitFor();
    await reject.getByText("Không áp dụng cho loại issue này.", { exact: true }).waitFor();
    const legacy = await select("legacy");
    await legacy.getByText("Legacy ticket", { exact: true }).waitFor();
    assert(await legacy.getByText("Chưa có dữ liệu trong phiếu issue.", { exact: true }).count() >= 3);
    assert.equal(await legacy.getByText("Không có thông tin cần bổ sung.", { exact: true }).count(), 0);
    const rag = await select("rag");
    assert.equal(await rag.count(), 0, "Do not render RAG's internal ticket as a UC-01 result");
    const patch = await select("patch");
    await patch.getByText("Báo cáo phân tích chi tiết", { exact: true }).waitFor();
    await patch.getByRole("heading", { name: "Bản vá đề xuất (Sandbox)", exact: true }).waitFor();
    assert.equal(await patch.getByText("Phiếu issue — UC-01", { exact: true }).count(), 0);
    assert.deepEqual(errors, []);
    console.log("PASS: complete UC-01 fields, clarification, rejection, legacy data, mobile, RAG isolation and patch reports.");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
