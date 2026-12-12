/* Run against a local hosted build (VITE_BROWSER_WORKSPACES=1).
 * Synthetic accounts share a browser cookie. No external API or credentials are used. */
const assert = require("node:assert/strict");
const path = require("node:path");
const runtime = process.env.DEMO_RUNTIME;
process.env.PLAYWRIGHT_BROWSERS_PATH = path.join(runtime, "cache/ms-playwright");
const { chromium } = require(path.join(runtime, "browser-test/node_modules/playwright"));
const url = process.env.DEMO_URL || "http://127.0.0.1:18121";

(async () => {
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({ viewport: { width: 1400, height: 850 } });
    context.setDefaultTimeout(8000);
    const errors = [];
    context.on("page", page => page.on("pageerror", err => errors.push(err.name)));
    const first = { name: "Account One", id: "one", email: "one@example.test" };
    const second = { name: "Account Two", id: "two", email: "two@example.test" };
    const session = {
      id: "first-session", title: "First private chat", updated_at: "2026-10-01T00:00:00Z", message_count: 1,
      repo_path: "/uploads/" + "1".repeat(32) + "/one-project",
      messages: [{ id: "answer", role: "assistant", content: "Private message one" }],
    };
    let identity = first;
    const missing = [];
    const requests = [];
    await context.route("**/api/**", route => {
      const req = route.request();
      const pathname = new URL(req.url()).pathname;
      const reply = json => route.fulfill({ json });
      if (pathname === "/api/auth/me") return reply({ user: identity, canImport: !identity });
      if (pathname === "/api/auth/signin") {
        identity = second;
        return reply({ user: identity });
      }
      const account = req.headers()["x-workspace-account"];
      if (!account) missing.push(pathname);
      if (!identity || account !== identity.id) return route.fulfill({ status: 401, json: {} });
      requests.push([account, pathname]);
      if (pathname === "/api/auth/signout") {
        identity = null;
        return route.fulfill({ status: 204 });
      }
      if (pathname === "/api/workspace") return route.fulfill({
        status: 204, headers: identity === second ? { "X-Workspace-Empty": "1" } : {},
      });
      if (pathname === "/api/info") return reply({ llm: {}, default_repo_path: "/workspace/demo" });
      if (pathname === "/api/sessions") return reply({ sessions: identity === first ? [session] : [] });
      if (pathname === "/api/sessions/first-session" && identity === first) return reply(session);
      if (pathname === "/api/repo/tree") return reply({ tree: [], root_name: "one-project" });
      if (pathname === "/api/repo/download") return route.fulfill({
        contentType: "application/zip", headers: { "Content-Disposition": "attachment; filename*=UTF-8''one.zip" },
        body: "fixture",
      });
      if (pathname === "/api/evals/reports") return reply({ reports: [{ id: "r", run_id: "demo", suites: [] }] });
      if (pathname === "/api/evals/reports/r") return reply({ result: "account-bound report" });
      if (pathname === "/api/runs/r/events") return route.fulfill({
        contentType: "text/event-stream",
        body: 'id: 1\r\nevent: trace\r\ndata: {"step":"rag_batch","number":1,"sources":4}\r\n\r\n' +
          'event: done\ndata: {"status":"completed","result":{"bugfix_report":{"status":"success","stop_reason":"done"}}}\n\n',
      });
      return reply({});
    });

    const chat = await context.newPage();
    await chat.goto(url);
    await chat.getByText("Private message one", { exact: true }).waitFor();
    const download = chat.waitForEvent("download");
    await chat.getByRole("button", { name: "Tải bản sao ZIP" }).click();
    assert.equal((await download).suggestedFilename(), "one.zip");

    const tab = await context.newPage();
    await tab.goto(url + "/?run=r");
    await tab.getByText("Bug fix · success").waitFor();
    await tab.goto(url + "/?workspace=evaluations");
    await tab.getByText("Open report JSON").click();
    await tab.getByText(/account-bound report/).waitFor();
    await chat.evaluate(() => {
      localStorage.setItem("opencubex.recentRepos:one", "one-project");
      sessionStorage.setItem("nhom20.pendingRun:one", "one-project");
    });
    await chat.getByRole("button", { name: "Sign out" }).click();
    for (const page of [chat, tab]) {
      await page.getByRole("heading", { name: "Sign In" }).waitFor();
      assert.equal(await page.evaluate(() => [localStorage, sessionStorage].some(
        store => Object.keys(store).some(key => store[key].includes("one-project"))
      )), false);
    }

    await chat.getByRole("button", { name: "Sign Up" }).click();
    assert.equal(await chat.getByRole("checkbox").isChecked(), false);
    await chat.getByRole("button", { name: "Sign In" }).click();
    await chat.getByLabel("Email").fill(second.email);
    await chat.getByLabel("Password", { exact: true }).fill("example-only");
    await chat.getByRole("button", { name: "Sign In" }).click();
    for (const page of [chat, tab]) {
      await page.getByText(second.name, { exact: true }).waitFor();
      assert.doesNotMatch(await page.locator("body").innerText(), /Private message one|one-project|account-bound report/);
    }
    assert.equal(requests.some(([id, target]) => id === second.id && target === "/api/sessions"), false);
    assert.equal(requests.some(([, target]) => target.endsWith("/trace")), false);
    // Another tab can change the shared cookie while a download is pending.
    // A stale click must be rejected before a ZIP is saved.
    identity = first;
    await tab.goto(url);
    const zip = tab.getByRole("button", { name: "Tải bản sao ZIP" });
    await zip.waitFor();
    let staleDownloads = 0;
    tab.on("download", () => { staleDownloads++; });
    identity = second;
    await zip.click();
    await tab.getByText(second.name, { exact: true }).waitFor();
    assert.equal(staleDownloads, 0);
    assert.doesNotMatch(await tab.locator("body").innerText(), /Private message one|one-project/);
    assert.deepEqual(missing, []);
    assert.deepEqual(errors, []);
    console.log("PASS: two accounts, tab invalidation, header-bound SSE, ZIP and JSON, lazy empty workspace.");
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
