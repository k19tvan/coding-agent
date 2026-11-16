import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import type { ApprovalRequest, ApprovalStatus, ChatMessage, Citation, SessionDetail } from "../types";
import { AgentTrace, LiveActivity } from "./AgentTrace";
import { Markdown } from "./Markdown";
import { TicketCard } from "./TicketCard";

export type ChatMode = "triage" | "rag";

export interface UsecaseSuggestion {
  id: string;
  prefix: string;
  command: string;
  name: string;
  usecaseCode: string;
  description: string;
  example: string;
  mode: ChatMode;
}

export const USECASE_SUGGESTIONS: UsecaseSuggestion[] = [
  {
    id: "rag-ask",
    prefix: "/ask",
    command: "/ask ",
    name: "Codebase Q&A",
    usecaseCode: "UC-02",
    description: "Hỏi đáp mã nguồn, cấu trúc hàm/lớp và logic dự án kèm trích dẫn nguồn",
    example: "/ask How does the divide function handle zero division?",
    mode: "rag",
  },
  {
    id: "rag-qa",
    prefix: "/qa",
    command: "/qa ",
    name: "Codebase Q&A (Direct)",
    usecaseCode: "UC-02",
    description: "Truy vấn trực tiếp QAAgent để tra cứu mã nguồn nhanh",
    example: "/qa What classes are defined in calculator.py?",
    mode: "rag",
  },
  {
    id: "issue-triage",
    prefix: "/issue",
    command: "/issue ",
    name: "Issue Intake & Triage",
    usecaseCode: "UC-01",
    description: "Tiếp nhận, phân tích và phân loại bug, feature, refactor thành ticket",
    example: "/issue ZeroDivisionError occurs when divisor is 0 in calculate()",
    mode: "triage",
  },
  {
    id: "issue-triage-alias",
    prefix: "/triage",
    command: "/triage ",
    name: "Issue Triage",
    usecaseCode: "UC-01",
    description: "Phân loại issue, gán độ ưu tiên và đối chiếu tệp tin ảnh hưởng",
    example: "/triage Implement exponential calculation function",
    mode: "triage",
  },
];

const STARTERS: { title: string; subtitle: string; prompt: string; mode: ChatMode }[] = [
  {
    title: "Triage a bug report",
    subtitle: "Turn an error into a prioritized ticket",
    prompt: "/issue ZeroDivisionError occurs when divisor is 0 in calculate()",
    mode: "triage",
  },
  {
    title: "Request a feature",
    subtitle: "Scope it against the existing code",
    prompt: "/issue Add an exponential (power) operation to the calculator",
    mode: "triage",
  },
  {
    title: "Explain some code",
    subtitle: "Grounded answer with file citations",
    prompt: "/ask How does the divide function handle zero division?",
    mode: "rag",
  },
  {
    title: "Explore the structure",
    subtitle: "Find classes, modules and entry points",
    prompt: "/ask What classes are defined in this project and where?",
    mode: "rag",
  },
];

const ROUTE_LABEL: Record<string, string> = {
  conversation_agent: "Chat",
  issue_agent: "Issue analysis",
  rag_qa: "Codebase Q&A",
};

const APPROVAL_STATUS_LABEL: Record<ApprovalStatus, string> = {
  pending: "Waiting for approval",
  approved: "Approved",
  rejected: "Rejected",
  edited: "Edited & Approved",
};

const INLINE_CITATION_REGEX = /([A-Za-z0-9_./\\-]+\.[A-Za-z0-9_]+):L(\d+)(?:-L?(\d+))?/g;

export interface ChatViewProps {
  session: SessionDetail | null;
  repoPath: string;
  pendingText: string | null;
  error: string | null;
  showWorkspace: boolean;
  mode?: ChatMode;
  pendingApprovals?: ApprovalRequest[];
  recentApprovals?: ApprovalRequest[];
  onModeChange?: (mode: ChatMode) => void;
  onRepoChange: (value: string) => void;
  onSend: (content: string, mode?: ChatMode) => Promise<boolean>;
  onToggleWorkspace: () => void;
  onOpenFile: (path: string, startLine?: number, endLine?: number) => void;
  onOpenApprovalModal?: (approval: ApprovalRequest) => void;
}

const normalizePath = (p: string): string =>
  p.trim().replace(/\\/g, "/").replace(/^(?:\.\/+|\/+)/, "");

const formatCitationLabel = (filePath: string, startLine: number, endLine?: number): string => {
  const clean = normalizePath(filePath);
  if (endLine && endLine !== startLine) {
    return `${clean}:L${startLine}-L${endLine}`;
  }
  return `${clean}:L${startLine}`;
};

