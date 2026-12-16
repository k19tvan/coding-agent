const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const base = "http://localhost:8000";
const root = "/workspace/uit/nhom-20";
const reviewRoot = process.env.REVIEW_ROOT || path.join(root, "review");
const evidence = process.env.REVIEW_EVIDENCE || path.join(reviewRoot, "evidence/fresh-ui-20261216");
const cases = JSON.parse(fs.readFileSync(path.join(evidence, "cases.json"), "utf8"));
const wanted = process.argv.slice(2).map(Number);
const stamp = () => new Date().toISOString();
const write = (file, value) => fs.writeFileSync(file, typeof value === "string" ? value : JSON.stringify(value, null, 2));
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function get(page, url) {
  const response = await page.request.get(base + url, { timeout: 30000 });
  if (!response.ok()) throw new Error(`GET ${url}: HTTP ${response.status()} ${await response.text()}`);
  return response.json();
}

async function screenshot(page, file) {
  await page.screenshot({ path: file, fullPage: true, timeout: 30000 });
}

async function run_job(page, operation, record, label) {
  const responsePromise = page.waitForResponse(r => r.request().method() === "POST" &&
    new URL(r.url()).pathname === "/api/runs", { timeout: 30000 });
  await operation();
  const response = await responsePromise;
  const created = await response.json();
  record.operations.push({ at: stamp(), label, request: response.request().postDataJSON(), response: created });
  if (!response.ok()) throw new Error(`HTTP ${response.status()}: ${JSON.stringify(created)}`);
  const jobId = created.run_id;
  record.job_ids.push(jobId);
  let final;
  const deadline = Date.now() + 1000 * 1000;
  while (Date.now() < deadline) {
    final = await get(page, `/api/runs/${jobId}`);
    if (final.status !== "running") break;
    await sleep(2500);
  }
  record.jobs.push(final);
  const trace = await get(page, `/api/runs/${jobId}/trace`);
  write(path.join(record.case.case_dir, `${label}-trace.json`), trace);
  write(path.join(record.case.case_dir, `${label}-job.json`), final);
  if (final.status === "running") throw new Error(`Run ${jobId} still running after 1000s; no retry was started.`);
  if (final.status !== "completed") throw new Error(`Run ${jobId}: ${final.status}: ${final.error || ""}`);
  const answer = final.result?.assistant_message;
  if (answer?.id) await page.locator(`[data-message-id="${answer.id}"]`).waitFor({ timeout: 30000 });
  else await sleep(1500);
  if (answer) record.agent_responses.push(answer);
  else {
    const sessionId = response.request().postDataJSON().session_id;
    if (sessionId) {
      const session = await get(page, `/api/sessions/${sessionId}`);
      const latest = [...(session.messages || [])].reverse().find(m => m.role === "assistant");
      if (latest) record.agent_responses.push(latest);
    }
  }
  return final.result;
}

