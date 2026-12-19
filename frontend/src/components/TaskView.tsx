import { useEffect, useRef, useState, type FormEvent } from "react";
import * as api from "../api";
import { currentAccountId, rememberRepo } from "../authContext";
import type { FeatureTaskReport } from "../types";
import { DiffViewer } from "./DiffViewer";

const statusLabels = {
  running: "Running",
  completed: "Completed",
  failed: "Failed",
  blocked: "Blocked",
  needs_user: "Needs approval",
};

const stepLabels = { todo: "Pending", doing: "In progress", done: "Done", failed: "Failed" };
const taskIdPattern = "[A-Za-z0-9_-]{1,64}";

function taskLink(id: string, repo: string, sessionId = "") {
  const params = new URLSearchParams(currentAccountId() ? { task: id } : { task: id, repo });
  if (sessionId) params.set("session", sessionId);
  return `?${params}`;
}

export function TaskView({
  initialId,
  initialRepo,
  initialSessionId = "",
}: {
  initialId: string;
  initialRepo: string;
  initialSessionId?: string;
}) {
  const sessionId = initialSessionId.trim();
  const backHref = sessionId ? `./?${new URLSearchParams({ session: sessionId })}` : "./";
  const [id, setId] = useState(initialId);
  const [openId, setOpenId] = useState("");
  const [repo, setRepo] = useState(initialRepo);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [report, setReport] = useState<FeatureTaskReport | null>(null);
  const [operation, setOperation] = useState<"start" | "resume" | null>(null);
  const [applyAction, setApplyAction] = useState<"apply" | "revert" | null>(null);
  const [confirmingApply, setConfirmingApply] = useState(false);
  const [appliedBackupId, setAppliedBackupId] = useState<string | null>(null);
  const [applyNotice, setApplyNotice] = useState("");
  const [loading, setLoading] = useState(Boolean(initialId));
  const [error, setError] = useState("");
  const [readError, setReadError] = useState("");
  const poll = useRef<AbortController | null>(null);
  const waiting = operation !== null || report?.status === "running";

  useEffect(() => {
    if (!id) return;
    const controller = new AbortController();
    poll.current = controller;
    let timer: ReturnType<typeof setTimeout>;
    const read = async () => {
      try {
        const saved = await api.getFeatureTask(id, controller.signal);
        if (controller.signal.aborted) return;
        setReport(saved);
        if (saved.applied_backup_id) setAppliedBackupId(saved.applied_backup_id);
        setReadError("");
      } catch (reason) {
        if (controller.signal.aborted) return;
        // A task may be copying its input before its first checkpoint is saved.
        if (!operation) setReadError(reason instanceof Error ? reason.message : String(reason));
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
          if (waiting) timer = setTimeout(() => void read(), 1200);
        }
      }
    };
    // Give a new task time to initialize its first checkpoint before polling it.
    if (operation === "start") timer = setTimeout(() => void read(), 1200);
    else void read();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [id, operation, waiting]);

  async function run(next: "start" | "resume", taskId: string) {
    setError("");
    setApplyNotice("");
    setConfirmingApply(false);
    setOperation(next);
    try {
      const result = await (next === "start"
        ? api.createFeatureTask({
            task_id: taskId,
            title: title.trim(),
            description: description.trim(),
            repo_path: repo.trim(),
            session_id: sessionId || undefined,
          })
        : api.resumeFeatureTask(taskId, sessionId || undefined));
      // Discard an in-flight poll so it cannot replace the final action response.
      poll.current?.abort();
      setReport(result);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setOperation(null);
    }
  }

  async function applyChanges() {
    if (!id || applyAction || operation) return;
    setError("");
    setApplyNotice("");
    setApplyAction("apply");
    try {
      const targetRepo = (report?.repo_path || repo).trim();
      const res = await api.applyFeatureTask(id, {
        confirmed: true,
        repo_path: targetRepo || undefined,
        session_id: sessionId || undefined,
      });
      setAppliedBackupId(res.backup_id);
      setConfirmingApply(false);
      setApplyNotice(
        `Đã áp dụng thay đổi vào ${res.repo_path} (${res.files.length} tệp: ${res.files.join(", ")}).`
        + (sessionId ? " Đã lưu lịch sử vào phiên chat hiện tại." : ""),
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setApplyAction(null);
    }
  }

  async function revertChanges() {
    if (!id || !appliedBackupId || applyAction || operation) return;
    setError("");
    setApplyNotice("");
    setApplyAction("revert");
    try {
      const res = await api.revertFeatureTask(id, appliedBackupId, sessionId || undefined);
      setAppliedBackupId(null);
      setApplyNotice(
        `Đã hoàn tác ${res.files.length} tệp về trạng thái trước khi áp dụng (${res.files.join(", ")}).`,
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setApplyAction(null);
    }
  }

  function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!title.trim() || !repo.trim() || operation) return;
    const taskId = `task-${Array.from(crypto.getRandomValues(new Uint32Array(3)), n => n.toString(16).padStart(8, "0")).join("")}`;
    rememberRepo(repo.trim());
    history.replaceState(null, "", taskLink(taskId, repo.trim(), sessionId));
    setId(taskId);
    void run("start", taskId);
  }

  const plan = report?.plan;
  const done = plan?.steps.filter(step => step.status === "done").length ?? 0;
  const resumable = report?.status === "blocked" || report?.status === "running";
  const canApply = Boolean(
    report?.diff
    && !resumable
    && (report.status === "completed" || report.status === "needs_user"),
  );
  const targetRepo = (report?.repo_path || repo).trim();

  return (
    <main className="run-monitor task-view">
      <header>
        <a className="workflow-back" href={backHref}>Back to chat</a>
        <h1>Feature tasks</h1>
        {id && <p className="task-id"><code>{id}</code> <a href={taskLink("", repo, sessionId)}>New task</a></p>}
      </header>

      {!id && <div className="task-forms">
        <form className="workflow-card" onSubmit={start}>
          <h2>Start a task</h2>
          <label>Repository path<input value={repo} onChange={event => setRepo(event.target.value)} required /></label>
          <label>Title<input value={title} onChange={event => setTitle(event.target.value)} required /></label>
          <label>Description<textarea rows={3} value={description} onChange={event => setDescription(event.target.value)} /></label>
          <button className="workflow-primary" type="submit" disabled={!repo.trim() || !title.trim()}>Start task</button>
        </form>
        <form className="workflow-card" onSubmit={event => {
          event.preventDefault();
          rememberRepo(repo.trim());
          window.location.assign(taskLink(openId.trim(), repo, sessionId));
        }}>
          <h2>Open a saved task</h2>
          <label>Task ID<input value={openId} onChange={event => setOpenId(event.target.value)} pattern={taskIdPattern} required /></label>
          <button type="submit">Open task</button>
        </form>
      </div>}

      {(error || readError) && <p role="alert" className="workflow-error">{error || readError}</p>}
      {loading && !report && <p role="status">Loading checkpoint…</p>}
      {operation && <p role="status">{operation === "start" ? "Starting feature task…" : "Resuming from checkpoint…"}</p>}

      {report && <section className="workflow-card">
        <div className="workflow-heading">
          <h2>{plan?.goal ?? "Task status"}</h2>
          <span className={`task-status is-${report.status}`}>{statusLabels[report.status]}</span>
        </div>
        {report.detail && <p>{report.detail}</p>}
        {plan && <>
          {plan.constraints.length > 0 && <div>
            <h3>Constraints</h3>
            <ul>{plan.constraints.map((constraint, i) => <li key={i}>{constraint}</li>)}</ul>
          </div>}
          <div>
            <h3>Acceptance criteria</h3>
            <ul>{plan.acceptance_criteria.map((criterion, i) => <li key={i}>{criterion}</li>)}</ul>
          </div>
          <div>
            <div className="workflow-heading">
              <h3>Plan steps</h3><span>{done} of {plan.steps.length} done</span>
            </div>
            <progress aria-label="Completed plan steps" value={done} max={plan.steps.length} />
            <ol className="task-steps">
              {plan.steps.map(step => (
                <li key={step.id}>
                  <div className="workflow-heading">
                    <strong>{step.title}</strong>
                    <span className={`task-status is-${step.status}`}>{stepLabels[step.status]}</span>
                  </div>
                  {step.files.length > 0 && <p><code>{step.files.join(", ")}</code></p>}
                  {step.result && <p>{step.result}</p>}
                </li>
              ))}
            </ol>
          </div>
          {Object.keys(plan.conventions).length > 0 && <details>
            <summary>Repository conventions used</summary>
            <dl>{Object.entries(plan.conventions).map(([key, value]) => (
              <div key={key}><dt><code>{key}</code></dt><dd>{value}</dd></div>
            ))}</dl>
          </details>}
        </>}
        {resumable && <button className="workflow-primary" type="button" disabled={Boolean(operation)} onClick={() => void run("resume", id)}>
          Resume task
        </button>}
        {!resumable && report.next_steps.length > 0 && <ul>{report.next_steps.map(step => <li key={step}>{step}</li>)}</ul>}
      </section>}

      {report?.diff && <section className="workflow-card task-diff">
        <div className="workflow-heading">
          <h2>Task changes</h2>
          {canApply && <div className="task-actions">
            {!appliedBackupId && !confirmingApply && (
              <button
                className="workflow-primary"
                type="button"
                disabled={Boolean(operation || applyAction)}
                onClick={() => setConfirmingApply(true)}
              >
                Apply changes
              </button>
            )}
            {appliedBackupId && (
              <button
                type="button"
                disabled={Boolean(operation || applyAction)}
                onClick={() => void revertChanges()}
              >
                {applyAction === "revert" ? "Reverting…" : "Revert changes"}
              </button>
            )}
          </div>}
        </div>
        {confirmingApply && !appliedBackupId && (
          <div className="task-confirm-bar" role="region" aria-label="Confirm apply changes">
            <p>
              Áp dụng thay đổi này vào kho mã gốc
              {targetRepo ? <> (<code>{targetRepo}</code>)</> : null}?
              Hệ thống sẽ lưu bản sao lưu để có thể hoàn tác.
            </p>
            <div className="task-actions">
              <button
                className="workflow-primary"
                type="button"
                disabled={Boolean(applyAction)}
                onClick={() => void applyChanges()}
              >
                {applyAction === "apply" ? "Applying…" : "Confirm apply"}
              </button>
              <button
                type="button"
                disabled={Boolean(applyAction)}
                onClick={() => setConfirmingApply(false)}
              >
                Cancel
              </button>
            </div>
          </div>
        )}
        {applyNotice && <p role="status" className="workflow-success">{applyNotice}</p>}
        <DiffViewer diff={report.diff} allowSplitToggle />
      </section>}
    </main>
  );
}
