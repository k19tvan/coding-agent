import { useEffect, useId, useRef, useState } from "react";
import { getSession } from "../api";
import type { ContextMessage, OrchestratorContext as ContextSnapshot } from "../types";
import "./OrchestratorContext.css";

type Payload = { ok: true; value: Record<string, unknown> } | { ok: false; error: string };

function parsePayload(content: string): Payload {
  try {
    const value: unknown = JSON.parse(content);
    if (value === null || typeof value !== "object" || Array.isArray(value)) {
      return { ok: false, error: "Context không phải JSON object hợp lệ." };
    }
    return { ok: true, value: value as Record<string, unknown> };
  } catch {
    return { ok: false, error: "Không thể đọc JSON của message context." };
  }
}

function MessageDetails({ message }: { message: ContextMessage }) {
  const structured = message.role !== "user" && message.role !== "assistant";
  const payload = structured ? parsePayload(message.content) : null;
  const status = payload?.ok && typeof payload.value.status === "string" ? payload.value.status : null;
  return <details className="context-message" open={message.role === "summary"}>
    <summary>
      <code>{message.role}</code>
      {status && <span className={`context-status context-status-${status}`}>{status}</span>}
      {payload?.ok && typeof payload.value.task_id === "string" && <small>{payload.value.task_id}</small>}
    </summary>
    {payload && !payload.ok && <p role="alert" className="context-error">{payload.error}</p>}
    {payload?.ok && message.role === "summary" ? <dl className="context-summary-fields">
      {Object.entries(payload.value).map(([key, value]) => <div key={key}>
        <dt>{key}</dt><dd>{typeof value === "string" ? value : JSON.stringify(value)}</dd>
      </div>)}
    </dl> : payload?.ok ? <>
      {["user_message", "action", "expected_outcome", "reply"].map(key => {
        const value = payload.value[key];
        if (typeof value !== "string" || !value) return null;
        const label = { user_message: "Yêu cầu", action: "Hành động", expected_outcome: "Outcome mong đợi", reply: "Kết quả" }[key];
        return <div className="context-field" key={key}><strong>{label}</strong><pre>{value}</pre></div>;
      })}
      <details className="context-raw"><summary>Payload đầy đủ</summary>
        <pre>{JSON.stringify(payload.value, null, 2)}</pre>
      </details>
    </> : <pre>{message.content}</pre>}
  </details>;
}

function ExecutionPairs({ messages }: { messages: ContextMessage[] }) {
  const pairs = new Map<string, ContextMessage[]>();
  messages.forEach((message, index) => {
    const payload = parsePayload(message.content);
    const id = payload.ok && typeof payload.value.task_id === "string" ? payload.value.task_id : `invalid-${index}`;
    pairs.set(id, [...(pairs.get(id) ?? []), message]);
  });
  return <div className="context-pairs">{Array.from(pairs).reverse().map(([id, entries]) =>
    <section key={id} className="context-pair" aria-label={`Task ${id}`}>
      <h4>Task <code>{id}</code></h4>
      {entries.map((message, index) => <MessageDetails key={`${message.role}-${index}`} message={message} />)}
      {entries.length < 2 && <p className="context-note">Chưa có outcome được ghi nhận cho task này.</p>}
    </section>,
  )}</div>;
}

export function OrchestratorContext({
  sessionId, revision, busy,
}: { sessionId: string; revision: string; busy: boolean }) {
  const [open, setOpen] = useState(false);
  const [snapshot, setSnapshot] = useState<ContextSnapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (open && !element.open) element.showModal();
    else if (!open && element.open) element.close();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = async () => {
      setLoading(true);
      try {
        const session = await getSession(sessionId, controller.signal);
        if (controller.signal.aborted) return;
        if (!session.orchestrator_context) throw new Error("Backend chưa cung cấp context cho session này.");
        setSnapshot(session.orchestrator_context);
        setError(null);
      } catch (reason) {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : String(reason));
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
          if (busy) timer = setTimeout(() => void load(), 2000);
        }
      }
    };
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [open, sessionId, revision, busy, refresh]);

  return <>
    <button type="button" className="toggle-workspace-btn" onClick={() => setOpen(true)}
      title="Xem context của Orchestrator" aria-label="Xem context của Orchestrator">
      <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
        <rect x="4" y="3" width="16" height="18" rx="2" />
        <path d="M8 7h8M8 12h8M8 17h5" />
      </svg>
      <span>Context</span>
    </button>
    <dialog ref={dialog} className="orchestrator-context-dialog" aria-labelledby={titleId}
      onClose={() => setOpen(false)} onCancel={() => setOpen(false)}>
      <header className="context-dialog-header">
        <div><h2 id={titleId}>Context của Orchestrator</h2><small>Session <code>{sessionId}</code></small></div>
        <button type="button" onClick={() => setOpen(false)} aria-label="Đóng context">Đóng</button>
      </header>
      <div className="context-dialog-content">
        <div className="context-refresh">
          <span role="status">{loading ? "Đang tải context…" : snapshot?.is_processing ? "Session đang xử lý…" : "Context đã lưu"}</span>
          <button type="button" onClick={() => setRefresh(value => value + 1)} disabled={loading}>Làm mới</button>
        </div>
        {error && <p role="alert" className="context-error">{error}{snapshot ? " Dữ liệu bên dưới là bản trước đó." : ""}</p>}
        {snapshot && <>
          <p className="context-repo">Repository: <code>{snapshot.repo_path ?? "Chưa chọn repository"}</code></p>
          <section className="context-budget" aria-label="Ngân sách context">
            <strong>~{snapshot.estimated_tokens.toLocaleString()} token / {snapshot.context_window.toLocaleString()} token</strong>
            <progress value={Math.min(snapshot.estimated_tokens, snapshot.context_window)} max={snapshot.context_window}
              aria-label="Token lịch sử ước lượng" />
            <p>Ngưỡng compaction: {snapshot.compaction_budget.toLocaleString()} token.
              {snapshot.estimated_tokens > snapshot.compaction_budget && " Lịch sử cần được nén ở lượt tiếp theo."}</p>
            <p className="context-note">Ước lượng lịch sử đã lưu cho lượt tiếp theo, chưa gồm tin nhắn mới, system prompt, source code và tool output của lượt đó.</p>
          </section>
          <section className="context-section">
            <h3>Lịch sử context ({snapshot.messages.length} message)</h3>
            <p className="context-note">Summary thay thế phần lịch sử đã nén; message orchestrator/subagent giữ nguồn gốc thực thi.</p>
            {snapshot.messages.length ? snapshot.messages.map((message, index) =>
              <MessageDetails key={`${message.role}-${index}`} message={message} />,
            ) : <p>Chưa có context. Gửi một tin nhắn để bắt đầu.</p>}
          </section>
          <section className="context-section">
            <h3>Execution memory</h3>
            <p className="context-note">Yêu cầu và outcome được ghép theo task ID, vẫn được lưu sau compaction.</p>
            {snapshot.execution_messages.length ? <ExecutionPairs messages={snapshot.execution_messages} />
              : <p>Chưa có yêu cầu hoặc kết quả subagent.</p>}
          </section>
        </>}
      </div>
    </dialog>
  </>;
}
