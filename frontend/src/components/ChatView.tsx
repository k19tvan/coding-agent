import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import type { ApprovalRequest, ApprovalStatus, ChatMessage, Citation, SessionDetail } from "../types";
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

function renderContentWithInlineCitations(
  text: string,
  onOpenFile?: (path: string, startLine?: number, endLine?: number) => void,
): ReactNode[] {
  const nodes: ReactNode[] = [];
  const regex = new RegExp(INLINE_CITATION_REGEX.source, "g");
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let keyCounter = 0;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }
    const rawMatch = match[0];
    const filePath = normalizePath(match[1]);
    const startLine = Number.parseInt(match[2], 10);
    const endLine = match[3] ? Number.parseInt(match[3], 10) : startLine;
    const label = formatCitationLabel(filePath, startLine, endLine);

    nodes.push(
      <button
        key={`inline-cit-${keyCounter++}-${match.index}`}
        type="button"
        className="citation-inline-btn"
        onClick={() => onOpenFile?.(filePath, startLine, endLine)}
        title={`Open ${label} in Code Workspace`}
      >
        <code>{rawMatch}</code>
      </button>,
    );
    lastIndex = match.index + rawMatch.length;
  }

  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }

  return nodes.length > 0 ? nodes : [text];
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
          {composer}
          <p className="hint">
            Enter to send · Shift + Enter for a new line · Switch between Issue Triage and Codebase Q&amp;A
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
                <div className="avatar" aria-hidden="true" />
                <div className="typing" aria-label="Thinking">
                  <span />
                  <span />
                  <span />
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
    ];
    return deduplicateCitations([...structured, ...inlineCitations]);
  }, [message.citations, message.outcome?.citations, message.result?.citations, inlineCitations]);

  const messageApprovals = useMemo(() => {
    return [
      ...(message.approval_requests ?? []),
      ...(message.result?.approval_requests ?? []),
      ...(message.outcome?.approval_requests ?? []),
    ];
  }, [message.approval_requests, message.result?.approval_requests, message.outcome?.approval_requests]);

  if (message.role === "user") {
    return (
      <div className="msg user">
        <div className="bubble">{message.content}</div>
      </div>
    );
  }

  return (
    <div className="msg assistant">
      <div className="avatar" aria-hidden="true" />
      <div className="assistant-body">
        <div className="assistant-meta-row">
          {message.route && (
            <span className="route-tag">{ROUTE_LABEL[message.route] ?? message.route}</span>
          )}
          {message.grounded && (
            <span className="grounded-badge ok">Grounded in repo</span>
          )}
          {message.insufficient_evidence && (
            <span className="grounded-badge warn">Insufficient evidence</span>
          )}
        </div>

        <p className="reply">{renderContentWithInlineCitations(message.content, onOpenFile)}</p>

        {allCitations.length > 0 && (
          <div className="message-citations-row" aria-label="Source citations">
            <span className="citations-row-label">Sources:</span>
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
                  <button
                    type="button"
                    className="link"
                    onClick={() => onOpenApprovalModal(app)}
                  >
                    Open approval modal
                  </button>
                )}
              </div>
            ))}
          </div>
        )}

        {message.result && <TicketCard result={message.result} onOpenFile={onOpenFile} />}
      </div>
    </div>
  );
}
export { MessageBubble as MessageItem };
