/* Real UC-03 graph with scripted model/tools, relayed from CLI process to browser. */
const assert = require("node:assert/strict");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const runtime = process.env.DEMO_RUNTIME;
const url = process.env.DEMO_URL || "http://127.0.0.1:18120";
process.env.PLAYWRIGHT_BROWSERS_PATH = path.join(runtime, "cache/ms-playwright");
const { chromium } = require(path.join(runtime, "browser-test/node_modules/playwright"));
const harness = `
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from tests.unit.test_bugfix_agent import make_agent, request_data
from agent_system.core.trace import TraceRecorder
from agent_system.interfaces.jobs import observe_repair

with TemporaryDirectory(prefix="monitor-case-") as directory:
    request = request_data.__wrapped__(Path(directory))
    agent, backend, context = make_agent(request)
    locate = context.locate

    def pause_for_reload(*args, **kwargs):
        time.sleep(3)
        return locate(*args, **kwargs)

    context.locate = pause_for_reload
    trace = TraceRecorder("BROWSER_RUN_ID")
    def run():
        input()
        return agent.run(request, trace)
    observe_repair(trace.run_id, "mechanism-fixture", run)
`;

(async () => {
  const browser = await chromium.launch();
  const id = require("node:crypto").randomUUID();
  const worker = spawn("python", ["-u", "-c", harness.replace("BROWSER_RUN_ID", id)], {
    cwd: path.resolve(__dirname, "../backend"), stdio: ["pipe", "pipe", "inherit"],
  });
  const closed = once(worker, "exit");
  try {
    await Promise.race([once(worker.stdout, "data"), closed.then(() => { throw Error("Repair fixture worker exited early"); })]);
    const page = await browser.newPage();
    await page.addInitScript(() => {
      // Timestamp render completion in the browser for actual bugfix node announcements.
      const original = EventSource.prototype.addEventListener;
      window.observedRepair = [];
      EventSource.prototype.addEventListener = function (type, listener, options) {
        if (type !== "trace") return original.call(this, type, listener, options);
        return original.call(this, type, event => {
          listener(event);
          const step = JSON.parse(event.data);
          if (step.step !== "bugfix_step" || step.node !== "locate") return;
          const check = () => {
            if (document.querySelector(".run-current")?.textContent?.toLowerCase() === "locate") {
              window.observedRepair.push(Date.now() - Date.parse(step.ts));
            } else if (Date.now() - Date.parse(step.ts) < 1500) requestAnimationFrame(check);
          };
          requestAnimationFrame(check);
        }, options);
      };
    });
    await page.goto(url + "/?run=" + id);
    await page.getByRole("status").filter({ hasText: "Run start" }).waitFor();
    worker.stdin.end("start\n");
    await page.waitForFunction(() => window.observedRepair.length > 0);
    const [delay] = await page.evaluate(() => window.observedRepair);
    assert.ok(delay >= 0 && delay <= 1000, "Locate render delay " + delay);
    await page.screenshot({ path: path.join(runtime, "logs/khoi-final-uc03-live.png") });
    await page.reload();
    await page.getByText("Bug fix · success", { exact: true }).waitFor();
    const [exitCode] = await closed;
    assert.equal(exitCode, 0);
    console.log(JSON.stringify({ status: "passed", fixture: "UC-03 agent with scripted model/tools",
      measured_node: "locate", delay_ms: delay, reload_recovery: true }));
  } finally {
    worker.kill();
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