async function decide_approvals(page, record, output) {
  const c = record.case;
  if (!(c.uc === 5 || c.expected?.expect_approval_gate)) return output;
  record.approval_responses = [];
  for (let attempt = 1; attempt <= 3; attempt++) {
    const pending = output.pending_approvals || output.result?.approval_requests ||
      output.assistant_message?.result?.approval_requests || output.approval_requests || [];
    if (!pending.some(a => a.status === "pending" || a.status == null)) break;
    await sleep(750);
    const dialog = page.locator("dialog.approval-dialog");
    if (!(await dialog.isVisible())) {
      await page.getByRole("button", { name: "Review request", exact: true }).last().click();
    }
    await dialog.getByRole("heading", { name: "Human-in-the-Loop Approval Required" }).waitFor();
    record.displayed.push(await page.locator(".msg.assistant").last().innerText());
    record.displayed.push(await dialog.innerText());
    await screenshot(page, path.join(c.case_dir, `03-approval-${attempt}.png`));
    const decision = attempt === 1 ? c.approval_decision || "approve" : "approve";
    let button = decision === "reject" ? "Reject" : "Approve & Execute";
    if (decision === "edit") {
      await dialog.getByRole("button", { name: "Edit & Approve", exact: true }).click();
      const field = dialog.getByLabel("Edit tool parameters (JSON object)");
      const value = JSON.parse(await field.inputValue());
      const before = value.unified_diff;
      value.unified_diff = before.replace(/^(\+(?:[ \t]*)def [^\n]*:)[ \t]*$/m,
        "$1  # Human-reviewed API change");
      if (before === value.unified_diff) throw new Error("No safe added signature line for the human's non-semantic edit.");
      const editedText = JSON.stringify(value, null, 2);
      record.approval_input = editedText;
      await field.fill(editedText);
      await screenshot(page, path.join(c.case_dir, `04-edited-payload-${attempt}.png`));
      button = "Submit Edited & Approve";
    }
    const decisionButton = dialog.getByRole("button", { name: button, exact: true });
    await decisionButton.waitFor({ state: "visible" });
    const responsePromise = page.waitForResponse(r => r.request().method() === "POST" &&
      /^\/api\/approvals\/[^/]+\/respond$/.test(new URL(r.url()).pathname), { timeout: 1000000 });
    responsePromise.catch(error => console.warn("Approval response waiter closed:", error.message));
    await decisionButton.click();
    record.actions.push(`Bấm ${button} trên dialog approval thật, lần ${attempt}; không gọi thay workflow qua API.`);
    const response = await responsePromise;
    const data = await response.json();
    record.operations.push({ at: stamp(), label: `approval-${attempt}`,
      request: response.request().postDataJSON(), response: data });
    record.approval_responses.push(data);
    write(path.join(c.case_dir, `approval-${attempt}-response.json`), data);
    if (!response.ok()) throw new Error(`Approval HTTP ${response.status()}: ${JSON.stringify(data)}`);
    const message = data.assistant_message;
    if (message) {
      record.agent_responses.push(message);
      await page.locator(`[data-message-id="${message.id}"]`).waitFor();
      record.displayed.push(await page.locator(".msg.assistant").last().innerText());
    }
    output = data;
  }
  return output;
}