function parseInlineCitations(text: string): Citation[] {
  const found: Citation[] = [];
  const regex = new RegExp(INLINE_CITATION_REGEX.source, "g");
  let match: RegExpExecArray | null;
  while ((match = regex.exec(text)) !== null) {
    const filePath = normalizePath(match[1]);
    const startLine = Number.parseInt(match[2], 10);
    const endLine = match[3] ? Number.parseInt(match[3], 10) : startLine;
    found.push({
      file_path: filePath,
      start_line: startLine,
      end_line: endLine,
      raw: match[0],
    });
  }
  return found;
}

function deduplicateCitations(citations: Citation[]): Citation[] {
  const seen = new Set<string>();
  const result: Citation[] = [];
  for (const c of citations) {
    if (!c.file_path || !c.start_line) continue;
    const cleanPath = normalizePath(c.file_path);
    const start = c.start_line;
    const end = c.end_line && c.end_line >= start ? c.end_line : start;
    const key = `${cleanPath}:${start}:${end}`;
    if (!seen.has(key)) {
      seen.add(key);
      result.push({
        ...c,
        file_path: cleanPath,
        start_line: start,
        end_line: end,
      });
    }
  }
  return result;
}

export function ChatView({
  session,
  repoPath,
  pendingText,
  error,
  showWorkspace,
  mode: controlledMode,
  pendingApprovals = [],
  recentApprovals = [],
  onModeChange,
  onRepoChange,
  onSend,
  onToggleWorkspace,
  onOpenFile,
  onOpenApprovalModal,
}: ChatViewProps) {
  const [internalMode, setInternalMode] = useState<ChatMode>("triage");
  const mode = controlledMode ?? internalMode;

  const handleModeSelect = (nextMode: ChatMode) => {
    setInternalMode(nextMode);
    onModeChange?.(nextMode);
  };

  const [draft, setDraft] = useState("");
  const [suggestionsDismissed, setSuggestionsDismissed] = useState(false);
  const [selectedSuggestionIndex, setSelectedSuggestionIndex] = useState(0);

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const busy = pendingText !== null;
  const messages = session?.messages ?? [];
  const isEmpty = messages.length === 0 && !busy && pendingApprovals.length === 0;
  const pendingMode: ChatMode = /^\/(ask|qa)\s/i.test(pendingText ?? "")
    ? "rag"
    : /^\/(issue|triage)\s/i.test(pendingText ?? "")
      ? "triage"
      : mode;

  const isTypingPrefix = draft.startsWith("/") && !draft.includes(" ");
  const currentToken = isTypingPrefix ? draft.split(/\s+/)[0].toLowerCase() : "";
  const filteredSuggestions = isTypingPrefix
    ? USECASE_SUGGESTIONS.filter(
        (s) =>
          currentToken === "/" ||
          s.prefix.toLowerCase().startsWith(currentToken) ||
          s.name.toLowerCase().includes(currentToken.slice(1)) ||
          s.usecaseCode.toLowerCase().includes(currentToken.slice(1))
      )
    : [];

  const showSuggestions = !suggestionsDismissed && isTypingPrefix && filteredSuggestions.length > 0;

  const applySuggestion = (item: UsecaseSuggestion) => {
    const firstWordLength = draft.trimStart().split(/\s+/)[0].length;
    const leadingSpaces = draft.length - draft.trimStart().length;
    const remainder = draft.slice(leadingSpaces + firstWordLength).trimStart();
    const newDraft = remainder ? `${item.command}${remainder}` : item.command;
    setDraft(newDraft);
    handleModeSelect(item.mode);
    setSuggestionsDismissed(true);
    textareaRef.current?.focus();
  };

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, busy, error, pendingApprovals.length]);

  useEffect(() => {
    textareaRef.current?.focus();
  }, [session?.id]);

  useLayoutEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [draft]);

  const submit = async () => {
    const content = draft.trim();
    if (!content || busy) return;
    setDraft("");
    const sent = await onSend(content, mode);
    if (!sent) setDraft((current) => current || content);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (showSuggestions) {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        setSelectedSuggestionIndex((prev) => (prev + 1) % filteredSuggestions.length);
        return;
      }
      if (event.key === "ArrowUp") {
        event.preventDefault();
        setSelectedSuggestionIndex((prev) => (prev - 1 + filteredSuggestions.length) % filteredSuggestions.length);
        return;
      }
      if (event.key === "Enter" || event.key === "Tab") {
        event.preventDefault();
        const chosen = filteredSuggestions[selectedSuggestionIndex] ?? filteredSuggestions[0];
        if (chosen) {
          applySuggestion(chosen);
        }
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        setSuggestionsDismissed(true);
        return;
      }
    }

    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submit();
    }
  };

  const composer = (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      {showSuggestions && (
        <div className="usecase-suggestions-popover" role="listbox" aria-label="Usecase suggestions">
          <div className="suggestions-header">
            <span>Gợi ý Usecase &amp; Commands (Tab / Enter để chọn)</span>
            <span className="suggestions-esc-hint">Esc để đóng</span>
          </div>
          {filteredSuggestions.map((item, idx) => (
            <div
              key={item.id}
              className={`suggestion-item ${idx === selectedSuggestionIndex ? "selected" : ""}`}
              onMouseEnter={() => setSelectedSuggestionIndex(idx)}
              onMouseDown={(e) => {
                e.preventDefault();
                applySuggestion(item);
              }}
              role="option"
              aria-selected={idx === selectedSuggestionIndex}
            >
              <div className="suggestion-top-row">
                <code className="suggestion-prefix">{item.prefix}</code>
                <span className="suggestion-name">{item.name}</span>
                <span className={`suggestion-badge ${item.usecaseCode === "UC-02" ? "rag" : "triage"}`}>
                  {item.usecaseCode}
                </span>
              </div>
              <div className="suggestion-desc">{item.description}</div>
              <div className="suggestion-example">
                Ví dụ: <span>{item.example}</span>
              </div>
            </div>
          ))}
        </div>
      )}
      <textarea
        ref={textareaRef}
        value={draft}
        rows={1}
        placeholder='Describe an issue or ask a question, or type "/" for use cases (/ask, /issue)…'
        onChange={(e) => {
          const val = e.target.value;
          setDraft(val);
          if (val.startsWith("/")) {
            setSuggestionsDismissed(false);
            setSelectedSuggestionIndex(0);
          }
        }}
        onKeyDown={handleKeyDown}
      />
      <div className="composer-bar">
        <div className="composer-controls-left">
          <label className="repo-input" title="Repository the agent analyzes">
            <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
              <path
                d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinejoin="round"
              />
            </svg>
            <input
              value={repoPath}
              placeholder="Repository path"
              aria-label="Repository path"
              onChange={(e) => onRepoChange(e.target.value)}
              spellCheck={false}
            />
          </label>
        </div>

        <button type="submit" className="send" disabled={busy || !draft.trim()} aria-label="Send">
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path d="M12 19V5M5 12l7-7 7 7" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </div>
    </form>
  );

  if (isEmpty) {
    return (
      <main className="main main-empty">
        <header className="chat-header chat-header-empty">
          <div className="header-spacer" />
          <button
            type="button"
            className={`toggle-workspace-btn ${showWorkspace ? "active" : ""}`}
            onClick={onToggleWorkspace}
            title={showWorkspace ? "Hide Code Workspace" : "Show Code Workspace"}
            aria-label="Toggle Code Workspace"
          >
            <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
              <rect x="3" y="3" width="18" height="18" rx="3" fill="none" stroke="currentColor" strokeWidth="2" />
              <line x1="15" y1="3" x2="15" y2="21" stroke="currentColor" strokeWidth="2" />
            </svg>
            <span>{showWorkspace ? "Hide Explorer" : "Code Explorer"}</span>
          </button>
        </header>
        <div className="hero">
          <span className="hero-mark" aria-hidden="true" />
          <h1>
            What are we <span className="grad-text">working on</span>?
          </h1>
          <p className="hero-sub">
            Triage issues into actionable tickets or ask grounded questions about your codebase.
          </p>
          {composer}
          <div className="starter-grid">
            {STARTERS.map((s) => (
              <button
                key={s.title}
                type="button"
                className="starter-card"
                onClick={() => {
                  setDraft(s.prompt);
                  handleModeSelect(s.mode);
                  setSuggestionsDismissed(true);
                  textareaRef.current?.focus();
                }}
              >
                <span className={`starter-tag ${s.mode}`}>{s.mode === "rag" ? "Q&A" : "Triage"}</span>
                <span className="starter-title">{s.title}</span>
                <span className="starter-sub">{s.subtitle}</span>
              </button>
            ))}
          </div>
          <p className="hint">
            <kbd>Enter</kbd> to send · <kbd>Shift</kbd>+<kbd>Enter</kbd> new line · <kbd>/</kbd> for commands
          </p>
          {error && (
            <div className="error-banner" role="alert">
              {error}
            </div>
          )}
        </div>
      </main>
    );
  }

  return (
    <main className="main">
      <header className="chat-header">
        <div className="chat-header-title-group">
          <h1 title={session?.title}>{session?.title ?? "New chat"}</h1>
          {pendingApprovals.length > 0 && (
            <span className="approval-status-pill status-pending">
              Waiting for approval ({pendingApprovals.length})
            </span>
          )}
        </div>
        <button
          type="button"
          className={`toggle-workspace-btn ${showWorkspace ? "active" : ""}`}
          onClick={onToggleWorkspace}
          title={showWorkspace ? "Hide Code Workspace" : "Show Code Workspace"}
          aria-label="Toggle Code Workspace"
        >
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
            <rect x="3" y="3" width="18" height="18" rx="3" fill="none" stroke="currentColor" strokeWidth="2" />
            <line x1="15" y1="3" x2="15" y2="21" stroke="currentColor" strokeWidth="2" />
          </svg>
          <span>{showWorkspace ? "Hide Explorer" : "Code Explorer"}</span>
        </button>
      </header>

      <div className="messages">
        <div className="thread">
          {messages.map((message) => (
            <MessageBubble
              key={message.id}
              message={message}
              onOpenFile={onOpenFile}
              onOpenApprovalModal={onOpenApprovalModal}
            />
          ))}

          {pendingApprovals.map((approval) => (
            <div key={approval.approval_id} className="hitl-banner-card pending" role="region" aria-label="Approval required">
              <div className="hitl-banner-info">
                <div className="hitl-banner-badges">
                  <span className="approval-status-pill status-pending">
                    {APPROVAL_STATUS_LABEL[approval.status] ?? "Waiting for approval"}
                  </span>
                  <span className="risk-badge high-risk">
                    {(approval.risk_level || "HIGH").toUpperCase()} RISK
                  </span>
                  <code className="hitl-tool-code">{approval.tool_name}</code>
                </div>
                <p className="hitl-banner-reason">{approval.reason}</p>
                {approval.command_preview && (
                  <pre className="hitl-banner-cmd">
                    <code>{approval.command_preview}</code>
                  </pre>
                )}
              </div>
              <div className="hitl-banner-actions">
                <button
                  type="button"
                  className="hitl-review-btn"
                  onClick={() => onOpenApprovalModal?.(approval)}
                >
                  Review &amp; Respond
                </button>
              </div>
            </div>
          ))}

          {pendingApprovals.length === 0 &&
            recentApprovals
              .filter((a) => a.status !== "pending")
              .slice(-1)
              .map((approval) => (
                <div key={`${approval.approval_id}-${approval.status}`} className={`hitl-banner-card resolved status-${approval.status}`}>
                  <div className="hitl-banner-info">
                    <div className="hitl-banner-badges">
                      <span className={`approval-status-pill status-${approval.status}`}>
                        {APPROVAL_STATUS_LABEL[approval.status] ?? approval.status}
                      </span>
                      <code className="hitl-tool-code">{approval.tool_name}</code>
                    </div>
                    <span className="hitl-resolved-note">
                      Decision recorded for approval <code>{approval.approval_id}</code>.
                    </span>
                  </div>
                </div>
              ))}

          {busy && (
            <>
              <div className="msg user">
                <div className="bubble">{pendingText}</div>
              </div>
              <div className="msg assistant">
                <div className="avatar thinking" aria-hidden="true" />
                <div className="assistant-body">
                  <LiveActivity mode={pendingMode} />
                </div>
              </div>
            </>
          )}
          {error && (
            <div className="error-banner" role="alert">
              {error}
            </div>
          )}
          <div ref={endRef} />
        </div>
      </div>

      <div className="composer-dock">{composer}</div>
    </main>
  );
}

