/* Run against the frontend preview, with or without account workspaces. Only the API is stubbed to hold the live state. */
const assert = require("node:assert/strict");
const path = require("node:path");
const runtime = process.env.DEMO_RUNTIME;
process.env.PLAYWRIGHT_BROWSERS_PATH = path.join(runtime, "cache/ms-playwright");
const { chromium } = require(path.join(runtime, "browser-test/node_modules/playwright"));

const llm = { step: "llm_request", provider: "openai_compatible", model: "gemma-4-26b" };
const trace = [
  { step: "rag_dense_ranking", model: "Qwen/Qwen3-Embedding-0.6B", dimensions: 1024, embedded_chunks: 98 },
  llm,
  { step: "llm_response", duration_ms: 5400 },
  { step: "rag_batch", number: 1, sources: 86 },
  llm,
];

const completed = [
  ...trace,
  { step: "llm_error", error: "Timeout" },
  { step: "retry", next_attempt: 2 },
  ...Array.from({ length: 6 }, (_, i) => ({ step: "rag_batch", number: i + 2, sources: 10 })),
  { step: "retry_exhausted", errors: ["Timeout"] },
];

async function checkTheme(page, panel, theme) {
  await page.locator(`html[data-theme="${theme}"] ${panel} .agy-step-raw`).first().waitFor();
  const checks = await page.locator(panel).evaluate(root => {
    // Composite tinted badges over the row before calculating text contrast.
    const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
    function luminance(layers) {
      ctx.clearRect(0, 0, 1, 1);
      for (const color of layers) {
        ctx.fillStyle = color;
        ctx.fillRect(0, 0, 1, 1);
      }
      const [r, g, b] = Array.from(ctx.getImageData(0, 0, 1, 1).data, v => {
        const c = v / 255;
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    }
    return Array.from(root.querySelectorAll(
      ".run-live-head strong, .run-current, .run-detail, .live-elapsed, .agy-step-title, " +
      ".agent-trace-err, .trace-show-more, " +
      ".agy-step-detail, .agy-step-time, .agy-step-raw code, .agy-kind-badge, .agy-step-icon"
    ), el => {
      const layers = [];
      for (let node = el; node && node !== root.parentElement; node = node.parentElement) {
        layers.unshift(getComputedStyle(node).backgroundColor);
      }
      const bg = luminance(layers);
      const fg = luminance([...layers, getComputedStyle(el).color]);
      const contrast = (Math.max(bg, fg) + 0.05) / (Math.min(bg, fg) + 0.05);
      return { name: el.className || el.tagName, bg, contrast };
    });
  });
  for (const { name, bg, contrast } of checks) {
    const label = `${panel} ${theme} ${name}`;
    assert.equal(bg < 0.5, theme === "dark", label + " background");
    assert.ok(contrast >= (name.includes("agy-step-icon") ? 3 : 4.5), `${label} contrast ${contrast.toFixed(2)}`);
  }
}

(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(8000);
    let done = false;
    const session = { id: "demo", title: "Review", repo_path: "workspace", messages: [] };
    await page.route("**/api/**", route => {
      const request = route.request();
      const url = new URL(request.url()).pathname;
      const reply = json => route.fulfill({ json });
      if (url === "/api/auth/me") return reply({ user: { id: "demo", name: "Tester", email: "test@example.com" } });
      if (url === "/api/workspace") return route.fulfill({ status: 204 });
      if (url === "/api/info") return reply({ llm, default_repo_path: session.repo_path });
      if (url === "/api/sessions") return reply(request.method() === "POST" ? session : { sessions: [] });
      if (url === "/api/sessions/demo") return reply({ ...session, messages: [
        { id: "answer", role: "assistant", content: "Timeout", route: "rag_agent", result: { trace: completed, status: "failed" } },
      ] });
      if (url.endsWith("/events")) return route.abort();
      if (url.endsWith("/trace")) return reply({ trace });
      if (url.startsWith("/api/runs")) return reply({ run_id: "demo", status: done ? "completed" : "running", result: {} });
      return reply({});
    });
    await page.goto(process.env.DEMO_URL || "http://127.0.0.1:18121");
    await page.locator("textarea").fill("/ask Thư mục đó nói về vấn đề gì");
    await page.getByRole("button", { name: "Send", exact: true }).click();
    for (const panel of [".run-live", ".agy-trace"]) {
      if (panel === ".agy-trace") {
        await page.locator(".agy-trace-toggle").click();
        await page.getByRole("tab", { name: "Step Tree" }).click();
        await page.locator(".trace-show-more").waitFor();
      }
      await page.locator(`${panel} .agy-step-head`).first().click();
      for (const theme of ["dark", "light"]) {
        await page.getByRole("button", { name: /Switch to (Light|Dark) Mode/ }).click();
        await page.locator(`${panel} .agy-step-head`).first().hover();
        await checkTheme(page, panel, theme);
      }
      done = true;
    }
    done = false;
    await page.getByRole("button", { name: "Switch to Dark Mode" }).click();
    await page.goto(new URL("?run=demo", page.url()).href);
    await page.locator(".run-live .agy-step-head").first().click();
    await checkTheme(page, ".run-live", "dark");
    console.log("PASS: live activity, completed Step Tree and standalone run monitor respect theme preferences.");
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