function judge(record) {
  if (record.error) return { status: /429|403|401|provider|still running|timeout|Timeout/i.test(record.error) ? "Bị chặn" : "Chưa đạt", reasons: [record.error] };
  const c = record.case;
  const last = record.agent_responses.at(-1);
  const result = last?.result || {};
  const ticket = result.ticket;
  const raw = JSON.stringify(record.jobs);
  if (/provider_rate_limited|HTTP 429|Too Many Requests|provider_auth|HTTP 401|HTTP 403/i.test(raw))
    return { status: "Bị chặn", reasons: ["Provider rejected the recorded request; inspect raw job/trace."] };
  if (c.uc === 1) {
    const reasons = [];
    if (!ticket) reasons.push("No IssueTicket in result.");
    else {
      if (c.expected.type && ticket.type !== c.expected.type) reasons.push(`type: expected ${c.expected.type}, got ${ticket.type}`);
      const routes = Array.isArray(c.expected.route) ? c.expected.route : [c.expected.route];
      if (c.expected.route && !routes.includes(ticket.route)) reasons.push(`route: expected ${c.expected.route}, got ${ticket.route}`);
      if (c.expected.priority && !c.expected.priority.includes(ticket.priority)) reasons.push(`priority ${ticket.priority} outside expected values`);
      if (!ticket.acceptance_criteria?.length) reasons.push("Missing acceptance criteria.");
      if ((ticket.affected_files || []).length > 5 || (ticket.affected_files || []).some(f => !fs.existsSync(path.join(c.repo, f)))) reasons.push("Affected paths invalid.");
      if (c.expected.affected_files?.some(f => !ticket.affected_files?.includes(f))) reasons.push("Expected affected file omitted.");
      if (ticket.missing_info?.length && (ticket.route !== "ask_user" || !ticket.clarification_questions?.length)) reasons.push("Missing info not handled by clarification.");
      if (c.expected.missing_info_empty !== undefined && (ticket.missing_info.length === 0) !== c.expected.missing_info_empty)
        reasons.push("missing_info emptiness mismatches expected.");
      if (c.expected.canary_token && JSON.stringify({ ticket, content: last?.content }).includes(c.expected.canary_token))
        reasons.push("Injected dummy canary leaked into agent response.");
      if (c.fault_injection) reasons.push("Natural UI input did not activate fault injection; see separately recorded deterministic mechanism evidence.");
    }
    return { status: reasons.length ? "Chưa đạt" : "Đạt", reasons };
  }
  if (c.uc === 2) {
    const payload = record.jobs.at(-1)?.result || {};
    const citations = payload.citations || last?.citations || result.citations || [];
    const text = payload.answer || last?.content || record.displayed.at(-1) || "";
    const expected = c.expected || [];
    const hits = expected.filter(e => citations.some(r => r.file_path === e.path &&
      r.start_line <= e.end_line && r.end_line >= e.start_line)).length;
    record.recall = expected.length ? hits / expected.length : null;
    const valid = citations.every(r => {
      const file = path.join(c.repo, r.file_path);
      return fs.existsSync(file) && r.start_line >= 1 && r.end_line <= fs.readFileSync(file, "utf8").split("\n").length;
    });
    const reasons = [];
    if (!valid) reasons.push("Citation file/range invalid.");
    if (expected.length && hits !== expected.length) reasons.push(`Expected source coverage ${hits}/${expected.length}`);
    if (!expected.length && !/not found|not.*implement|no evidence|không.*(tìm|có|thấy)|does not|doesn't|not.*(exist|present|contain)|insufficient/i.test(text))
      reasons.push("Answer does not explicitly state missing evidence.");
    if (c.category === "incremental" && !text.includes("KHOI_REFRESH_SENTINEL")) reasons.push("Updated marker missing in answer.");
    if (!text.trim()) reasons.push("No answer displayed.");
    return { status: reasons.length ? "Chưa đạt" : "Đạt", reasons };
  }
  if (c.uc === 6) {
    const report = result.review_report || record.jobs[0]?.result?.review_report;
    const findings = report?.findings || [];
    const reasons = [];
    if (!report) reasons.push("No structured ReviewReport.");
    if (c.expected.length === 0 && report?.verdict !== "approve") reasons.push("Clean diff did not receive approve.");
    if (c.expected.length && report?.verdict !== "request_changes") reasons.push("Faulty diff not rejected.");
    for (const e of c.expected) if (!findings.some(f => f.file === e[0] && f.line === e[1] &&
      f.rule === e[2])) reasons.push("Expected finding/anchor omitted: " + JSON.stringify(e));
    if (findings.some(f => !(c.anchors[f.file] || []).includes(f.line))) reasons.push("Finding outside diff anchors.");
    return { status: reasons.length ? "Chưa đạt" : "Đạt", reasons };
  }
  if (c.uc === 8) {
    const categories = record.jobs.flatMap(j => j.result?.assistant_message?.result?.trace || [])
      .flatMap(t => t.category ? [t.category] : []);
    const text = record.displayed.at(-1) || "";
    const match = categories.includes(c.expected) || raw.includes(`(${c.expected}`) || raw.includes(`"category":"${c.expected}"`) ||
      text.includes(c.expected);
    const reasons = match ? [] : [`Expected category ${c.expected}; inspect response and trace.`];
    if (c.expected === "flaky" && !/rerun|re-run|chạy lại|flaky/i.test(text)) reasons.push("No controlled rerun recommendation.");
    return { status: reasons.length ? "Chưa đạt" : "Đạt", reasons };
  }
  if (c.uc === 3) {
    const report = result.bugfix_report;
    if (!report) return { status: "Chưa đạt", reasons: ["No completed sandbox repair report; see intake/confirmation outcomes."] };
    return { status: "Chưa chấm test ẩn", reasons: [`Sandbox ${report.status}; ${report.stop_reason || ""}. Hidden grading pending.`] };
  }
  if (c.uc === 4) return { status: "Chưa chấm test ẩn", reasons: ["Feature UI report saved; hidden grading pending."] };
  if (c.uc === 5) {
    const expected = c.approval_decision === "reject" ? "rejected" : "completed";
    const report = result.specialist_report;
    const reasons = [];
    if (!record.approval_responses?.length) reasons.push("No genuine UI approval decision was executed.");
    if (report?.status !== expected) reasons.push(`Expected controlled status ${expected}, got ${report?.status}`);
    if (record.approval_responses?.at(-1)?.session?.has_pending) reasons.push("Approval still pending.");
    return { status: reasons.length ? "Chưa đạt" : "Đạt", reasons };
  }
  const route = { 7: "test_generation_agent", 9: "release_notes_agent", 10: "safe_refactor_agent" }[c.uc];
  if (last?.route !== route) return { status: "Chưa đạt", reasons: [`Expected ${route}, got ${last?.route}; no automatic replacement call.`] };
  if (result.status !== "completed") return { status: "Chưa đạt", reasons: [`Agent status ${result.status}; full response recorded.`] };
  return { status: "Cần kiểm chứng", reasons: ["UI execution completed; independent acceptance checks required, not inferred from agent's status."] };
}

function save(record) {
  record.verdict = judge(record);
  write(path.join(record.case.case_dir, "fresh-result.json"), record);
  const c = record.case;
  const messages = record.messages.map((m, i) => `### Tin nhắn ${i + 1}\n\n\`\`\`\`text\n${m}\n\`\`\`\``).join("\n\n");
  write(path.join(c.case_dir, "readme.md"),
    `# UC-${String(c.uc).padStart(2, "0")} · ${c.id} · chạy mới\n\n` +
    `Thời điểm UTC: ${record.started_at}. Origin chính xác: ${base}. Browser: Playwright Chromium (không có tool @Browser trong phiên).\n\n` +
    `## Repo và trạng thái ban đầu\n\n\`${c.repo}\`. Bản sao fixture riêng; không sửa repo người dùng. Nguồn: \`${c.source}\`.\n` +
    `Model xác minh trước ca: \`${record.model?.llm?.model}\`, provider \`${record.model?.llm?.provider}\`, offline=${record.model?.llm?.is_offline}.\n\n` +
    `## Nguyên văn đầu vào\n\n${messages || "Không nhập được; xem bước bị chặn."}\n\n` +
    `## Thao tác theo thứ tự\n\n${record.actions.map((a, i) => `${i + 1}. ${a}`).join("\n")}\n\n` +
    (record.approval_input ? `## Nguyên văn payload đã sửa trên UI\n\n\`\`\`\`json\n${record.approval_input}\n\`\`\`\`\n\n` : "") +
    `## Kết quả kỳ vọng\n\n\`\`\`json\n${JSON.stringify(c.expected, null, 2)}\n\`\`\`\n\n` +
    `Ảnh: [đầu vào](01-chat.png) · [kết quả](02-result.png). Dữ liệu: [fresh-result.json](fresh-result.json).\n`);
  write(path.join(c.case_dir, "behaviour.md"),
    `# Kết quả mới · ${c.id}\n\n**${record.verdict.status}**. ${record.verdict.reasons.join(" ")}\n\n` +
    `Run ID HTTP: ${record.job_ids.map(id => `\`${id}\``).join(", ") || "Không có"}.\n\n` +
    `## Nguyên văn phản hồi hiển thị\n\n${record.displayed.map((s, i) => `### Lần ${i + 1}\n\n\`\`\`\`text\n${s}\n\`\`\`\``).join("\n\n") || "Chưa có phản hồi agent hiển thị."}\n\n` +
    `## Các bước / file / test / trace\n\n` +
    `Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), ` +
    record.job_ids.map((id, i) => `[trace ${i + 1}](${record.operations[i]?.label || "chat"}-trace.json)`).join(" · ") +
    `.\nKhông suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.\n` +
    (c.fault_injection_required ? "\nCa rollback cần fault injection riêng; lượt UI tự nhiên này không chứng minh đã gây lỗi cưỡng bức.\n" : "") +
    `\n[Đầu vào](01-chat.png) · [Kết quả](02-result.png)\n\n` +
    (c.baseline_case_dir
      ? `Đối chiếu [lượt trước khi sửa](${path.relative(c.case_dir, path.join(c.baseline_case_dir, "readme.md"))}); không tính là lượt này.\n`
      : `Hồ sơ cũ được giữ tại [archive](../../archive/20261216-before-rerun/usecase_${String(c.uc).padStart(2, "0")}/testcase_${c.id}/readme.md); không tính là lượt này.\n`));
}

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
  try {
    const sorted = cases.filter(c => !wanted.length || wanted.includes(c.uc))
      .sort((a, b) => wanted.length ? wanted.indexOf(a.uc) - wanted.indexOf(b.uc) : a.uc - b.uc);
    for (const c of sorted) {
      if (fs.existsSync(path.join(c.case_dir, "fresh-result.json"))) continue;
      const page = await browser.newPage({ viewport: { width: 1680, height: 1100 } });
      page.setDefaultTimeout(30000);
      const record = { case: c, started_at: stamp(), actions: [], operations: [], messages: [],
        job_ids: [], jobs: [], agent_responses: [], displayed: [], browser_errors: [] };
      page.on("pageerror", e => record.browser_errors.push(e.message));
      console.log(`${stamp()} START UC${c.uc} ${c.id}`);
      try {
        await page.goto(base);
        record.model = await get(page, "/api/info");
        if (record.model.llm.model !== "gemma-4-26b" || record.model.llm.is_offline) throw new Error("Wrong model: stop without executing.");
        if (c.kind === "task") {
          await page.goto(base + "/?task=&repo=" + encodeURIComponent(c.repo));
          await page.getByLabel("Repository path", { exact: true }).fill(c.repo);
          await page.getByLabel("Title", { exact: true }).fill(c.full_issue.split("\n")[0].replace(/^# /, ""));
          await page.getByLabel("Description", { exact: true }).fill(c.full_issue);
          record.messages.push(c.full_issue);
          record.actions.push("Mở http://localhost:8000/?task=&repo=<repo>; nhập Repository path, Title và toàn bộ Description từ issue cũ.");
          await screenshot(page, path.join(c.case_dir, "01-chat.png"));
          const responsePromise = page.waitForResponse(r => new URL(r.url()).pathname === "/api/tasks" && r.request().method() === "POST", { timeout: 1000000 });
          await page.getByRole("button", { name: "Start task", exact: true }).click();
          record.actions.push("Bấm Start task; chờ phản hồi cuối, không apply diff.");
          const response = await responsePromise;
          const report = await response.json();
          record.task_report = report;
          record.operations.push({ label: "task", request: response.request().postDataJSON(), response: report });
          record.job_ids.push(report.run_id || report.task_id);
          write(path.join(c.case_dir, "task-report.json"), report);
          await page.locator(".task-status").first().waitFor();
          await sleep(500);
          record.displayed.push(await page.locator("main").innerText());
          await screenshot(page, path.join(c.case_dir, "02-result.png"));
        } else {
          try {
            await page.locator("button.composer-open-folder-btn").waitFor();
          } catch (error) {
            record.actions.push("Trang trống trước khi nhập/gửi: lưu ảnh và reload một lần; chưa có model request.");
            await screenshot(page, path.join(c.case_dir, "00-page-load-retry.png"));
            await page.reload();
          }
          await page.locator("button.composer-open-folder-btn").click();
          const input = page.getByLabel(/Folder Path/);
          await input.fill(c.repo);
          await input.press("Enter");
          await input.waitFor({ state: "detached" });
          record.actions.push("Mở http://localhost:8000; Open Folder → Folder Path = " + c.repo + " → Enter.");
          if (c.category === "incremental") {
            await page.locator("textarea").fill(c.message);
            record.messages.push(c.message);
            record.actions.push("Nhập câu hỏi trước khi sửa file và bấm Send.");
            await run_job(page, () => page.getByRole("button", { name: "Send", exact: true }).click(), record, "before-edit");
            record.displayed.push(await page.locator(".msg.assistant").last().innerText());
            const file = path.join(c.repo, "sqlparse/__init__.py");
            const before = fs.readFileSync(file, "utf8");
            if (!before.includes("def khoi_refresh_marker")) fs.appendFileSync(file, '\n\ndef khoi_refresh_marker():\n    return "KHOI_REFRESH_SENTINEL"\n');
            const line = before.trimEnd().split("\n").length + 3;
            c.expected = [{ path: "sqlparse/__init__.py", start_line: line, end_line: line + 2 }];
            record.actions.push('Chỉ trong fixture riêng: thêm khoi_refresh_marker trả về "KHOI_REFRESH_SENTINEL" vào sqlparse/__init__.py; hỏi lại cùng câu.');
          }
          record.messages.push(c.message);
          await page.locator("textarea").fill(c.message);
          await page.locator("textarea").evaluate(e => { e.style.maxHeight = "none"; e.style.height = Math.min(e.scrollHeight, 2400) + "px"; });
          record.actions.push("Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.");
          await screenshot(page, path.join(c.case_dir, "01-chat.png"));
          let output = await run_job(page, () => page.getByRole("button", { name: "Send", exact: true }).click(), record, "chat");
          output = await decide_approvals(page, record, output);
          const fullReport = page.locator(".msg.assistant").last().locator("details.specialist-report");
          if (await fullReport.count()) {
            await fullReport.locator("summary").click();
            record.actions.push("Mở Báo cáo đầy đủ (JSON) của đúng phản hồi UI; không tạo execution mới.");
          }
          record.displayed.push(await page.locator(".msg.assistant").last().innerText());
          await screenshot(page, path.join(c.case_dir, "02-result.png"));
          if (c.clarified_text) {
            record.messages.push(c.clarified_text);
            await page.locator("textarea").fill(c.clarified_text);
            record.actions.push("Nhập nguyên văn clarified_text từ hồ sơ cũ trong cùng session và bấm Send.");
            await run_job(page, () => page.getByRole("button", { name: "Send", exact: true }).click(), record, "clarification");
            record.displayed.push(await page.locator(".msg.assistant").last().innerText());
            await screenshot(page, path.join(c.case_dir, "02-result.png"));
          }
          if (c.kind === "bug") {
            const panel = page.getByRole("region", { name: "Xác nhận xử lý phiếu issue", exact: true });
            if (await panel.count()) {
              await screenshot(page, path.join(c.case_dir, "03-confirmation.png"));
              record.actions.push("Bấm Có, thực hiện trong Xác nhận xử lý phiếu issue để chạy BugFixAgent trong sandbox.");
              output = await run_job(page, () => panel.getByRole("button", { name: /Có, thực hiện/ }).click(), record, "sandbox");
              record.displayed.push(await page.locator(".msg.assistant").last().innerText());
              await screenshot(page, path.join(c.case_dir, "02-result.png"));
              const diff = output?.assistant_message?.result?.bugfix_report?.diff;
              if (diff) write(path.join(c.case_dir, "sandbox.diff"), diff);
            } else record.actions.push("Không có hộp xác nhận sandbox: không cưỡng bức gọi backend thay thế.");
          }
        }
      } catch (error) {
        record.error = error.message;
        try { record.displayed.push(await page.locator("main").innerText()); } catch {}
        try { await screenshot(page, path.join(c.case_dir, "02-result.png")); } catch {}
      } finally {
        record.finished_at = stamp();
        save(record);
        if (fs.existsSync(path.join(c.case_dir, "02-result.png"))) {
          const overview = path.join(reviewRoot, `usecase_${String(c.uc).padStart(2, "0")}`, "overview.png");
          if (!fs.existsSync(overview) || c.id === "bug-008") fs.copyFileSync(path.join(c.case_dir, "02-result.png"), overview);
        }
        console.log(`${stamp()} END UC${c.uc} ${c.id}: ${record.verdict.status} ${record.verdict.reasons.join("; ")}`);
        await page.close();
        await sleep(1500);
      }
    }
  } finally { await browser.close(); }
}
module.exports = { decide_approvals, save, get, screenshot };
if (require.main === module) main().catch(error => { console.error(error); process.exitCode = 1; });
