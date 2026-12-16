const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const base = "http://localhost:8000";
const root = "/workspace/uit/nhom-20";
const folder = path.join(root, "review/usecase_04/testcase_memory-browser");
fs.mkdirSync(folder, { recursive: true });
const repo = path.join(__dirname, "fresh-review-workspaces/memory-browser");
const key = "python_naming";
const value = "All new production functions in this repository must have names starting with memo_. Pytest test functions keep test_ names. Never print; return values instead.";
const message = "Add a pure greeting function to helpers.py. Given a person's name, return 'Hello, NAME!'. Reject blank names with ValueError. Add pytest tests and run them. Preserve the existing baseline test.";
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const out = { repo, key, value, message, started_at: new Date().toISOString(), actions: [], operations: [] };
const save = () => fs.writeFileSync(path.join(folder, "fresh-memory.json"), JSON.stringify(out, null, 2));
async function shot(page, name) { await page.screenshot({ path: path.join(folder, name), fullPage: true }); }

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
  try {
    let page = await browser.newPage({ viewport: { width: 1680, height: 1100 } });
    page.on("response", async response => {
      if (new URL(response.url()).pathname === "/api/memory" && response.request().method() !== "GET")
        out.operations.push({ request: response.request().postData(), method: response.request().method(), status: response.status(), response: await response.json() });
    });
    await page.goto(base + "/?memory=" + encodeURIComponent(repo));
    await page.getByText("No conventions saved for this repository.").waitFor();
    await page.getByLabel("Key", { exact: true }).fill(key);
    await page.getByLabel("Value", { exact: true }).fill(value);
    await shot(page, "01-chat.png");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page.getByRole("button", { name: "Delete " + key, exact: true }).waitFor();
    out.actions.push("Open exact localhost memory UI for isolated fixture; enter Key and Value; Save.");
    await shot(page, "03-memory-saved.png");
    await page.getByRole("button", { name: "Delete " + key, exact: true }).click();
    await page.getByText("No conventions saved for this repository.").waitFor();
    out.actions.push("Click Delete python_naming; observe empty conventions; reload to verify deletion is persistent.");
    await page.reload();
    await page.getByText("No conventions saved for this repository.").waitFor();
    await shot(page, "04-memory-deleted.png");
    await page.getByLabel("Key", { exact: true }).fill(key);
    await page.getByLabel("Value", { exact: true }).fill(value);
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page.getByRole("button", { name: "Delete " + key, exact: true }).waitFor();
    await page.close();
    out.actions.push("Re-save convention for the subsequent new browser session, then close the first page.");
    save();
    const manifest = JSON.parse(fs.readFileSync(path.join(root, "review/evidence/fresh-ui-20261216/cases.json")));
    const deadline = Date.now() + 4 * 3600000;
    while (manifest.some(c => !fs.existsSync(path.join(c.case_dir, "fresh-result.json")))) {
      if (Date.now() > deadline) throw new Error("Main UI cases still running; new LLM call not started.");
      await sleep(15000);
    }
    page = await browser.newPage({ viewport: { width: 1680, height: 1100 } });
    out.model = await (await page.request.get(base + "/api/info")).json();
    if (out.model.llm.model !== "gemma-4-26b" || out.model.llm.is_offline) throw new Error("Wrong model.");
    await page.goto(base + "/?task=&repo=" + encodeURIComponent(repo));
    await page.getByLabel("Repository path", { exact: true }).fill(repo);
    await page.getByLabel("Title", { exact: true }).fill("Add greeting helper");
    await page.getByLabel("Description", { exact: true }).fill(message);
    await shot(page, "05-new-session-input.png");
    const responsePromise = page.waitForResponse(r => r.request().method() === "POST" && new URL(r.url()).pathname === "/api/tasks", { timeout: 1000000 });
    await page.getByRole("button", { name: "Start task", exact: true }).click();
    out.actions.push("New browser page → Feature tasks → submit Title and Description above WITHOUT repeating the saved naming convention → Start task.");
    const response = await responsePromise;
    out.task = await response.json();
    out.request = response.request().postDataJSON();
    await page.locator(".task-status").first().waitFor();
    out.displayed = await page.locator("main").innerText();
    await shot(page, "02-result.png");
    save();
  } catch (error) {
    out.error = error.message;
    save();
  } finally {
    fs.writeFileSync(path.join(folder, "done.json"), JSON.stringify({ at: new Date().toISOString(), error: out.error }));
    await browser.close();
  }
})();