export function MessageBubble({
  message,
  onOpenFile,
  onOpenApprovalModal,
}: {
  message: ChatMessage;
  onOpenFile?: (path: string, startLine?: number, endLine?: number) => void;
  onOpenApprovalModal?: (approval: ApprovalRequest) => void;
}) {
  const inlineCitations = useMemo(() => parseInlineCitations(message.content || ""), [message.content]);

  const allCitations = useMemo(() => {
    const structured = [
      ...(message.citations ?? []),
      ...(message.outcome?.citations ?? []),
      ...(message.result?.citations ?? []),
      ...(message.result?.ticket?.citations ?? []),
    ];
    return deduplicateCitations([...structured, ...inlineCitations]);
  }, [message.citations, message.outcome?.citations, message.result?.citations, message.result?.ticket?.citations, inlineCitations]);

  const messageApprovals = useMemo(() => {
    return [
      ...(message.approval_requests ?? []),
      ...(message.result?.approval_requests ?? []),
      ...(message.outcome?.approval_requests ?? []),
    ];
  }, [message.approval_requests, message.result?.approval_requests, message.outcome?.approval_requests]);

  const trace = message.result?.trace ?? message.outcome?.result?.trace ?? [];
  const resultStatus = message.result?.status ?? message.outcome?.status;
  const showTicket =
    !!message.result &&
    (!!message.result.ticket ||
      (message.result.warnings?.length ?? 0) > 0 ||
      (message.result.evidence?.length ?? 0) > 0);

  if (message.role === "user") {
    return (
      <div className="msg user">
        <div className="user-col">
          <div className="bubble">{message.content}</div>
          <MessageActions text={message.content} createdAt={message.created_at} align="end" />
        </div>
      </div>
    );
  }

  return (
    <div className="msg assistant">
      <div className="avatar" aria-hidden="true" />
      <div className="assistant-body">
        {(message.route || message.grounded || message.insufficient_evidence) && (
          <div className="assistant-meta-row">
            {message.route && (
              <span className="route-tag">{ROUTE_LABEL[message.route] ?? message.route}</span>
            )}
            {message.grounded && <span className="grounded-badge ok">Grounded in repo</span>}
            {message.insufficient_evidence && (
              <span className="grounded-badge warn">Insufficient evidence</span>
            )}
          </div>
        )}

        {trace.length > 0 && <AgentTrace trace={trace} failed={resultStatus === "failed"} />}

        <div className="reply">
          <Markdown text={message.content || ""} onOpenFile={onOpenFile} />
        </div>

        {allCitations.length > 0 && (
          <div className="message-citations-row" aria-label="Source citations">
            <span className="citations-row-label">Sources</span>
            {allCitations.map((c, idx) => {
              const label = formatCitationLabel(c.file_path, c.start_line, c.end_line);
              return (
                <button
                  key={`${c.file_path}-${c.start_line}-${c.end_line}-${idx}`}
                  type="button"
                  className="citation-chip"
                  onClick={() => onOpenFile?.(c.file_path, c.start_line, c.end_line)}
                  title={c.symbol ? `${label} (${c.symbol})` : `Open ${label} in Code Workspace`}
                >
                  <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                    <polyline points="14 2 14 8 20 8" />
                  </svg>
                  <code>{label}</code>
                </button>
              );
            })}
          </div>
        )}

        {messageApprovals.length > 0 && (
          <div className="message-approvals-list">
            {messageApprovals.map((app) => (
              <div key={app.approval_id} className="message-approval-pill-row">
                <span className={`approval-status-pill status-${app.status}`}>
                  {APPROVAL_STATUS_LABEL[app.status] ?? app.status}
                </span>
                <code className="hitl-tool-code">{app.tool_name}</code>
                {app.status === "pending" && onOpenApprovalModal && (
                  <button type="button" className="link" onClick={() => onOpenApprovalModal(app)}>
                    Review request
                  </button>
                )}
              </div>
            ))}
          </div>
        )}

        {showTicket && message.result && <TicketCard result={message.result} onOpenFile={onOpenFile} />}

        <MessageActions text={message.content} createdAt={message.created_at} />
      </div>
    </div>
  );
}

function MessageActions({ text, createdAt, align = "start" }: { text: string; createdAt?: string; align?: "start" | "end" }) {
  const [copied, setCopied] = useState(false);
  const time = createdAt ? new Date(createdAt) : null;
  const timeLabel =
    time && !Number.isNaN(time.getTime())
      ? time.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
      : null;

  const copy = () => {
    void navigator.clipboard?.writeText(text).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    });
  };

  return (
    <div className={`msg-actions align-${align}`}>
      <button type="button" className="msg-action-btn" onClick={copy} title={copied ? "Copied" : "Copy"} aria-label="Copy message">
        {copied ? (
          <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
            <path d="M20 6L9 17l-5-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        ) : (
          <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
            <rect x="9" y="9" width="12" height="12" rx="2" fill="none" stroke="currentColor" strokeWidth="2" />
            <path d="M5 15V5a2 2 0 0 1 2-2h10" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          </svg>
        )}
      </button>
      {timeLabel && <span className="msg-time">{timeLabel}</span>}
    </div>
  );
}
export { MessageBubble as MessageItem };
