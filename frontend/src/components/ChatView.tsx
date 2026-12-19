import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import * as api from "../api";
import { currentAccountId, useAccount } from "../authContext";
import { isUploadedRepo } from "../repoUpload";
import type {
  ApprovalRequest,
  ApprovalStatus,
  ChatMessage,
  Citation,
  FeatureTaskSummary,
  SessionDetail,
} from "../types";
import { AgentTrace, LiveActivity, formatDuration, type InspectedLogEntry } from "./AgentTrace";
import { Markdown } from "./Markdown";
import { ReviewPanel } from "./ReviewPanel";
import { TicketCard } from "./TicketCard";
import { OrchestratorContext } from "./OrchestratorContext";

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
    id: "all-options",
    prefix: "/option",
    command: "/option",
    name: "All Options & Commands",
    usecaseCode: "MENU",
    description: "Hiển thị tổng quát tất cả các chế độ và lệnh khả dụng (/ask, /qa, /issue, /triage, /ci)",
    example: "/option",
    mode: "triage",
  },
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
  {
    id: "ci-log-diagnosis",
    prefix: "/ci",
    command: "/ci ",
    name: "CI Log Diagnosis",
    usecaseCode: "UC-08",
    description: "Rút gọn và chẩn đoán log lỗi pytest/CI (code_bug, wrong_test, flaky, env)",
    example: "/ci FAILED tests/test_calc.py::test_div - ZeroDivisionError",
    mode: "triage",
  },
  {
    id: "review-diff",
    prefix: "/review",
    command: "/review ",
    name: "Review a diff",
    usecaseCode: "UC-06",
    description: "Paste a unified diff to get a verdict and line-level findings.",
    example: "/review <unified diff>",
    mode: "triage",
  },
  {
    id: "feature-plan",
    prefix: "/plan",
    command: "/plan",
    name: "Feature task plan",
    usecaseCode: "UC-04",
    description: "Start a feature task or resume a saved checkpoint.",
    example: "/plan [task ID]",
    mode: "triage",
  },
  {
    id: "repo-memory",
    prefix: "/memory",
    command: "/memory",
    name: "Repository memory",
    usecaseCode: "CMD",
    description: "View and manage saved repository conventions.",
    example: "/memory",
    mode: "triage",
  },
  {
    id: "evaluation-reports",
    prefix: "/eval",
    command: "/eval",
    name: "Evaluation reports",
    usecaseCode: "CMD",
    description: "Compare evaluation runs and metrics by use case.",
    example: "/eval",
    mode: "triage",
  },
  {
    id: "approval-queue",
    prefix: "/approvals",
    command: "/approvals",
    name: "Approval queue",
    usecaseCode: "UC-05",
    description: "Review pending actions across chat sessions.",
    example: "/approvals",
    mode: "triage",
  },
  {
    id: "clear-chat",
    prefix: "/clear",
    command: "/clear",
    name: "Clear Chat",
    usecaseCode: "CMD",
    description: "Xóa sạch màn hình chat hiện tại để bắt đầu lượt mới (giữ nguyên thư mục đang mở)",
    example: "/clear",
    mode: "triage",
  },
];

const ROUTE_LABEL: Record<string, string> = {
  conversation_agent: "Chat",
  issue_agent: "Issue analysis",
  feature_agent: "Feature plan",
  rag_qa: "Codebase Q&A",
  reviewer_agent: "Code review",
  ci_agent: "CI Log Diagnosis",
  bugfix: "Bugfix",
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
  liveEvents?: import("../types").TraceStep[];
  error: string | null;
  showWorkspace: boolean;
  theme?: "light" | "dark";
  mode?: ChatMode;
  pendingApprovals?: ApprovalRequest[];
  recentApprovals?: ApprovalRequest[];
  onModeChange?: (mode: ChatMode) => void;
  onRepoChange: (value: string) => void;
  onSend: (content: string, mode?: ChatMode) => Promise<boolean>;
  onToggleWorkspace: () => void;
  onToggleTheme?: () => void;
  onOpenFile: (path: string, startLine?: number, endLine?: number) => void;
  onOpenApprovalModal?: (approval: ApprovalRequest) => void;
  onRunBugFix?: (title: string, description: string, direct?: boolean) => void;
  onIssueAction?: (messageId: string, decision: "approve" | "skip") => Promise<boolean>;
  onApplyPatch?: (diff: string, direct?: boolean) => void;
  onKeepPatch?: (backupId: string) => void;
  onRevertPatch?: (backupId: string) => void;
  onInspectDiff?: (diff: string) => void;
  onOpenFolder?: () => void;
  onClearFolder?: () => void;
  onClearChat?: () => void;
  inspectedLog?: InspectedLogEntry | null;
  onSelectInspectedLog?: (entry: InspectedLogEntry | null) => void;
  onCloseInspectedLog?: () => void;
  onOpenAgentCode?: (path: string, startLine?: number, endLine?: number) => void;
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
  liveEvents = [],
  error,
  showWorkspace,
  theme = "light",
  mode: controlledMode,
  pendingApprovals = [],
  recentApprovals = [],
  onModeChange,
  onRepoChange,
  onSend,
  onToggleWorkspace,
  onToggleTheme,
  onOpenFile,
  onOpenApprovalModal,
  onRunBugFix,
  onIssueAction,
  onApplyPatch,
  onKeepPatch,
  onRevertPatch,
  onInspectDiff,
  onOpenFolder,
  onClearFolder,
  onClearChat,
  inspectedLog = null,
  onSelectInspectedLog,
  onCloseInspectedLog,
  onOpenAgentCode,
}: ChatViewProps) {
  const [internalMode, setInternalMode] = useState<ChatMode>("triage");
  const mode = controlledMode ?? internalMode;

  const handleModeSelect = (nextMode: ChatMode) => {
    setInternalMode(nextMode);
    onModeChange?.(nextMode);
  };

  const [draft, setDraft] = useState("");
  // Keep unsent text in this tab, scoped to its chat when switching folders.
  const drafts = useRef(new Map<string | undefined, string>());
  const draftOwner = useRef(session?.id);
  useLayoutEffect(() => {
    if (draftOwner.current === session?.id) return;
    if (draft) drafts.current.set(draftOwner.current, draft);
    draftOwner.current = session?.id;
    setDraft(drafts.current.get(session?.id) ?? "");
    drafts.current.delete(session?.id);
  }, [session?.id, draft]);
  const [suggestionsDismissed, setSuggestionsDismissed] = useState(false);
  const [selectedSuggestionIndex, setSelectedSuggestionIndex] = useState(0);
  const [showOptionsView, setShowOptionsView] = useState(false);

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const suggestionsRef = useRef<HTMLDivElement>(null);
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

  useEffect(() => {
    if (!showSuggestions) return;
    if (selectedSuggestionIndex >= filteredSuggestions.length) {
      setSelectedSuggestionIndex(0);
      return;
    }
    const el = suggestionsRef.current?.querySelector<HTMLElement>('[aria-selected="true"]');
    el?.scrollIntoView({ block: "nearest" });
  }, [showSuggestions, selectedSuggestionIndex, filteredSuggestions.length]);

  const applySuggestion = (item: UsecaseSuggestion) => {
    if (item.id === "all-options") {
      setShowOptionsView(true);
      setDraft("");
      setSuggestionsDismissed(true);
      return;
    }
    if (item.id === "clear-chat") {
      onClearChat?.();
      setShowOptionsView(false);
      setDraft("");
      setSuggestionsDismissed(true);
      textareaRef.current?.focus();
      return;
    }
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
    setShowOptionsView(false);
    textareaRef.current?.focus();
  }, [session?.id]);

  useLayoutEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [draft]);

  // Use the account's chat history instead of writing prompts to a shared browser.
  const account = useAccount();
  const [cmdHistory, setCmdHistory] = useState<string[]>(() => {
    if (account) return [];
    try {
      const raw = window.localStorage.getItem("opencubex.cmdHistory");
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : [];
    } catch {
      return [];
    }
  });
  const [historyIndex, setHistoryIndex] = useState(-1);
  const savedDraftRef = useRef("");

  useEffect(() => {
    setHistoryIndex(-1);
    savedDraftRef.current = "";
  }, [session?.id]);

  const pushCmdHistory = useCallback((cmd: string) => {
    setHistoryIndex(-1);
    if (account) return;
    setCmdHistory((prev) => {
      if (prev[prev.length - 1] === cmd) return prev;
      const next = [...prev, cmd].slice(-50);
      try {
        window.localStorage.setItem("opencubex.cmdHistory", JSON.stringify(next));
      } catch {
        // ignore
      }
      return next;
    });
  }, [account]);

  const effectiveHistory = useMemo(() => {
    if (cmdHistory.length > 0) return cmdHistory;
    return messages.filter((m) => m.role === "user" && m.content.trim()).map((m) => m.content.trim());
  }, [cmdHistory, messages]);

  const submit = async () => {
    const review = /^\s*\/review(?:\s|$)/i.test(draft);
    const content = review ? draft.trimStart() : draft.trim();
    if (!content || busy) return;
    if (!review) pushCmdHistory(content);
    if (content.toLowerCase() === "/clear") {
      onClearChat?.();
      setShowOptionsView(false);
      setDraft("");
      setSuggestionsDismissed(true);
      return;
    }
    if (content.toLowerCase() === "/option" || content.toLowerCase() === "/options") {
      setShowOptionsView(true);
      setDraft("");
      setSuggestionsDismissed(true);
      return;
    }
    setShowOptionsView(false);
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

    if (event.key === "ArrowUp" && effectiveHistory.length > 0) {
      const el = event.currentTarget;
      const beforeCaret = el.value.slice(0, el.selectionStart ?? 0);
      const onFirstLine = !beforeCaret.includes("\n");
      if (historyIndex !== -1 || onFirstLine) {
        event.preventDefault();
        if (historyIndex === -1) {
          savedDraftRef.current = draft;
        }
        const nextIdx =
          historyIndex === -1 ? effectiveHistory.length - 1 : Math.max(0, historyIndex - 1);
        setHistoryIndex(nextIdx);
        setSuggestionsDismissed(true);
        setDraft(effectiveHistory[nextIdx]);
        return;
      }
    }

    if (event.key === "ArrowDown" && historyIndex !== -1) {
      const el = event.currentTarget;
      const afterCaret = el.value.slice(el.selectionEnd ?? el.value.length);
      const onLastLine = !afterCaret.includes("\n");
      if (onLastLine) {
        event.preventDefault();
        if (historyIndex >= effectiveHistory.length - 1) {
          setHistoryIndex(-1);
          setDraft(savedDraftRef.current);
        } else {
          const nextIdx = historyIndex + 1;
          setHistoryIndex(nextIdx);
          setSuggestionsDismissed(true);
          setDraft(effectiveHistory[nextIdx]);
        }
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
        <div
          ref={suggestionsRef}
          className="usecase-suggestions-popover"
          role="listbox"
          aria-label="Usecase suggestions"
        >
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
        placeholder='Describe an issue or ask a question, or type "/" or "/option" for commands…'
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
          {onOpenFolder ? (
            <div className="composer-folder-group">
              <button
                type="button"
                className={`composer-open-folder-btn ${repoPath.trim() ? "has-folder" : ""}`}
                onClick={onOpenFolder}
                title={repoPath.trim() ? `Folder: ${repoPath} (click to change)` : "Open Folder"}
              >
                <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
                  <path
                    d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.9"
                    strokeLinejoin="round"
                  />
                </svg>
                <span className="composer-folder-label">
                  {repoPath.trim()
                    ? repoPath.trim().replace(/\\/g, "/").split("/").filter(Boolean).pop() || repoPath.trim()
                    : "Open Folder"}
                </span>
              </button>
              {repoPath.trim() && onClearFolder && (
                <button
                  type="button"
                  className="composer-folder-clear"
                  onClick={onClearFolder}
                  title="Close opened folder"
                  aria-label="Close opened folder"
                >
                  ×
                </button>
              )}
            </div>
          ) : (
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
          )}
        </div>

        <button type="submit" className="send" disabled={busy || !draft.trim()} aria-label="Send">
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path d="M12 19V5M5 12l7-7 7 7" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </div>
    </form>
  );

  const headerControls = (
    <div className="chat-header-actions">
      {session && <OrchestratorContext key={session.id} sessionId={session.id}
        revision={`${session.updated_at}:${session.messages.length}`} busy={pendingText !== null} />}
      {onToggleTheme && (
        <button
          type="button"
          className="header-action-btn theme-toggle-btn"
          onClick={onToggleTheme}
          title={theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode"}
          aria-label={theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode"}
        >
          {theme === "dark" ? (
            <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <circle cx="12" cy="12" r="4" />
              <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" strokeLinecap="round" />
            </svg>
          ) : (
            <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          )}
        </button>
      )}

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
    </div>
  );

  const [dismissedPromptIds, setDismissedPromptIds] = useState<Set<string>>(new Set());

  const lastAssistantIdx = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i--) {
      if (messages[i].role === "assistant") return i;
    }
    return -1;
  }, [messages]);
  const lastAssistant = lastAssistantIdx >= 0 ? messages[lastAssistantIdx] : null;
  const lastAssistantPrompt = useMemo(() => {
    for (let i = lastAssistantIdx - 1; i >= 0; i--) {
      if (messages[i].role === "user") return messages[i].content;
    }
    return "";
  }, [lastAssistantIdx, messages]);

  const resultRepo = lastAssistant?.result?.repo_path;
  const sameWorkspace = resultRepo === repoPath ||
    (!isUploadedRepo(repoPath) && !isUploadedRepo(resultRepo ?? ""));
  const issueTicket = lastAssistant?.result?.ticket;
  const issueAgent = lastAssistant?.issue_followup?.agent ?? (
    issueTicket?.route === "answer" ? "rag_agent"
      : issueTicket?.route === "fix" || issueTicket?.route === "implement"
        ? issueTicket.type === "refactor" ? "safe_refactor_agent"
          : issueTicket.route === "fix" ? "bugfix_agent" : "feature_agent"
        : null
  );
  const showIssuePrompt = !busy && Boolean(onIssueAction) && Boolean(issueAgent) &&
    lastAssistant?.route === "issue_agent" && lastAssistant.result?.status === "completed" &&
    issueTicket?.type !== "invalid" && !(issueTicket?.missing_info?.length) &&
    (lastAssistant.issue_followup?.decision ?? "pending") === "pending" &&
    (resultRepo ?? session?.repo_path) === repoPath &&
    pendingApprovals.length === 0;
  const issueAgentLabel = issueAgent === "bugfix_agent" ? "BugFixAgent để sửa lỗi trong sandbox"
    : issueAgent === "feature_agent" ? "FeatureAgent để triển khai tính năng trong sandbox"
      : issueAgent === "safe_refactor_agent" ? "SafeRefactorAgent để refactor trong sandbox"
        : "QAAgent để trả lời dựa trên mã nguồn";
  const issuePrompt = showIssuePrompt && lastAssistant && (
    <div className="cc-inline-approval cc-dock-approval" role="region" aria-label="Xác nhận xử lý phiếu issue">
      <div className="cc-inline-approval-q">
        <span className="cc-inline-prompt-mark">?</span>
        <span>Đã tạo phiếu issue. Bạn có muốn gọi <strong>{issueAgentLabel}</strong> không?</span>
      </div>
      <div className="cc-inline-approval-opts">
        <button type="button" className="cc-cli-opt is-approve"
          onClick={() => { void onIssueAction?.(lastAssistant.id, "approve"); }}>
          <span className="cc-cli-num">1.</span> Có, thực hiện
        </button>
        <button type="button" className="cc-cli-opt is-reject"
          onClick={() => { void onIssueAction?.(lastAssistant.id, "skip"); }}>
          <span className="cc-cli-num">2.</span> Bỏ qua
        </button>
      </div>
    </div>
  );
  const showFixPrompt =
    !busy &&
    sameWorkspace &&
    Boolean(onRunBugFix) &&
    lastAssistant?.route !== "issue_agent" &&
    ((lastAssistant?.result?.ticket?.route === "fix" && lastAssistant.result.status === "completed") ||
      (lastAssistant?.route === "bugfix_agent" && lastAssistant.result?.status === "needs_user")) &&
    !dismissedPromptIds.has(`fix:${lastAssistant.id}`);

  const showPatchPrompt =
    !busy &&
    sameWorkspace &&
    !showFixPrompt &&
    !showIssuePrompt &&
    Boolean(onApplyPatch) &&
    lastAssistant?.result?.status === "completed" &&
    Boolean(lastAssistant?.result?.bugfix_report?.diff) &&
    !dismissedPromptIds.has(`patch:${lastAssistant?.id}`);

  const showRevertPrompt =
    !busy &&
    !showFixPrompt &&
    !showIssuePrompt &&
    !showPatchPrompt &&
    lastAssistant?.route !== "feature_agent" &&
    Boolean(onRevertPatch) &&
    Boolean(lastAssistant?.result?.applied && lastAssistant?.result?.backup_id) &&
    !lastAssistant?.result?.rollback_dismissed;

  if (showOptionsView) {

  return (
      <main className="main">
        <header className="chat-header">
          <div className="chat-header-title-group">
            <h1>{session?.title ?? "Slash Commands"}</h1>
          </div>
          {headerControls}
        </header>

        <div className="messages">
          <OptionsStandaloneView
            onPickCommand={(item) => {
              setDraft(item.command);
              handleModeSelect(item.mode);
              setSuggestionsDismissed(true);
              setShowOptionsView(false);
              textareaRef.current?.focus();
            }}
            onClose={() => {
              setShowOptionsView(false);
              textareaRef.current?.focus();
            }}
          />
        </div>

        <div className="composer-dock">
        {issuePrompt}
        {showFixPrompt && lastAssistant && (
          <div className="cc-inline-approval cc-dock-approval" role="region" aria-label="Xác nhận chạy Sandbox">
            <div className="cc-inline-approval-q">
              <span className="cc-inline-prompt-mark">?</span>
              <span>
                Chạy <strong>BugFixAgent</strong> trong bản sao cô lập để tái hiện lỗi &amp; sinh bản vá?
              </span>
            </div>
            <div className="cc-inline-approval-opts">
              <button
                type="button"
                className="cc-cli-opt is-approve"
                onClick={() => {
                  setDismissedPromptIds((prev) => new Set(prev).add(`fix:${lastAssistant.id}`));
                  onRunBugFix?.(
                    lastAssistant.result?.ticket?.summary || lastAssistantPrompt.slice(0, 100) || "Fix reported bug",
                    lastAssistantPrompt || lastAssistant.result?.ticket?.summary || "Fix reported bug",
                    true,
                  );
                }}
              >
                <span className="cc-cli-num">1.</span> Approve &amp; Run Sandbox
              </button>
              <button
                type="button"
                className="cc-cli-opt"
                onClick={() =>
                  onRunBugFix?.(
                    lastAssistant.result?.ticket?.summary || lastAssistantPrompt.slice(0, 100) || "Fix reported bug",
                    lastAssistantPrompt || lastAssistant.result?.ticket?.summary || "Fix reported bug",
                    false,
                  )
                }
              >
                <span className="cc-cli-num">2.</span> Chi tiết / Sửa tham số
              </button>
              <button
                type="button"
                className="cc-cli-opt is-reject"
                onClick={() => setDismissedPromptIds((prev) => new Set(prev).add(`fix:${lastAssistant.id}`))}
              >
                <span className="cc-cli-num">3.</span> Bỏ qua
              </button>
            </div>
          </div>
        )}

        {showPatchPrompt && lastAssistant?.result?.bugfix_report?.diff && (
          <div className="cc-inline-approval cc-dock-approval" role="region" aria-label="Xác nhận áp dụng Patch">
            <div className="cc-inline-approval-q">
              <span className="cc-inline-prompt-mark">?</span>
              <span>
                Áp dụng bản vá từ sandbox vào <strong>{isUploadedRepo(repoPath) ? "bản sao trên máy chủ" : "thư mục dự án"}</strong>?
              </span>
            </div>
            <div className="cc-inline-approval-opts">
              <button
                type="button"
                className="cc-cli-opt is-approve"
                onClick={() => {
                  setDismissedPromptIds((prev) => new Set(prev).add(`patch:${lastAssistant.id}`));
                  onApplyPatch?.(lastAssistant.result!.bugfix_report!.diff!, true);
                }}
              >
                <span className="cc-cli-num">1.</span> Approve &amp; Apply Patch
              </button>
              <button
                type="button"
                className="cc-cli-opt"
                onClick={() => {
                  if (onInspectDiff) {
                    onInspectDiff(lastAssistant.result!.bugfix_report!.diff!);
                  } else {
                    onApplyPatch?.(lastAssistant.result!.bugfix_report!.diff!, false);
                  }
                }}
              >
                <span className="cc-cli-num">2.</span> Xem Trước / Sau trong Code Workspace
              </button>
              <button
                type="button"
                className="cc-cli-opt is-reject"
                onClick={() => setDismissedPromptIds((prev) => new Set(prev).add(`patch:${lastAssistant.id}`))}
              >
                <span className="cc-cli-num">3.</span> Không áp dụng
              </button>
            </div>
          </div>
        )}

        {showRevertPrompt && lastAssistant?.result?.backup_id && (
          <div className="cc-inline-approval cc-dock-approval" role="region" aria-label="Khôi phục bản vá">
            <div className="cc-inline-approval-q">
              <span className="cc-inline-prompt-mark">↺</span>
              <span>
                {isUploadedRepo(repoPath)
                  ? "Đã sửa bản sao trên máy chủ. Bạn có thể tải ZIP trong Code Workspace."
                  : "Đã áp dụng bản vá vào repo."} Bạn có muốn <strong>hoàn tác bản vá này</strong> không?
              </span>
            </div>
            <div className="cc-inline-approval-opts">
              <button
                type="button"
                className="cc-cli-opt is-approve"
                onClick={() => {
                  onRevertPatch?.(lastAssistant.result!.backup_id!);
                }}
              >
                <span className="cc-cli-num">1.</span> Khôi phục lại code gốc (Rollback)
              </button>
              <button
                type="button"
                className="cc-cli-opt is-reject"
                onClick={() => onKeepPatch?.(lastAssistant.result!.backup_id!)}
              >
                <span className="cc-cli-num">2.</span> Giữ nguyên bản vá
              </button>
            </div>
          </div>
        )}
        {composer}
      </div>
      </main>
    );
  }

  if (inspectedLog) {

  return (
      <main className="main">
        <header className="chat-header">
          <div className="chat-header-title-group">
            <button
              type="button"
              className="log-screen-back-btn"
              onClick={() => onCloseInspectedLog?.()}
            >
              ← Back to Chat
            </button>
            <h1>Session Log Inspector</h1>
          </div>
          {headerControls}
        </header>

        <LogInspectorStandaloneView
          entry={inspectedLog}
          onSelectStep={(step) => {
            if (!onSelectInspectedLog) return;
            const prefix = inspectedLog.uid.split(":")[0];
            onSelectInspectedLog({
              ...inspectedLog,
              uid: `${prefix}:${step.key}`,
              step,
            });
          }}
          onOpenFile={onOpenFile}
          onOpenAgentCode={onOpenAgentCode}
          onSendErrorToCi={(logText) => {
            onCloseInspectedLog?.();
            setDraft(`/ci ${logText}`);
          }}
          repoPath={repoPath}
        />
      </main>
    );
  }

  if (isEmpty) {

  return (
      <main className="main main-empty">
        <header className="chat-header chat-header-empty">
          <div className="header-spacer" />
          {headerControls}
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
          <div className="hint" aria-label="Keyboard shortcuts">
            <span className="hint-item"><kbd>Enter</kbd> to send</span>
            <span className="hint-item"><kbd>Shift + Enter</kbd> new line</span>
            <span className="hint-item"><kbd>/</kbd> or <kbd>/option</kbd> for commands</span>
          </div>
          {error && (
            <div className="error-banner error-banner-with-actions" role="alert">
              <span className="error-banner-text">{error}</span>
              <div className="error-banner-actions">
                <button
                  type="button"
                  className="error-action-btn"
                  onClick={() => void navigator.clipboard?.writeText(error)}
                  title="Copy nội dung lỗi"
                >
                  Copy lỗi
                </button>
                <button
                  type="button"
                  className="error-action-btn"
                  onClick={() => setDraft(`/ci ${error}`)}
                  title="Đưa lỗi này vào /ci để phân tích"
                >
                  Dán vào /ci
                </button>
              </div>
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
        {headerControls}
      </header>

      <div className="messages">
        <div className="thread">
          {messages.map((message, idx) => {
            let promptText = "Assistant run";
            for (let k = idx - 1; k >= 0; k--) {
              if (messages[k].role === "user") {
                promptText = messages[k].content;
                break;
              }
            }

  return (
              <MessageBubble
                key={message.id}
                message={message}
                sessionId={session?.id}
                userPrompt={promptText}
                onOpenFile={onOpenFile}
                onOpenApprovalModal={onOpenApprovalModal}
                onInspectDiff={onInspectDiff}
                onReviewDiff={busy ? undefined : diff => { void onSend(`/review\n${diff}`); }}
                onInspectStep={
                  onSelectInspectedLog
                    ? (step, turnSteps) =>
                        onSelectInspectedLog({
                          uid: `${message.id}:${step.key}`,
                          prompt: promptText,
                          createdAt: message.created_at,
                          step,
                          turnSteps,
                          turnResult: message.result ?? message.outcome?.result ?? undefined,
                        })
                    : undefined
                }
              />
            );
          })}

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
                  <LiveActivity mode={pendingMode} events={liveEvents} />
                </div>
              </div>
            </>
          )}
          {error && (
            <div className="error-banner error-banner-with-actions" role="alert">
              <span className="error-banner-text">{error}</span>
              <div className="error-banner-actions">
                <button
                  type="button"
                  className="error-action-btn"
                  onClick={() => void navigator.clipboard?.writeText(error)}
                  title="Copy nội dung lỗi"
                >
                  Copy lỗi
                </button>
                <button
                  type="button"
                  className="error-action-btn"
                  onClick={() => setDraft(`/ci ${error}`)}
                  title="Đưa lỗi này vào /ci để phân tích"
                >
                  Dán vào /ci
                </button>
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>
      </div>

      <div className="composer-dock">
        {issuePrompt}
        {showFixPrompt && lastAssistant && (
          <div className="cc-inline-approval cc-dock-approval" role="region" aria-label="Xác nhận chạy Sandbox">
            <div className="cc-inline-approval-q">
              <span className="cc-inline-prompt-mark">?</span>
              <span>
                Chạy <strong>BugFixAgent</strong> trong bản sao cô lập để tái hiện lỗi &amp; sinh bản vá?
              </span>
            </div>
            <div className="cc-inline-approval-opts">
              <button
                type="button"
                className="cc-cli-opt is-approve"
                onClick={() => {
                  setDismissedPromptIds((prev) => new Set(prev).add(`fix:${lastAssistant.id}`));
                  onRunBugFix?.(
                    lastAssistant.result?.ticket?.summary || lastAssistantPrompt.slice(0, 100) || "Fix reported bug",
                    lastAssistantPrompt || lastAssistant.result?.ticket?.summary || "Fix reported bug",
                    true,
                  );
                }}
              >
                <span className="cc-cli-num">1.</span> Approve &amp; Run Sandbox
              </button>
              <button
                type="button"
                className="cc-cli-opt"
                onClick={() =>
                  onRunBugFix?.(
                    lastAssistant.result?.ticket?.summary || lastAssistantPrompt.slice(0, 100) || "Fix reported bug",
                    lastAssistantPrompt || lastAssistant.result?.ticket?.summary || "Fix reported bug",
                    false,
                  )
                }
              >
                <span className="cc-cli-num">2.</span> Chi tiết / Sửa tham số
              </button>
              <button
                type="button"
                className="cc-cli-opt is-reject"
                onClick={() => setDismissedPromptIds((prev) => new Set(prev).add(`fix:${lastAssistant.id}`))}
              >
                <span className="cc-cli-num">3.</span> Bỏ qua
              </button>
            </div>
          </div>
        )}

        {showPatchPrompt && lastAssistant?.result?.bugfix_report?.diff && (
          <div className="cc-inline-approval cc-dock-approval" role="region" aria-label="Xác nhận áp dụng Patch">
            <div className="cc-inline-approval-q">
              <span className="cc-inline-prompt-mark">?</span>
              <span>
                Áp dụng bản vá từ sandbox vào <strong>{isUploadedRepo(repoPath) ? "bản sao trên máy chủ" : "thư mục dự án"}</strong>?
              </span>
            </div>
            <div className="cc-inline-approval-opts">
              <button
                type="button"
                className="cc-cli-opt is-approve"
                onClick={() => {
                  setDismissedPromptIds((prev) => new Set(prev).add(`patch:${lastAssistant.id}`));
                  onApplyPatch?.(lastAssistant.result!.bugfix_report!.diff!, true);
                }}
              >
                <span className="cc-cli-num">1.</span> Approve &amp; Apply Patch
              </button>
              <button
                type="button"
                className="cc-cli-opt"
                onClick={() => {
                  if (onInspectDiff) {
                    onInspectDiff(lastAssistant.result!.bugfix_report!.diff!);
                  } else {
                    onApplyPatch?.(lastAssistant.result!.bugfix_report!.diff!, false);
                  }
                }}
              >
                <span className="cc-cli-num">2.</span> Xem Trước / Sau trong Code Workspace
              </button>
              <button
                type="button"
                className="cc-cli-opt is-reject"
                onClick={() => setDismissedPromptIds((prev) => new Set(prev).add(`patch:${lastAssistant.id}`))}
              >
                <span className="cc-cli-num">3.</span> Không áp dụng
              </button>
            </div>
          </div>
        )}

        {showRevertPrompt && lastAssistant?.result?.backup_id && (
          <div className="cc-inline-approval cc-dock-approval" role="region" aria-label="Khôi phục bản vá">
            <div className="cc-inline-approval-q">
              <span className="cc-inline-prompt-mark">↺</span>
              <span>
                {isUploadedRepo(repoPath)
                  ? "Đã sửa bản sao trên máy chủ. Bạn có thể tải ZIP trong Code Workspace."
                  : "Đã áp dụng bản vá vào repo."} Bạn có muốn <strong>hoàn tác bản vá này</strong> không?
              </span>
            </div>
            <div className="cc-inline-approval-opts">
              <button
                type="button"
                className="cc-cli-opt is-approve"
                onClick={() => {
                  onRevertPatch?.(lastAssistant.result!.backup_id!);
                }}
              >
                <span className="cc-cli-num">1.</span> Khôi phục lại code gốc (Rollback)
              </button>
              <button
                type="button"
                className="cc-cli-opt is-reject"
                onClick={() => onKeepPatch?.(lastAssistant.result!.backup_id!)}
              >
                <span className="cc-cli-num">2.</span> Giữ nguyên bản vá
              </button>
            </div>
          </div>
        )}
        {composer}
      </div>
    </main>
  );
}

function cleanAssistantReply(raw: string, hasTicket = false): string {
  const text = raw.trim();
  if (!text) return "";

  // Format standard needs_user boilerplate cleanly without repeating the bullet list inline
  const needsInfoMatch = /^More information is needed before this issue can be handled:\s*([^\n]+)\n+((?:\s*[-*•]\s+.+(?:\n|$))+)/i.exec(text);
  if (needsInfoMatch) {
    const inlinePart = needsInfoMatch[1].trim().toLowerCase();
    const bulletsPart = needsInfoMatch[2].trim();
    const firstBullet = bulletsPart.split(/\r?\n/)[0]?.replace(/^\s*[-*•]\s+/, "").trim().toLowerCase() ?? "";
    if (firstBullet && inlinePart.includes(firstBullet.slice(0, Math.min(24, firstBullet.length)))) {
      return `Cần thêm thông tin để tiếp tục xử lý. Vui lòng làm rõ các ý sau:\n\n${bulletsPart}`;
    }
  }

  // Format standard triage boilerplate into a concise AGY CLI intro sentence when a structured report follows
  if (hasTicket) {
    const classifiedMatch = /^Classified the issue as '([^']+)' \(priority ([^)]+)\) and routed it to the '([^']+)' branch/i.exec(text);
    if (classifiedMatch) {
      const [, issueType, priority, route] = classifiedMatch;
      return `Đã phân tích xong và phân loại issue là \`${issueType}\` (\`${priority}\`), định tuyến sang nhánh \`${route}\` (chế độ hiện tại chỉ phân tích, chưa tự động sửa mã nguồn). Chi tiết báo cáo bên dưới:`;
    }
  }

  return text;
}

function FeatureTaskPlaceholderCard({
  task,
  sessionId,
  onOpenFile,
  onInspectDiff,
}: {
  task: FeatureTaskSummary;
  sessionId?: string;
  onOpenFile?: (path: string, startLine?: number, endLine?: number) => void;
  onInspectDiff?: (diff: string) => void;
}) {
  const params = new URLSearchParams({ task: task.task_id });
  if (task.repo_path && !currentAccountId()) params.set("repo", task.repo_path);
  if (sessionId) params.set("session", sessionId);
  const href = `?${params}`;

  const statusText = task.applied
    ? "Đã áp dụng"
    : task.reverted
      ? "Đã hoàn tác"
      : task.status === "completed"
        ? "Completed (chưa áp dụng)"
        : task.status === "needs_user"
          ? "Needs approval"
          : task.status === "blocked"
            ? "Blocked"
            : task.status === "failed"
              ? "Failed"
              : task.status;

  const statusClass = task.applied
    ? "is-applied"
    : task.reverted
      ? "is-reverted"
      : `is-${task.status}`;

  return (
    <section className="feature-task-placeholder" aria-label={`Feature Task ${task.task_id}`}>
      <div className="feature-task-placeholder-head">
        <div className="feature-task-placeholder-title-group">
          <span className="feature-task-badge">Feature Task · UC-04</span>
          <code className="feature-task-id">{task.task_id}</code>
        </div>
        <span className={`feature-task-pill ${statusClass}`}>{statusText}</span>
      </div>
      <div className="feature-task-placeholder-goal">
        {task.goal || task.title || task.task_id}
      </div>
      {typeof task.steps_total === "number" && task.steps_total > 0 && (
        <div className="feature-task-placeholder-meta">
          Tiến độ kế hoạch: {task.steps_done ?? 0}/{task.steps_total} bước hoàn thành
        </div>
      )}
      {task.files_changed && task.files_changed.length > 0 && (
        <div className="feature-task-files">
          {task.files_changed.map((file) => (
            <button
              key={file}
              type="button"
              className="citation-chip"
              onClick={() => onOpenFile?.(file, 1, 1)}
              title={`Mở ${file} trong Code Workspace`}
            >
              <code>{file}</code>
            </button>
          ))}
        </div>
      )}
      <div className="feature-task-placeholder-actions">
        <a className="feature-task-open-btn" href={href}>
          Mở Feature Task →
        </a>
        {task.diff && onInspectDiff && (
          <button
            type="button"
            className="feature-task-diff-btn"
            onClick={() => onInspectDiff(task.diff!)}
          >
            Xem Diff
          </button>
        )}
      </div>
    </section>
  );
}

export function MessageBubble({
  message,
  sessionId,
  userPrompt: _userPrompt,
  onOpenFile,
  onOpenApprovalModal,
  onInspectDiff,
  onReviewDiff,
  onInspectStep,
}: {
  message: ChatMessage;
  sessionId?: string;
  userPrompt?: string;
  onOpenFile?: (path: string, startLine?: number, endLine?: number) => void;
  onOpenApprovalModal?: (approval: ApprovalRequest) => void;
  onInspectDiff?: (diff: string) => void;
  onReviewDiff?: (diff: string) => void;
  onInspectStep?: (step: InspectedLogEntry["step"], turnSteps: InspectedLogEntry["step"][]) => void;
}) {
  const inlineCitations = useMemo(() => parseInlineCitations(message.content || ""), [message.content]);

  const allCitations = useMemo(() => {
    const affected = (message.result?.ticket?.affected_files ?? []).map((f) => ({
      file_path: f,
      start_line: 1,
      end_line: 1,
    }));
    const bugfixFiles = (
      (message.result?.bugfix_report as { files_changed?: string[] } | undefined)?.files_changed ?? []
    ).map((f) => ({
      file_path: f,
      start_line: 1,
      end_line: 1,
    }));
    const structured = [
      ...(message.citations ?? []),
      ...(message.outcome?.citations ?? []),
      ...(message.result?.citations ?? []),
      ...(message.result?.ticket?.citations ?? []),
      ...affected,
      ...bugfixFiles,
    ];
    return deduplicateCitations([...structured, ...inlineCitations]);
  }, [
    message.citations,
    message.outcome?.citations,
    message.result?.citations,
    message.result?.ticket?.citations,
    message.result?.ticket?.affected_files,
    message.result?.bugfix_report,
    inlineCitations,
  ]);

  const messageApprovals = useMemo(() => {
    const approvals = [
      ...(message.approval_requests ?? []),
      ...(message.result?.approval_requests ?? []),
      ...(message.outcome?.approval_requests ?? []),
    ];
    return Array.from(new Map(approvals.map((approval) => [approval.approval_id, approval])).values());
  }, [message.approval_requests, message.result?.approval_requests, message.outcome?.approval_requests]);

  const trace = message.result?.trace ?? message.outcome?.result?.trace ?? [];
  const resultStatus = message.result?.status ?? message.outcome?.status;
  const isCiRoute = message.route === "ci_agent";
  const bugfixReport = message.result?.bugfix_report as
    | {
        status?: string;
        stop_reason?: string;
        diff?: string;
        files_changed?: string[];
        ci_diagnosis?: { category?: string };
      }
    | undefined;
  const hasBugfixDiff = Boolean(bugfixReport?.diff?.trim());
  const showTicket =
    !isCiRoute &&
    !!message.result &&
    ((!!message.result.ticket && (message.route === "issue_agent" || !message.route)) ||
      hasBugfixDiff ||
      (message.result.warnings?.length ?? 0) > 0 ||
      (message.result.evidence?.length ?? 0) > 0);
  const metaPills = useMemo(() => {
    if (bugfixReport) {
      const pills: Array<{ label: string; cls: string }> = [];
      const stLabel =
        bugfixReport.status === "success"
          ? "Trạng thái: thành công"
          : `Kết quả: ${bugfixReport.stop_reason || bugfixReport.status || "failed"}`;
      pills.push({ label: stLabel, cls: "meta-pill-type" });
      if (bugfixReport.files_changed?.length) {
        pills.push({ label: `Sửa ${bugfixReport.files_changed.length} file`, cls: "meta-pill-route" });
      } else if (bugfixReport.ci_diagnosis?.category) {
        pills.push({ label: `Phân loại: ${bugfixReport.ci_diagnosis.category}`, cls: "meta-pill-route" });
      }
      return pills;
    }
    const t = message.result?.ticket;
    if (!t) return [] as Array<{ label: string; cls: string }>;
    if (isCiRoute) {
      return t.priority_reason ? [{ label: t.priority_reason, cls: "meta-pill-type" }] : [];
    }
    const pills: Array<{ label: string; cls: string }> = [];
    if (t.type) pills.push({ label: `Loại: ${t.type}`, cls: "meta-pill-type" });
    if (t.route) pills.push({ label: `Đề xuất: ${t.route}`, cls: "meta-pill-route" });
    return pills;
  }, [message.result?.ticket, bugfixReport, isCiRoute]);
  const displayReplyText = useMemo(() => {
    const raw = message.content || "";
    const t = message.result?.ticket;
    const isBoilerplateTriage =
      !raw.trim() || raw.trim().startsWith("Đã phân tích xong và phân loại");
    if (!showTicket && !isCiRoute && !bugfixReport && t && isBoilerplateTriage) {
      const blocks: string[] = [];
      if (t.summary) {
        blocks.push(t.summary);
      }
      const reproSteps = t.reproduction_steps;
      if (reproSteps?.length) {
        blocks.push(`**Cách tái hiện:** ${reproSteps.join(" -> ")}`);
      }
      if (t.clarification_questions?.length) {
        blocks.push(`**Cần làm rõ:** ${t.clarification_questions.join(", ")}`);
      }
      if (blocks.length > 0) {
        return blocks.join("\n\n");
      }
    }
    const cleaned = cleanAssistantReply(raw, showTicket);
    if (allCitations.length > 0) {
      return cleaned.replace(/\n*Nguồn:\s*[^\n]+$/m, "").trim();
    }
    return cleaned;
  }, [message.content, message.result?.ticket, isCiRoute, bugfixReport, showTicket, allCitations.length]);

  if (message.role === "user") {

  return (
      <div className="msg user" data-message-id={message.id}>
        <div className="user-col">
          <div className="bubble">{message.content}</div>
          <MessageActions text={message.content} createdAt={message.created_at} align="end" />
        </div>
      </div>
    );
  }


  return (
    <div className="msg assistant" data-message-id={message.id}>
      <div className="avatar" aria-hidden="true" />
      <div className="assistant-body">
        {(message.route || message.grounded || message.insufficient_evidence || metaPills.length > 0) && (
          <div className="assistant-meta-row">
            {message.route && (
              <span className="route-tag">{ROUTE_LABEL[message.route] ?? message.route}</span>
            )}
            {metaPills.map((p, idx) => (
              <span key={idx} className={`grounded-badge ${p.cls}`}>{p.label}</span>
            ))}
            {message.grounded && <span className="grounded-badge ok">Grounded in repo</span>}
            {message.insufficient_evidence && (
              <span className="grounded-badge warn">Insufficient evidence</span>
            )}
          </div>
        )}

        {trace.length > 0 && (
          <AgentTrace
            trace={trace}
            failed={resultStatus === "failed"}
            onOpenFile={onOpenFile ? (path) => onOpenFile(path) : undefined}
            onInspectStep={onInspectStep}
          />
        )}

        <div className="reply">
          <Markdown text={displayReplyText} onOpenFile={onOpenFile} />
          {message.result?.specialist_report && (
            <details className="specialist-report">
              <summary>Báo cáo đầy đủ (JSON)</summary>
              <pre><code>{JSON.stringify(message.result.specialist_report, null, 2)}</code></pre>
            </details>
          )}
        </div>

        {message.result?.feature_task && (
          <FeatureTaskPlaceholderCard
            task={message.result.feature_task}
            sessionId={sessionId}
            onOpenFile={onOpenFile}
            onInspectDiff={onInspectDiff}
          />
        )}

        {message.result?.review_report && message.result.review_diff && (
          <ReviewPanel report={message.result.review_report} diff={message.result.review_diff} onOpenFile={onOpenFile} />
        )}

        {showTicket && message.result && (
          <TicketCard
            result={message.result}
            onOpenFile={onOpenFile}
            onInspectDiff={onInspectDiff}
            onReviewDiff={onReviewDiff}
          />
        )}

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


function OptionsStandaloneView({
  onPickCommand,
  onClose,
}: {
  onPickCommand: (item: UsecaseSuggestion) => void;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [selectedItem, setSelectedItem] = useState<UsecaseSuggestion | null>(null);
  const q = query.trim().toLowerCase();

  const commands = USECASE_SUGGESTIONS.filter(
    (s) =>
      s.id !== "all-options" &&
      (!q ||
        s.prefix.toLowerCase().includes(q) ||
        s.name.toLowerCase().includes(q) ||
        s.description.toLowerCase().includes(q) ||
        s.usecaseCode.toLowerCase().includes(q)),
  );


  return (
    <div className="options-standalone-view">
      <div className="options-standalone-topbar">
        <div className="options-reply-search">
          <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <circle cx="11" cy="11" r="7" />
            <path d="M21 21l-4.35-4.35" strokeLinecap="round" />
          </svg>
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Tra cứu lệnh slash command (ví dụ: /ask, /issue, Q&A)…"
            autoFocus
          />
          {query && (
            <button type="button" className="options-search-clear" onClick={() => setQuery("")}>
              ×
            </button>
          )}
        </div>
        <button type="button" className="options-standalone-close" onClick={onClose} title="Đóng">
          ✕
        </button>
      </div>

      {commands.length > 0 ? (
        <div className="options-tile-grid">
          {commands.map((item) => (
            <button
              key={item.id}
              type="button"
              className="options-tile-card"
              onClick={() => setSelectedItem(item)}
            >
              <div className="options-tile-top">
                <code className="suggestion-prefix">{item.prefix}</code>
                <span className={`suggestion-badge ${item.usecaseCode === "UC-02" ? "rag" : "triage"}`}>
                  {item.usecaseCode}
                </span>
              </div>
              <div className="options-tile-body">
                <div className="options-tile-title">{item.name}</div>
                <div className="options-tile-desc">{item.description}</div>
              </div>
              <div className="options-tile-footer">
                <span>Xem chi tiết →</span>
              </div>
            </button>
          ))}
        </div>
      ) : (
        <div className="options-empty">Không tìm thấy lệnh phù hợp với “{query}”.</div>
      )}

      {selectedItem && (
        <div
          className="confirm-modal-overlay"
          role="dialog"
          aria-modal="true"
          aria-label={`Command ${selectedItem.prefix}`}
          onClick={() => setSelectedItem(null)}
          onKeyDown={(e) => {
            if (e.key === "Escape") setSelectedItem(null);
          }}
        >
          <div className="command-detail-modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="command-detail-modal-head">
              <div className="command-detail-badges">
                <code className="suggestion-prefix">{selectedItem.prefix}</code>
                <span className={`suggestion-badge ${selectedItem.usecaseCode === "UC-02" ? "rag" : "triage"}`}>
                  {selectedItem.usecaseCode}
                </span>
              </div>
              <button
                type="button"
                className="options-standalone-close"
                onClick={() => setSelectedItem(null)}
                aria-label="Close"
              >
                ✕
              </button>
            </div>

            <h3 className="command-detail-title">{selectedItem.name}</h3>
            <p className="command-detail-desc">{selectedItem.description}</p>

            <div className="command-detail-info-box">
              <div className="options-detail-row">
                <span className="options-detail-label">Cú pháp:</span>
                <code>{selectedItem.prefix} &lt;nội dung yêu cầu&gt;</code>
              </div>
              <div className="options-detail-row">
                <span className="options-detail-label">Chế độ:</span>
                <span>
                  {selectedItem.mode === "rag"
                    ? "Codebase Q&A (Hỏi đáp kèm trích dẫn)"
                    : "Issue Triage (Phân tích & tạo ticket)"}
                </span>
              </div>
              <div className="options-detail-row">
                <span className="options-detail-label">Ví dụ:</span>
                <code>{selectedItem.example}</code>
              </div>
            </div>

            <div className="command-detail-actions">
              <button
                type="button"
                className="confirm-btn-cancel"
                onClick={() => setSelectedItem(null)}
              >
                Đóng
              </button>
              <button
                type="button"
                className="options-use-btn"
                onClick={() => {
                  const chosen = selectedItem;
                  setSelectedItem(null);
                  onPickCommand(chosen);
                }}
              >
                Dùng lệnh {selectedItem.prefix} →
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function formatStepPillLabel(step: InspectedLogEntry["step"]): string {
  if (step.tool === "search_code" && step.detail) {
    const keyword = step.detail.split("→")[0]?.trim();
    if (keyword) return `search: ${keyword}`;
  }
  if (step.tool === "read_file" && step.filePath) {
    const fileName = step.filePath.split(/[/\\]/).pop() || step.filePath;
    return `read: ${fileName}`;
  }
  if (step.tool === "list_files" && step.detail) {
    return `list (${step.detail})`;
  }
  if (step.kind === "ROUTE") {
    return step.title.replace(/^route\s*→\s*/i, "route: ").replace(/^next\s*→\s*/i, "ticket: ");
  }
  return step.title;
}

const KEY_LABELS: Record<string, string> = {
  subdirectory: "Thư mục quét",
  extensions: "Đuôi tệp lọc",
  query: "Từ khóa tìm",
  path: "Đường dẫn tệp",
  file_extensions: "Đuôi tệp lọc",
  is_regex: "Tìm theo Regex",
  case_sensitive: "Phân biệt hoa/thường",
  max_results: "Giới hạn tối đa",
  context_lines: "Số dòng ngữ cảnh",
  match_count: "Số vị trí khớp",
  matches: "Các vị trí khớp",
  file_count: "Số tệp tìm thấy",
  files: "Danh sách tệp",
  file_path: "Tệp đã đọc",
  total_lines: "Tổng số dòng",
  truncated: "Độ đầy đủ kết quả",
  route: "Nhánh định tuyến",
  next: "Hướng xử lý tiếp theo",
  selected: "Agent được chọn",
  model: "Mô hình AI",
  provider: "Nhà cung cấp",
  valid: "Kiểm tra hợp lệ",
  skill: "Kỹ năng thực thi",
  reason: "Lý do",
  attempt: "Lần thử",
  errors: "Danh sách lỗi",
  warnings: "Cảnh báo",
  start_line: "Từ dòng",
  end_line: "Đến dòng",
  char_count: "Số ký tự đọc",
  line_count: "Số dòng đọc",
  files_read: "Số tệp đã đọc",
  sources_count: "Số nguồn bằng chứng",
  tools: "Công cụ đã dùng",
  source_count: "Số nguồn thu thập",
  files_found: "Số tệp tìm thấy",
  keywords: "Từ khóa đã tìm",
};

function formatHumanValue(key: string, val: unknown): string {
  if (key === "subdirectory" && (val === "" || val === null || val === undefined)) {
    return "Toàn bộ repo (thư mục gốc)";
  }
  if (key === "truncated" && typeof val === "boolean") {
    return val ? "Bị cắt bớt do vượt giới hạn" : "Đầy đủ (không bị cắt)";
  }
  if (typeof val === "boolean") {
    return val ? "Có" : "Không";
  }
  if (val === null || val === undefined || val === "") return "—";
  if (typeof val === "string" || typeof val === "number") return String(val);
  if (Array.isArray(val)) {
    if (val.length === 0) return "Không có";
    if (val.every((x) => typeof x === "string" || typeof x === "number")) {
      return val.join(", ");
    }
    return `${val.length} mục`;
  }
  if (typeof val === "object") {
    return JSON.stringify(val);
  }
  return String(val);
}

function buildLangfuseMetadata(step: InspectedLogEntry["step"]): {
  spanType: string;
  seqRange: string;
  timeRange: string;
} {
  const spanType =
    step.kind === "LLM"
      ? "GENERATION"
      : step.kind === "CHECK"
        ? "GUARDRAIL"
        : step.kind === "SKILL" || step.kind === "ROUTE"
          ? "SPAN"
          : "TOOL";
  const seqs = step.raw
    .map((r) => (r as Record<string, unknown>).seq)
    .filter((s): s is number => typeof s === "number");
  const seqRange =
    seqs.length === 0
      ? "—"
      : seqs.length === 1
        ? `#${seqs[0]}`
        : `#${Math.min(...seqs)} → #${Math.max(...seqs)}`;

  const timestamps = step.raw
    .map((r) => (r as Record<string, unknown>).ts)
    .filter((t): t is string => typeof t === "string");
  const fmtTs = (iso: string) => {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleTimeString("en-GB", {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
    });
  };
  const timeRange =
    timestamps.length === 0
      ? "—"
      : timestamps.length === 1
        ? fmtTs(timestamps[0])
        : `${fmtTs(timestamps[0])} → ${fmtTs(timestamps[timestamps.length - 1])}`;

  return { spanType, seqRange, timeRange };
}

interface LineageEndpoint {
  label: string;
  note?: string;
  step?: InspectedLogEntry["step"];
}

function resolveStepLineage(
  stepIndex: number,
  turnSteps: InspectedLogEntry["step"][],
  prompt: string,
): {
  sources: LineageEndpoint[];
  targets: LineageEndpoint[];
} {
  const current = turnSteps[stepIndex];
  const prev = stepIndex > 0 ? turnSteps[stepIndex - 1] : undefined;
  const next = stepIndex < turnSteps.length - 1 ? turnSteps[stepIndex + 1] : undefined;

  const isToolStep = (s?: InspectedLogEntry["step"]) =>
    Boolean(s && ["LIST", "SEARCH", "READ", "CMD", "TEST", "PATCH", "RAG", "INDEX"].includes(s.kind));

  const skillIndex = turnSteps.findIndex((s) => s.kind === "SKILL");
  const skillHub = skillIndex >= 0 ? turnSteps[skillIndex] : undefined;
  const toolEntries = turnSteps
    .map((s, idx) => ({ s, idx }))
    .filter(({ s }) => isToolStep(s));
  const firstTool = toolEntries[0];
  const lastTool = toolEntries[toolEntries.length - 1];
  const routeEntry = turnSteps.find((s) => s.kind === "ROUTE" && !s.title.startsWith("next"));
  const llmEntries = turnSteps
    .map((s, idx) => ({ s, idx }))
    .filter(({ s }) => s.kind === "LLM");
  const checkEntries = turnSteps
    .map((s, idx) => ({ s, idx }))
    .filter(({ s }) => s.kind === "CHECK");
  const finalRouteIndex = turnSteps.findIndex((s) => s.kind === "ROUTE" && s.title.startsWith("next"));
  const finalRoute = finalRouteIndex >= 0 ? turnSteps[finalRouteIndex] : undefined;

  const sources: LineageEndpoint[] = [];
  const targets: LineageEndpoint[] = [];

  if (!current) return { sources, targets };

  if (stepIndex === 0) {
    sources.push({
      label: `Câu hỏi: "${prompt.slice(0, 40)}${prompt.length > 40 ? "…" : ""}"`,
    });
  } else if (current.kind === "SKILL") {
    if (routeEntry) {
      sources.push({
        label: `#${turnSteps.indexOf(routeEntry) + 1} ${formatStepPillLabel(routeEntry)}`,
        note: "điều hướng vào",
        step: routeEntry,
      });
    }
    if (lastTool) {
      sources.push({
        label: `#${lastTool.idx + 1} ${formatStepPillLabel(lastTool.s)}`,
        note: "kết quả từ tools",
        step: lastTool.s,
      });
    }
  } else if (current.kind === "LLM") {
    sources.push({
      label: `Câu hỏi gốc`,
    });
    if (skillHub) {
      sources.push({
        label: `#${skillIndex + 1} ${skillHub.title}`,
        note: "ngữ cảnh mã nguồn",
        step: skillHub,
      });
    } else if (prev) {
      sources.push({
        label: `#${stepIndex} ${formatStepPillLabel(prev)}`,
        step: prev,
      });
    }
    if (checkEntries.length > 0 && (llmEntries.length > 1 || checkEntries[0].idx > stepIndex)) {
      const checkItem = checkEntries[0];
      sources.push({
        label: `#${checkItem.idx + 1} ${checkItem.s.title}`,
        note: "nhánh retry nếu lỗi",
        step: checkItem.s,
      });
    }
  } else if (prev) {
    sources.push({
      label: `#${stepIndex} ${formatStepPillLabel(prev)}`,
      step: prev,
    });
  }

  // Targets
  if (current.kind === "SKILL") {
    if (firstTool) {
      targets.push({
        label: `#${firstTool.idx + 1} ${formatStepPillLabel(firstTool.s)}`,
        note: "gọi chuỗi tools",
        step: firstTool.s,
      });
    }
    if (llmEntries[0]) {
      targets.push({
        label: `#${llmEntries[0].idx + 1} ${llmEntries[0].s.title}`,
        note: "truyền ngữ cảnh cho LLM",
        step: llmEntries[0].s,
      });
    }
  } else if (isToolStep(current) && lastTool && current.key === lastTool.s.key && skillHub) {
    targets.push({
      label: `#${skillIndex + 1} ${skillHub.title}`,
      note: "tổng hợp về Skill",
      step: skillHub,
    });
  } else if (current.kind === "CHECK") {
    if (finalRoute) {
      targets.push({
        label: `#${finalRouteIndex + 1} ${formatStepPillLabel(finalRoute)}`,
        note: "hợp lệ",
        step: finalRoute,
      });
    } else if (next) {
      targets.push({
        label: `#${stepIndex + 2} ${formatStepPillLabel(next)}`,
        step: next,
      });
    }
    if (llmEntries[0]) {
      targets.push({
        label: `#${llmEntries[0].idx + 1} ${llmEntries[0].s.title}`,
        note: "retry nếu lỗi",
        step: llmEntries[0].s,
      });
    }
  } else if (next) {
    targets.push({
      label: `#${stepIndex + 2} ${formatStepPillLabel(next)}`,
      step: next,
    });
  } else {
    targets.push({ label: "Trả kết quả về khung chat" });
  }

  return { sources, targets };
}

function describeStepMeaning(
  step: InspectedLogEntry["step"],
  inputs: [string, string][],
  outputs: [string, string][],
): string {
  const inObj = Object.fromEntries(inputs);
  const outObj = Object.fromEntries(outputs);

  if (step.kind === "ROUTE") {
    if (step.title.startsWith("next")) {
      const target = outObj.next || step.title.replace(/^next\s*→\s*/i, "");
      return `Sau khi qua bước kiểm duyệt, pipeline chốt hướng đầu ra cuối cùng là "${target}" để trả về giao diện.`;
    }
    const agent = outObj.selected || step.title.replace(/^route\s*→\s*/i, "");
    return `Bộ định tuyến phân loại ý định câu hỏi và điều hướng yêu cầu sang "${agent}" để xử lý.`;
  }
  if (step.kind === "SKILL") {
    return `Kích hoạt skill "${step.title}" nhằm điều phối các công cụ đọc/tìm mã nguồn (${step.detail || "thu thập ngữ cảnh"}), tổng hợp thành bằng chứng gửi cho LLM.`;
  }
  if (step.tool === "list_files") {
    const scope = inObj.subdirectory || "toàn bộ repo";
    const exts = inObj.extensions ? ` (lọc đuôi ${inObj.extensions})` : "";
    const count = outObj.file_count ? ` Kết quả thu được ${outObj.file_count} tệp` : "";
    const fileNames = outObj.files ? `: ${outObj.files}` : "";
    const trunc = outObj.truncated ? ` — ${outObj.truncated.toLowerCase()}.` : ".";
    return `Quét ${scope.toLowerCase()}${exts}.${count}${fileNames}${trunc}`;
  }
  if (step.tool === "search_code") {
    const q = inObj.query ? `"${inObj.query}"` : "từ khóa";
    const exts = inObj.file_extensions ? ` trong các tệp ${inObj.file_extensions}` : "";
    const matchesCount = outObj.match_count ? ` Tìm thấy ${outObj.match_count} vị trí khớp` : "";
    const matchList = outObj.matches ? ` (${outObj.matches})` : "";
    return `Tìm kiếm ${q}${exts} (giới hạn ${inObj.max_results ?? "20"} kết quả).${matchesCount}${matchList}${matchesCount ? "." : ""}`;
  }
  if (step.tool === "read_file") {
    const target = inObj.path || step.filePath || "tệp";
    const lines = outObj.line_count ? ` (${outObj.line_count} dòng)` : "";
    return `Mở và đọc trực tiếp nội dung tệp "${target}"${lines} để làm bằng chứng xác thực cho LLM.`;
  }
  if (step.kind === "LLM") {
    const model = outObj.model ? `mô hình ${outObj.model}` : "mô hình AI";
    const prov = outObj.provider ? ` (qua ${outObj.provider})` : "";
    const dur = step.durationMs ? ` trong ${formatDuration(step.durationMs)}` : "";
    return `Gọi ${model}${prov}${dur} kèm bằng chứng từ gather_context để phân tích và sinh ticket JSON.`;
  }
  if (step.kind === "CHECK") {
    const attempt = outObj.attempt ? ` ở lần thử thứ ${outObj.attempt}` : "";
    const statusText =
      outObj.valid === "Không"
        ? "phát hiện lỗi schema hoặc đường dẫn cần sửa."
        : "dữ liệu hợp lệ, không phát hiện lỗi.";
    return `Kiểm duyệt kết quả từ LLM${attempt} qua Schema Guard và Path Guard — ${statusText}`;
  }
  return step.detail || `Thực thi bước ${step.title}.`;
}

function extractStepIo(step: InspectedLogEntry["step"]) {
  const inputMap = new Map<string, string>();
  const outputMap = new Map<string, string>();
  let errorText: string | null = null;
  let successFlag: boolean | null = null;

  for (const rawItem of step.raw) {
    const rec = rawItem as Record<string, unknown>;
    if (typeof rec.success === "boolean") {
      successFlag = rec.success;
    }
    if (typeof rec.error === "string" && rec.error.trim()) {
      errorText = rec.error.trim();
    }
    if (rec.input && typeof rec.input === "object" && !Array.isArray(rec.input)) {
      for (const [k, v] of Object.entries(rec.input as Record<string, unknown>)) {
        inputMap.set(k, formatHumanValue(k, v));
      }
    }
    if (rec.output && typeof rec.output === "object" && !Array.isArray(rec.output)) {
      for (const [k, v] of Object.entries(rec.output as Record<string, unknown>)) {
        outputMap.set(k, formatHumanValue(k, v));
      }
    }
    for (const [k, v] of Object.entries(rec)) {
      if (["step", "seq", "ts", "tool", "input", "output", "success", "error", "duration_ms"].includes(k)) {
        continue;
      }
      if (v !== undefined && v !== null && String(v).trim() !== "") {
        outputMap.set(k, formatHumanValue(k, v));
      }
    }
  }

  return {
    inputs: Array.from(inputMap.entries()),
    outputs: Array.from(outputMap.entries()),
    errorText,
    successFlag,
  };
}

interface FlowStage {
  id: string;
  title: string;
  subtitle: string;
  hasLoop?: boolean;
  loopLabel?: string;
  hubStep?: { step: InspectedLogEntry["step"]; index: number };
  items: { step: InspectedLogEntry["step"]; index: number }[];
}

function buildExecutionFlowStages(turnSteps: InspectedLogEntry["step"][]): FlowStage[] {
  const indexed = turnSteps.map((step, index) => ({ step, index }));
  const routerEntry: { step: InspectedLogEntry["step"]; index: number }[] = [];
  let skillHub: { step: InspectedLogEntry["step"]; index: number } | undefined;
  const toolEntries: { step: InspectedLogEntry["step"]; index: number }[] = [];
  const llmCheckEntries: { step: InspectedLogEntry["step"]; index: number }[] = [];
  const finalRouteEntries: { step: InspectedLogEntry["step"]; index: number }[] = [];
  const otherEntries: { step: InspectedLogEntry["step"]; index: number }[] = [];

  for (const item of indexed) {
    const { step } = item;
    if (step.kind === "ROUTE" && !step.title.startsWith("next")) {
      routerEntry.push(item);
    } else if (step.kind === "ROUTE" && step.title.startsWith("next")) {
      finalRouteEntries.push(item);
    } else if (step.kind === "SKILL" && !skillHub) {
      skillHub = item;
    } else if (
      step.kind === "LIST" ||
      step.kind === "SEARCH" ||
      step.kind === "READ" ||
      step.kind === "CMD" ||
      step.kind === "TEST" ||
      step.kind === "PATCH" ||
      step.kind === "RAG" ||
      step.kind === "INDEX"
    ) {
      toolEntries.push(item);
    } else if (step.kind === "LLM" || step.kind === "CHECK") {
      llmCheckEntries.push(item);
    } else {
      otherEntries.push(item);
    }
  }

  const stages: FlowStage[] = [];
  if (routerEntry.length > 0) {
    stages.push({
      id: "router",
      title: "1. Định tuyến",
      subtitle: "Phân loại yêu cầu",
      items: routerEntry,
    });
  }
  if (skillHub || toolEntries.length > 0) {
    stages.push({
      id: "context-loop",
      title: "2. Vòng lặp Skill và Tools",
      subtitle: skillHub ? "Thu thập và tổng hợp mã nguồn" : "Gọi công cụ đọc/tìm code",
      hasLoop: toolEntries.length > 1 || Boolean(skillHub && toolEntries.length > 0),
      loopLabel: "↻ Lặp gọi tool & gom bằng chứng về Skill",
      hubStep: skillHub,
      items: toolEntries.length > 0 ? toolEntries : skillHub ? [skillHub] : [],
    });
  }
  if (llmCheckEntries.length > 0) {
    const llmCount = llmCheckEntries.filter((x) => x.step.kind === "LLM").length;
    stages.push({
      id: "reasoning-loop",
      title: "3. Suy luận ↔ Kiểm tra",
      subtitle: llmCount > 1 ? `Có ${llmCount} lượt thử lại (Retry)` : "Sinh kết quả & kiểm duyệt",
      hasLoop: llmCount > 1 || llmCheckEntries.length > 1,
      loopLabel: llmCount > 1 ? "↻ Validation fail → quay lại LLM" : "⇄ LLM sinh output → Guard kiểm tra",
      items: llmCheckEntries,
    });
  }
  if (otherEntries.length > 0) {
    stages.push({
      id: "other",
      title: "Xử lý khác",
      subtitle: "Các bước bổ sung",
      items: otherEntries,
    });
  }
  if (finalRouteEntries.length > 0) {
    stages.push({
      id: "output",
      title: "4. Kết quả cuối",
      subtitle: "Nhánh đầu ra",
      items: finalRouteEntries,
    });
  }

  return stages;
}

interface DynamicArrow {
  id: string;
  d: string;
  kind: "forward" | "branch" | "loop";
  label?: string;
  labelX?: number;
  labelY?: number;
}

function formatCallArgsFromRaw(step: InspectedLogEntry["step"]): string {
  const args: string[] = [];
  for (const item of step.raw) {
    const rec = item as Record<string, unknown>;
    if (rec.input && typeof rec.input === "object" && !Array.isArray(rec.input)) {
      for (const [k, v] of Object.entries(rec.input as Record<string, unknown>)) {
        args.push(`${k}=${JSON.stringify(v)}`);
      }
    }
  }
  return args.join(", ");
}

function describeExecutionMechanism(
  step: InspectedLogEntry["step"],
  outputs: [string, string][],
): {
  method: string;
  funcSignature: string;
  callDetail: string;
} {
  const outObj = Object.fromEntries(outputs);
  const rawArgs = formatCallArgsFromRaw(step);

  if (step.kind === "ROUTE") {
    if (step.title.startsWith("next")) {
      const nextVal = outObj.next || step.title.replace(/^next\s*→\s*/i, "");
      return {
        method: "Hàm Python nội bộ (Validation Routing)",
        funcSignature: `resolve_route(ticket) -> "${nextVal}"`,
        callDetail: "Kiểm tra điều kiện ticket và ánh xạ sang nhánh đầu ra cuối cùng.",
      };
    }
    const chosen = outObj.selected || step.title.replace(/^route\s*→\s*/i, "");
    return {
      method: "HTTP API tới LLM (OpenAICompatibleClient)",
      funcSignature: `route_message(llm, history, user_text, trace) -> {"route": "${chosen}"}`,
      callDetail: "Gửi POST /chat/completions với system prompt phân loại ý định (JSON mode).",
    };
  }
  if (step.kind === "SKILL") {
    const usedTools = outObj.tools || "list_files, search_code, read_file";
    return {
      method: "Python Skill nội bộ (gọi trực tiếp trong tiến trình, không dùng terminal)",
      funcSignature: `gather_context(skill_input, registry) -> GatherContextOutput`,
      callDetail: `Điều phối ToolRegistry gọi tuần tự: ${usedTools} (thu được ${outObj.files_found ?? "?"} tệp, ${outObj.source_count ?? "?"} nguồn).`,
    };
  }
  if (step.tool === "list_files") {
    return {
      method: "File System Tool (Python Path / os.walk trong workspace, không chạy shell)",
      funcSignature: `list_files(${rawArgs || 'subdirectory=""'})`,
      callDetail: "Duyệt cây thư mục an toàn trong phạm vi repo_path và trả về danh sách tệp.",
    };
  }
  if (step.tool === "search_code") {
    return {
      method: "File Search Tool (đọc và khớp chuỗi/regex bằng Python, không chạy shell)",
      funcSignature: `search_code(${rawArgs || 'query="..."'})`,
      callDetail: "Quét nội dung từng tệp hợp lệ trong repo và trích xuất các dòng khớp kèm context.",
    };
  }
  if (step.tool === "read_file") {
    return {
      method: "File Read Tool (Python Path.read_text và Security Policy)",
      funcSignature: `read_file(${rawArgs || `path="${step.filePath ?? "..."}"`})`,
      callDetail: "Kiểm tra policy chặn tệp nhạy cảm (.env, ../) rồi đọc nội dung tệp.",
    };
  }
  if (step.kind === "CMD" || step.kind === "TEST") {
    return {
      method: "Terminal / Subprocess (subprocess.run, shell=False, qua HITL Gate)",
      funcSignature: `${step.tool || "run_command"}(${rawArgs || 'command="..."'})`,
      callDetail: "Thực thi lệnh bên ngoài trong thư mục workspace sau khi qua kiểm tra policy.",
    };
  }
  if (step.kind === "LLM") {
    const model = outObj.model || "configured-model";
    const prov = outObj.provider || "openai_compatible";
    return {
      method: `HTTP API tới LLM (${prov} qua urllib.request -> POST /chat/completions)`,
      funcSignature: `OpenAICompatibleClient(model="${model}").complete(messages, response_format={"type": "json_object"})`,
      callDetail: "Đóng gói system prompt, câu hỏi và bằng chứng từ gather_context thành payload JSON gửi tới model.",
    };
  }
  if (step.kind === "CHECK") {
    const attempt = outObj.attempt ? `attempt=${outObj.attempt}` : "attempt=1";
    const valid = outObj.valid || "Có";
    return {
      method: "Python Guardrails (Pydantic Schema, Path Guard và Ticket Rules)",
      funcSignature: `validate_ticket(ticket, repo_path, ${attempt}) -> valid=${valid}`,
      callDetail: "Đối chiếu kiểu dữ liệu JSON, xác minh affected_files tồn tại trong repo và kiểm tra quy tắc chéo.",
    };
  }
  if (step.kind === "RAG") {
    return {
      method: "RAG Pipeline (AST Chunker, Hybrid Retriever và LLM Citation)",
      funcSignature: `QAAgent.run(${rawArgs || "query, repo_path"})`,
      callDetail: "Tách chunk AST, truy xuất hybrid và xác thực trích dẫn dòng code.",
    };
  }
  return {
    method: "Thực thi nội bộ trong Agent System (Python)",
    funcSignature: `${step.title}(${rawArgs})`,
    callDetail: step.detail || "Xử lý bước nội bộ trong pipeline.",
  };
}

function resolveStepImplementation(step: InspectedLogEntry["step"]): {
  path: string;
  label: string;
  startLine?: number;
  endLine?: number;
} {
  if (step.kind === "ROUTE") {
    if (step.title.startsWith("next")) {
      return {
        path: "src/agent_system/subagents/issue_agent/validation/routing.py",
        label: "validation/routing.py",
        startLine: 1,
        endLine: 45,
      };
    }
    return {
      path: "src/agent_system/orchestrator/router.py",
      label: "orchestrator/router.py",
      startLine: 44,
      endLine: 95,
    };
  }
  if (step.kind === "SKILL") {
    return {
      path: "src/agent_system/subagents/issue_agent/skills/gather_context.py",
      label: "skills/gather_context.py",
      startLine: 1,
      endLine: 60,
    };
  }
  if (step.tool === "list_files") {
    return {
      path: "src/agent_system/subagents/issue_agent/tools/list_files.py",
      label: "tools/list_files.py",
      startLine: 1,
      endLine: 60,
    };
  }
  if (step.tool === "search_code") {
    return {
      path: "src/agent_system/subagents/issue_agent/tools/search_code.py",
      label: "tools/search_code.py",
      startLine: 1,
      endLine: 70,
    };
  }
  if (step.tool === "read_file") {
    return {
      path: "src/agent_system/subagents/issue_agent/tools/read_file.py",
      label: "tools/read_file.py",
      startLine: 1,
      endLine: 60,
    };
  }
  if (step.kind === "LLM") {
    return {
      path: "src/agent_system/subagents/issue_agent/graph.py",
      label: "issue_agent/graph.py",
      startLine: 1,
      endLine: 75,
    };
  }
  if (step.kind === "CHECK") {
    return {
      path: "src/agent_system/subagents/issue_agent/ticket_rules.py",
      label: "issue_agent/ticket_rules.py",
      startLine: 1,
      endLine: 70,
    };
  }
  if (step.kind === "RAG") {
    return {
      path: "src/agent_system/subagents/rag_agent/agent.py",
      label: "rag_agent/agent.py",
      startLine: 33,
      endLine: 110,
    };
  }
  return {
    path: "src/agent_system/orchestrator/graph.py",
    label: "orchestrator/graph.py",
    startLine: 60,
    endLine: 135,
  };
}

function LogInspectorStandaloneView({
  entry,
  onSelectStep,
  onOpenFile,
  onOpenAgentCode,
  onSendErrorToCi,
  repoPath,
}: {
  entry: InspectedLogEntry;
  onSelectStep: (step: InspectedLogEntry["step"]) => void;
  onOpenFile?: (path: string) => void;
  onOpenAgentCode?: (path: string, startLine?: number, endLine?: number) => void;
  onSendErrorToCi?: (logText: string) => void;
  repoPath?: string;
}) {
  const [copied, setCopied] = useState(false);
  const [copiedTurnErrors, setCopiedTurnErrors] = useState(false);
  const [clearedCiMem, setClearedCiMem] = useState(false);
  const [showRawJson, setShowRawJson] = useState(false);
  const [contextMenu, setContextMenu] = useState<{
    x: number;
    y: number;
    step: InspectedLogEntry["step"];
  } | null>(null);
  const [arrows, setArrows] = useState<DynamicArrow[]>([]);
  const [svgSize, setSvgSize] = useState({ width: 0, height: 0 });
  const diagramRef = useRef<HTMLDivElement>(null);
  const nodeRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  const { step, prompt, createdAt, turnSteps } = entry;
  const viewMode = entry.filterMode ?? "all";
  const formattedTime = createdAt
    ? new Date(createdAt).toLocaleString("en-GB", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      })
    : "";
  const rawJson = JSON.stringify(step.raw.length === 1 ? step.raw[0] : step.raw, null, 2);
  const stepIndex = Math.max(0, turnSteps.findIndex((s) => s.key === step.key));
  const { inputs, outputs, errorText, successFlag } = extractStepIo(step);
  const statusLabel =
    step.tone === "error" || successFlag === false
      ? "Lỗi"
      : step.tone === "warn"
        ? "Cảnh báo"
        : "Thành công";
  const statusClass =
    step.tone === "error" || successFlag === false
      ? "err"
      : step.tone === "warn"
        ? "warn"
        : "ok";
  const meaning = describeStepMeaning(step, inputs, outputs);
  const mechanism = describeExecutionMechanism(step, outputs);
  const impl = resolveStepImplementation(step);
  const meta = useMemo(() => buildLangfuseMetadata(step), [step]);
  const lineage = useMemo(
    () => resolveStepLineage(stepIndex, turnSteps, prompt),
    [stepIndex, turnSteps, prompt],
  );
  const flowStages = useMemo(() => buildExecutionFlowStages(turnSteps), [turnSteps]);

  useLayoutEffect(() => {
    const container = diagramRef.current;
    if (!container) return;

    const computeArrows = () => {
      const cRect = container.getBoundingClientRect();
      if (cRect.width === 0 || cRect.height === 0) return;
      const nextArrows: DynamicArrow[] = [];

      const rectOf = (key: string) => {
        const el = nodeRefs.current[key];
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return {
          left: r.left - cRect.left,
          right: r.right - cRect.left,
          top: r.top - cRect.top,
          bottom: r.bottom - cRect.top,
          cx: r.left - cRect.left + r.width / 2,
          cy: r.top - cRect.top + r.height / 2,
        };
      };

      const addStraightArrow = (
        id: string,
        x1: number,
        y1: number,
        x2: number,
        y2: number,
        kind: "forward" | "branch" | "loop",
      ) => {
        nextArrows.push({
          id,
          kind,
          d: `M ${x1} ${y1} L ${x2} ${y2}`,
        });
      };

      const addSmartConnector = (
        id: string,
        fromKey: string,
        toKey: string,
        kind: "forward" | "branch",
        sourceOffsetX = 0,
        targetOffsetX = 0,
      ) => {
        const a = rectOf(fromKey);
        const b = rectOf(toKey);
        if (!a || !b) return;
        const x1 = a.cx + sourceOffsetX;
        const y1 = a.bottom;
        let x2 = b.cx + targetOffsetX;
        const y2 = b.top;
        const dy = y2 - y1;

        // Measure stage headers and title spans dynamically so neither horizontal nor vertical segments cross stage titles.
        const stageTitles = Array.from(
          diagramRef.current?.querySelectorAll<HTMLElement>(".log-arch-stage-title") ?? [],
        ).map((el) => {
          const er = el.getBoundingClientRect();
          return {
            left: er.left - cRect.left,
            right: er.right - cRect.left,
            top: er.top - cRect.top,
            bottom: er.bottom - cRect.top,
          };
        });
        const stageHeads = Array.from(
          diagramRef.current?.querySelectorAll<HTMLElement>(".log-arch-stage-head") ?? [],
        ).map((el) => {
          const er = el.getBoundingClientRect();
          return {
            top: er.top - cRect.top,
            bottom: er.bottom - cRect.top,
          };
        });

        let midY = id.startsWith("stage-") ? Math.max(y1 + 12, y2 - 18) : y1 + dy * 0.52;
        if (id.startsWith("stage-")) {
          const hitHead = stageHeads.find(
            (h) => midY >= h.top - 6 && midY <= h.bottom + 6 && h.top - 10 >= y1 + 8,
          );
          if (hitHead) {
            midY = Math.max(y1 + 10, hitHead.top - 10);
          }
          // Shift landing x2 to the right of any stage title text that sits between midY and y2.
          const hitTitle = stageTitles.find(
            (t) =>
              x2 >= t.left - 8 &&
              x2 <= t.right + 8 &&
              midY < t.bottom + 4 &&
              y2 > t.top - 4,
          );
          if (hitTitle) {
            const shifted = hitTitle.right + 12;
            if (shifted <= b.right - 10) {
              x2 = shifted;
            }
          }
        }

        const dx = x2 - x1;

        // Observe relative geometry first to pick the cleanest non-overlapping path
        if (Math.abs(dx) < 8 || Math.abs(dy) < 16) {
          // Straight vertical/diagonal when aligned
          addStraightArrow(id, x1, y1, x2, y2, kind);
          return;
        }

        const r = Math.min(8, Math.abs(dx) / 2, Math.max(3, Math.min(midY - y1, y2 - midY) - 8));
        const dirX = dx > 0 ? 1 : -1;
        nextArrows.push({
          id,
          kind,
          d: [
            `M ${x1} ${y1}`,
            `L ${x1} ${midY - r}`,
            `Q ${x1} ${midY} ${x1 + dirX * r} ${midY}`,
            `L ${x2 - dirX * r} ${midY}`,
            `Q ${x2} ${midY} ${x2} ${midY + r}`,
            `L ${x2} ${y2}`,
          ].join(" "),
        });
      };

      for (let i = 0; i < flowStages.length; i++) {
        const stage = flowStages[i];
        if (stage.hubStep && stage.items[0]?.step.key !== stage.hubStep.step.key) {
          const hubRect = rectOf(stage.hubStep.step.key);
          const itemRects = stage.items
            .map((it) => ({ key: it.step.key, r: rectOf(it.step.key) }))
            .filter((x): x is { key: string; r: NonNullable<ReturnType<typeof rectOf>> } => Boolean(x.r));

          if (hubRect && itemRects.length > 0) {
            // Skill hub on the left -> side-enter first tool on the right
            const firstTool = itemRects[0];
            if (Math.abs(hubRect.cy - firstTool.r.cy) < 12) {
              addStraightArrow(
                `skill-enter-${stage.hubStep.step.key}-${firstTool.key}`,
                hubRect.right,
                hubRect.cy,
                firstTool.r.left,
                firstTool.r.cy,
                "branch",
              );
            } else {
              const x1 = hubRect.right;
              const y1 = hubRect.cy;
              const x2 = firstTool.r.left;
              const y2 = firstTool.r.cy;
              const midX = (x1 + x2) / 2;
              const r = Math.min(8, Math.abs(x2 - x1) / 3, Math.abs(y2 - y1) / 2);
              const dirY = y2 > y1 ? 1 : -1;
              nextArrows.push({
                id: `skill-enter-${stage.hubStep.step.key}-${firstTool.key}`,
                kind: "branch",
                d: `M ${x1} ${y1} L ${midX - r} ${y1} Q ${midX} ${y1} ${midX} ${y1 + dirY * r} L ${midX} ${y2 - dirY * r} Q ${midX} ${y2} ${midX + r} ${y2} L ${x2} ${y2}`,
              });
            }

            for (let j = 0; j < itemRects.length - 1; j++) {
              const from = itemRects[j].r;
              const to = itemRects[j + 1].r;
              if (Math.abs(from.cy - to.cy) < 20) {
                addStraightArrow(
                  `tool-seq-${itemRects[j].key}-${itemRects[j + 1].key}`,
                  from.right,
                  from.cy,
                  to.left,
                  to.cy,
                  "branch",
                );
              } else {
                const dropY = (from.bottom + to.top) / 2;
                nextArrows.push({
                  id: `tool-seq-wrap-${itemRects[j].key}-${itemRects[j + 1].key}`,
                  kind: "branch",
                  d: `M ${from.cx} ${from.bottom} L ${from.cx} ${dropY} L ${to.cx} ${dropY} L ${to.cx} ${to.top}`,
                });
              }
            }

            // Loop-back from last tool back to Skill hub without crossing any intermediate tool row
            const lastTool = itemRects[itemRects.length - 1];
            const minToolTop = Math.min(...itemRects.map((x) => x.r.top));
            const isLastOnFirstRow = Math.abs(lastTool.r.top - minToolTop) < 18;

            if (isLastOnFirstRow) {
              const x1 = lastTool.r.cx;
              const y1 = lastTool.r.top;
              const x2 = hubRect.cx + Math.min(38, (hubRect.right - hubRect.cx) * 0.45);
              const y2 = hubRect.top;
              const yTop = Math.min(y1, y2) - 24;
              const r = Math.min(12, Math.abs(x1 - x2) / 3);
              nextArrows.push({
                id: `loop-${stage.id}`,
                kind: "loop",
                d: `M ${x1} ${y1} L ${x1} ${yTop + r} Q ${x1} ${yTop} ${x1 - r} ${yTop} L ${x2 + r} ${yTop} Q ${x2} ${yTop} ${x2} ${yTop + r} L ${x2} ${y2}`,
                label: "↻ tổng hợp kết quả về Skill",
                labelX: (x1 + x2) / 2,
                labelY: yTop - 6,
              });
            } else {
              // Last tool wrapped onto lower rows: route cleanly BELOW all tool rows so no box is overlapped
              const maxToolBottom = Math.max(...itemRects.map((x) => x.r.bottom));
              const yBot = maxToolBottom + 14;
              const x1 = lastTool.r.cx;
              const y1 = lastTool.r.bottom;
              const x2 = hubRect.cx + Math.min(34, (hubRect.right - hubRect.cx) * 0.42);
              const y2 = hubRect.bottom;
              const r = Math.min(12, Math.abs(x1 - x2) / 3, 12);
              nextArrows.push({
                id: `loop-${stage.id}`,
                kind: "loop",
                d: `M ${x1} ${y1} L ${x1} ${yBot - r} Q ${x1} ${yBot} ${x1 - r} ${yBot} L ${x2 + r} ${yBot} Q ${x2} ${yBot} ${x2} ${yBot - r} L ${x2} ${y2}`,
                label: "↻ tổng hợp về Skill",
                labelX: (x1 + x2) / 2,
                labelY: yBot + 13,
              });
            }
          }
        } else if (stage.items.length >= 2) {
          for (let j = 0; j < stage.items.length - 1; j++) {
            const from = rectOf(stage.items[j].step.key);
            const to = rectOf(stage.items[j + 1].step.key);
            if (from && to) {
              if (Math.abs(from.cy - to.cy) < 20) {
                addStraightArrow(
                  `step-${stage.items[j].step.key}-${stage.items[j + 1].step.key}`,
                  from.right,
                  from.cy,
                  to.left,
                  to.cy,
                  "forward",
                );
              } else {
                addSmartConnector(
                  `step-${stage.items[j].step.key}-${stage.items[j + 1].step.key}`,
                  stage.items[j].step.key,
                  stage.items[j + 1].step.key,
                  "forward",
                );
              }
            }
          }
          if (stage.id === "reasoning-loop") {
            const lastItem = stage.items[stage.items.length - 1];
            const firstItem = stage.items[0];
            if (lastItem && firstItem && lastItem.step.key !== firstItem.step.key) {
              const a = rectOf(lastItem.step.key);
              const b = rectOf(firstItem.step.key);
              if (a && b) {
                const targetX = b.cx + Math.min(34, (b.right - b.cx) * 0.45);
                const yTop = Math.min(a.top, b.top) - 24;
                const r = Math.min(12, Math.abs(a.cx - targetX) / 3);
                nextArrows.push({
                  id: `loop-reason`,
                  kind: "loop",
                  d: `M ${a.cx} ${a.top} L ${a.cx} ${yTop + r} Q ${a.cx} ${yTop} ${a.cx - r} ${yTop} L ${targetX + r} ${yTop} Q ${targetX} ${yTop} ${targetX} ${yTop + r} L ${targetX} ${b.top}`,
                  label: "↻ Retry nếu lỗi",
                  labelX: (a.cx + targetX) / 2,
                  labelY: yTop - 6,
                });
              }
            }
          }
        }

        // Forward arrow to next stage: strictly from the real source node, with separated target slot when target has a loop
        if (i < flowStages.length - 1) {
          const nextStage = flowStages[i + 1];
          const fromKey =
            stage.id === "context-loop" && stage.hubStep
              ? stage.hubStep.step.key
              : stage.items[stage.items.length - 1]?.step.key || stage.hubStep?.step.key;
          const toKey = nextStage.hubStep?.step.key || nextStage.items[0]?.step.key;
          const toRect = toKey ? rectOf(toKey) : null;
          const hasSkillLoop =
            nextStage.id === "context-loop" &&
            Boolean(nextStage.hubStep) &&
            nextStage.items[0]?.step.key !== nextStage.hubStep?.step.key;
          const hasReasonLoop = nextStage.id === "reasoning-loop" && nextStage.items.length >= 2;
          const targetOffset =
            (hasSkillLoop || hasReasonLoop) && toRect
              ? -Math.min(34, (toRect.cx - toRect.left) * 0.45)
              : 0;

          if (fromKey && toKey) {
            const hasSkillBottomLoop =
              stage.id === "context-loop" &&
              Boolean(stage.hubStep) &&
              stage.items.length > 0 &&
              (() => {
                const firstR = rectOf(stage.items[0].step.key);
                const lastR = rectOf(stage.items[stage.items.length - 1].step.key);
                return Boolean(firstR && lastR && Math.abs(lastR.top - firstR.top) >= 18);
              })();
            const sourceOffset =
              hasSkillBottomLoop && stage.hubStep
                ? (() => {
                    const hubR = rectOf(stage.hubStep.step.key);
                    return hubR ? -Math.min(34, (hubR.cx - hubR.left) * 0.42) : 0;
                  })()
                : 0;
            const hubR = stage.hubStep ? rectOf(stage.hubStep.step.key) : null;
            if (hasSkillBottomLoop && hubR && toRect) {
              const itemBottoms = stage.items
                .map((x) => rectOf(x.step.key)?.bottom ?? 0)
                .filter((v) => v > 0);
              const maxToolBottom = itemBottoms.length > 0 ? Math.max(...itemBottoms) : hubR.bottom;
              const x1 = hubR.cx + sourceOffset;
              const y1 = hubR.bottom;
              const x2 = toRect.cx + targetOffset;
              const y2 = toRect.top;
              const yLane = Math.max(maxToolBottom + 46, y1 + 36);
              const dir = x2 >= x1 ? 1 : -1;
              const r = Math.min(10, Math.abs(x2 - x1) / 2, Math.max(4, (y2 - yLane) / 2));
              nextArrows.push({
                id: `stage-${stage.id}-${nextStage.id}`,
                kind: "forward",
                d: `M ${x1} ${y1} L ${x1} ${yLane - r} Q ${x1} ${yLane} ${x1 + dir * r} ${yLane} L ${x2 - dir * r} ${yLane} Q ${x2} ${yLane} ${x2} ${yLane + r} L ${x2} ${y2}`,
              });
            } else {
              addSmartConnector(
                `stage-${stage.id}-${nextStage.id}`,
                fromKey,
                toKey,
                "forward",
                sourceOffset,
                targetOffset,
              );
            }
          }
        }
      }

      setSvgSize({ width: cRect.width, height: cRect.height });
      setArrows(nextArrows);
    };

    computeArrows();
    const ro = new ResizeObserver(computeArrows);
    ro.observe(container);

  return () => ro.disconnect();
  }, [flowStages, step.key]);

  useEffect(() => {
    if (!contextMenu) return;
    const close = () => setContextMenu(null);
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape") setContextMenu(null);
    };
    window.addEventListener("click", close);
    window.addEventListener("keydown", onKey);

  return () => {
      window.removeEventListener("click", close);
      window.removeEventListener("keydown", onKey);
    };
  }, [contextMenu]);

  const renderFlowNode = (s: InspectedLogEntry["step"], idx: number, isHub = false) => {
    const isCurrent = s.key === step.key;

  return (
      <button
        key={s.key}
        ref={(el) => {
          nodeRefs.current[s.key] = el;
        }}
        type="button"
        className={`log-flow-node tone-${s.tone} ${isCurrent ? "active" : ""} ${isHub ? "is-hub" : ""}`}
        title="Bấm để xem chi tiết · Chuột phải để mở code xử lý trong Code Workspace"
        onClick={() => {
          setCopied(false);
          setContextMenu(null);
          onSelectStep(s);
        }}
        onContextMenu={(e) => {
          e.preventDefault();
          e.stopPropagation();
          setContextMenu({ x: e.clientX, y: e.clientY, step: s });
        }}
      >
        <div className="log-flow-node-top">
          <span className="log-screen-flow-idx">#{idx + 1}</span>
          <span className={`agy-kind-badge kind-${s.kind.toLowerCase()}`}>{s.kind}</span>
          {s.durationMs !== undefined && (
            <span className="log-flow-node-time">{formatDuration(s.durationMs)}</span>
          )}
        </div>
        <span className="log-flow-node-label">{formatStepPillLabel(s)}</span>
      </button>
    );
  };

  if (viewMode === "tools") {
    const toolSteps = turnSteps.filter(
      (ts) => Boolean(ts.tool) || ["LIST", "SEARCH", "READ", "CMD", "TEST", "PATCH", "RAG"].includes(ts.kind),
    );

  return (
      <div className="log-screen log-screen-stacked">
        <div className="log-screen-header-bar">
          <div className="log-screen-turn-info">
            <span className="log-screen-turn-label">CHI TIẾT TOOLS ĐÃ DÙNG ({toolSteps.length} BƯỚC)</span>
            <h2 className="log-screen-turn-title" title={prompt}>
              {prompt}
            </h2>
          </div>
          {formattedTime && <span className="log-screen-time">{formattedTime}</span>}
        </div>

        <section className="log-screen-detail-card log-detail-bottom" aria-label="Danh sách và chi tiết Tools">
          <div className="log-inspector-head">
            <div className="log-inspector-head-left">
              <span className={`agy-kind-badge kind-${step.kind.toLowerCase()}`}>{step.kind}</span>
              <h3 className="log-inspector-title">{step.title}</h3>
              <span className={`log-status-pill ${statusClass}`}>{statusLabel}</span>
              {step.durationMs !== undefined && (
                <span className="log-inspector-duration">{formatDuration(step.durationMs)}</span>
              )}
            </div>
            <div className="log-inspector-actions">
              {onOpenAgentCode && (
                <button
                  type="button"
                  className="log-inspector-action-btn"
                  onClick={() => onOpenAgentCode(impl.path, impl.startLine, impl.endLine)}
                >
                  Code ({impl.label})
                </button>
              )}
              {step.filePath && onOpenFile && (
                <button
                  type="button"
                  className="log-inspector-action-btn"
                  onClick={() => onOpenFile(step.filePath!)}
                >
                  Mở tệp đích
                </button>
              )}
              <button
                type="button"
                className="log-inspector-action-btn"
                onClick={() => {
                  void navigator.clipboard?.writeText(rawJson).then(() => {
                    setCopied(true);
                    window.setTimeout(() => setCopied(false), 1600);
                  });
                }}
              >
                {copied ? "Copied" : "Copy JSON"}
              </button>
            </div>
          </div>

          <div className="log-screen-body">
            <div className="log-tools-summary-list">
              {toolSteps.map((ts, tIdx) => (
                <button
                  key={ts.key}
                  type="button"
                  className={`log-tool-summary-item ${ts.key === step.key ? "active" : ""}`}
                  onClick={() => {
                    setCopied(false);
                    onSelectStep(ts);
                  }}
                >
                  <span className={`agy-kind-badge kind-${ts.kind.toLowerCase()}`}>{ts.kind}</span>
                  <span className="log-tool-summary-name">#{tIdx + 1} {ts.title}</span>
                  <span className="log-tool-summary-detail">{ts.detail || ts.filePath || "—"}</span>
                  {ts.durationMs !== undefined && (
                    <span className="log-tool-summary-time">{formatDuration(ts.durationMs)}</span>
                  )}
                </button>
              ))}
            </div>

            <div className="log-mechanism-col">
              <span className="log-meaning-label">Lời gọi hàm và tham số</span>
              <code className="log-mechanism-cmd">{mechanism.funcSignature}</code>
              <div className="log-mechanism-note">{meaning}</div>
            </div>

            {(inputs.length > 0 || outputs.length > 0) && (
              <div className={`log-io-grid ${inputs.length === 0 || outputs.length === 0 ? "single-col" : ""}`}>
                {inputs.length > 0 && (
                  <section className="log-kv-card">
                    <header className="log-kv-card-head">Tham số đầu vào</header>
                    <dl className="log-kv-list">
                      {inputs.map(([k, v]) => (
                        <div key={k} className="log-kv-row">
                          <dt>{KEY_LABELS[k] ?? k}</dt>
                          <dd>{v}</dd>
                        </div>
                      ))}
                    </dl>
                  </section>
                )}
                {outputs.length > 0 && (
                  <section className="log-kv-card">
                    <header className="log-kv-card-head">Kết quả Tool trả về</header>
                    <dl className="log-kv-list">
                      {outputs.map(([k, v]) => (
                        <div key={k} className="log-kv-row">
                          <dt>{KEY_LABELS[k] ?? k}</dt>
                          <dd>{v}</dd>
                        </div>
                      ))}
                    </dl>
                  </section>
                )}
              </div>
            )}

            <div className="log-raw-section">
              <button
                type="button"
                className="log-raw-toggle"
                onClick={() => setShowRawJson((v) => !v)}
              >
                <span>{showRawJson ? "▾ Ẩn Raw JSON gốc" : "▸ Xem Raw JSON gốc"}</span>
                <span className="log-raw-hint">{step.raw.length} event</span>
              </button>
              {showRawJson && (
                <pre className="log-inspector-json">
                  <code>{rawJson}</code>
                </pre>
              )}
            </div>
          </div>
        </section>
      </div>
    );
  }

  if (viewMode === "skills") {
    const skillSteps = turnSteps.filter((ts) => ts.kind === "SKILL");

  return (
      <div className="log-screen log-screen-stacked">
        <div className="log-screen-header-bar">
          <div className="log-screen-turn-info">
            <span className="log-screen-turn-label">CHI TIẾT SKILL VÀ PROMPT ({skillSteps.length} SKILL)</span>
            <h2 className="log-screen-turn-title" title={prompt}>
              {prompt}
            </h2>
          </div>
          {formattedTime && <span className="log-screen-time">{formattedTime}</span>}
        </div>

        <section className="log-screen-detail-card log-detail-bottom" aria-label="Chi tiết Skill và Prompt">
          <div className="log-inspector-head">
            <div className="log-inspector-head-left">
              <span className={`agy-kind-badge kind-${step.kind.toLowerCase()}`}>{step.kind}</span>
              <h3 className="log-inspector-title">{step.title}</h3>
              <span className={`log-status-pill ${statusClass}`}>{statusLabel}</span>
              {step.durationMs !== undefined && (
                <span className="log-inspector-duration">{formatDuration(step.durationMs)}</span>
              )}
            </div>
            <div className="log-inspector-actions">
              {onOpenAgentCode && (
                <>
                  <button
                    type="button"
                    className="log-inspector-action-btn"
                    onClick={() => onOpenAgentCode(impl.path, impl.startLine, impl.endLine)}
                  >
                    Code Skill ({impl.label})
                  </button>
                  <button
                    type="button"
                    className="log-inspector-action-btn"
                    onClick={() =>
                      onOpenAgentCode("src/agent_system/subagents/issue_agent/prompts.py", 1, 80)
                    }
                  >
                    Xem Prompt (prompts.py)
                  </button>
                </>
              )}
              <button
                type="button"
                className="log-inspector-action-btn"
                onClick={() => {
                  void navigator.clipboard?.writeText(rawJson).then(() => {
                    setCopied(true);
                    window.setTimeout(() => setCopied(false), 1600);
                  });
                }}
              >
                {copied ? "Copied" : "Copy JSON"}
              </button>
            </div>
          </div>

          <div className="log-screen-body">
            <div className="log-model-thinking-card">
              <span className="log-meaning-label">Ngữ cảnh và Prompt Skill đóng gói gửi Model</span>
              <p className="log-thinking-summary">Câu hỏi đầu vào: “{prompt}”</p>
              <p className="log-thinking-reason">
                <strong>Cơ chế:</strong> {mechanism.funcSignature}
              </p>
              <p className="log-thinking-reason">
                <strong>Tổng hợp:</strong> {meaning}
              </p>
            </div>

            {outputs.length > 0 && (
              <section className="log-kv-card">
                <header className="log-kv-card-head">Kết quả Skill thu thập được</header>
                <dl className="log-kv-list">
                  {outputs.map(([k, v]) => (
                    <div key={k} className="log-kv-row">
                      <dt>{KEY_LABELS[k] ?? k}</dt>
                      <dd>{v}</dd>
                    </div>
                  ))}
                </dl>
              </section>
            )}

            <div className="log-raw-section">
              <button
                type="button"
                className="log-raw-toggle"
                onClick={() => setShowRawJson((v) => !v)}
              >
                <span>{showRawJson ? "▾ Ẩn Raw JSON gốc" : "▸ Xem Raw JSON gốc"}</span>
                <span className="log-raw-hint">{step.raw.length} event</span>
              </button>
              {showRawJson && (
                <pre className="log-inspector-json">
                  <code>{rawJson}</code>
                </pre>
              )}
            </div>
          </div>
        </section>
      </div>
    );
  }


  const turnErrors = useMemo(
    () =>
      turnSteps
        .map((s, idx) => ({ step: s, index: idx + 1 }))
        .filter(({ step: s }) => s.tone === "error"),
    [turnSteps],
  );
  const ciDiag = (entry.turnResult?.bugfix_report as { ci_diagnosis?: { category?: string; fix_suggestion?: string; evidence_lines?: string[] } } | undefined)?.ci_diagnosis;

  return (
    <div className="log-screen log-screen-stacked">
      <div className="log-screen-header-bar">
        <div className="log-screen-turn-info">
          <span className="log-screen-turn-label">LUỒNG XỬ LÝ CÂU HỎI ({turnSteps.length} BƯỚC)</span>
          <h2 className="log-screen-turn-title" title={prompt}>
            {prompt}
          </h2>
        </div>
        {formattedTime && <span className="log-screen-time">{formattedTime}</span>}
      </div>

      {(turnErrors.length > 0 || ciDiag) && (
        <section className="log-turn-errors-card" aria-label="Lỗi trong câu hỏi này">
          <div className="log-turn-errors-head">
            <span className="log-turn-errors-title">
              Lỗi phát sinh ({turnErrors.length})
            </span>
            <div className="log-turn-errors-actions">
              {ciDiag?.category && (
                <span className="agy-kind-badge kind-err">{ciDiag.category}</span>
              )}
              <button
                type="button"
                className="error-action-btn"
                onClick={() => {
                  const combined = [
                    ...(ciDiag?.fix_suggestion ? [`${ciDiag.category ?? "error"}: ${ciDiag.fix_suggestion}`] : []),
                    ...turnErrors.map(({ step: errStep, index }) => {
                      const rawErr = errStep.raw.find((r) => typeof r.error === "string" && r.error)?.error;
                      const msgText = (typeof rawErr === "string" && rawErr) || errStep.detail || errStep.title;
                      return `#${index} [${errStep.kind}] ${errStep.title}: ${msgText}`;
                    }),
                  ].join("\n");
                  void navigator.clipboard?.writeText(combined);
                  setCopiedTurnErrors(true);
                  window.setTimeout(() => setCopiedTurnErrors(false), 1800);
                }}
              >
                {copiedTurnErrors ? "Đã copy!" : "Copy log lỗi"}
              </button>
              {onSendErrorToCi && (
                <button
                  type="button"
                  className="error-action-btn"
                  onClick={() => {
                    const combined = turnErrors
                      .map(({ step: errStep }) => {
                        const rawErr = errStep.raw.find((r) => typeof r.error === "string" && r.error)?.error;
                        return (typeof rawErr === "string" && rawErr) || errStep.detail || errStep.title;
                      })
                      .join("\n");
                    onSendErrorToCi(combined || ciDiag?.fix_suggestion || "");
                  }}
                >
                  Hỏi /ci
                </button>
              )}
              <button
                type="button"
                className="error-action-btn"
                onClick={async () => {
                  try {
                    await api.clearCiMemory(repoPath);
                    setClearedCiMem(true);
                    window.setTimeout(() => setClearedCiMem(false), 2000);
                  } catch {
                    // ignore
                  }
                }}
                title="Xóa lịch sử lỗi đã lưu cho repo này (.agent_memory/ci_error_memory.json)"
              >
                {clearedCiMem ? "Đã xóa lưu lỗi!" : "Xóa lưu lỗi"}
              </button>
            </div>
          </div>
          {ciDiag?.fix_suggestion && (
            <div className="log-turn-errors-ci-hint">
              <strong>Chẩn đoán:</strong> {ciDiag.fix_suggestion}
            </div>
          )}
          {turnErrors.length > 0 && (
            <ul className="log-turn-errors-list">
              {turnErrors.map(({ step: errStep, index }) => {
                const rawErr = errStep.raw.find((r) => typeof r.error === "string" && r.error)?.error;
                const msgText =
                  (typeof rawErr === "string" && rawErr) ||
                  errStep.detail ||
                  errStep.title;
                return (
                  <li key={errStep.key} className="log-turn-error-item">
                    <button
                      type="button"
                      className="log-turn-error-btn"
                      onClick={() => onSelectStep(errStep)}
                      title="Bấm để xem chi tiết bước lỗi"
                    >
                      <span className="log-screen-flow-idx">#{index}</span>
                      <span className={`agy-kind-badge kind-${errStep.kind.toLowerCase()}`}>{errStep.kind}</span>
                      <span className="log-turn-error-title">{errStep.title}</span>
                      <span className="log-turn-error-msg">{msgText}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      )}

      <section className="log-flow-canvas-card" aria-label="Sơ đồ luồng thực thi">
        <div className="log-pane-title-row">
          <span className="log-pane-title">Sơ đồ luồng xử lý</span>
          <div className="log-legend">
            <span className="log-legend-item forward">● Luồng chính</span>
            <span className="log-legend-item branch">● Phân nhánh tools</span>
            <span className="log-legend-item loop">● Vòng lặp quay lại</span>
          </div>
        </div>

        <div className="log-flow-canvas" ref={diagramRef}>
          {svgSize.width > 0 && (
            <svg
              className="log-flow-overlay-svg"
              width={svgSize.width}
              height={svgSize.height}
              viewBox={`0 0 ${svgSize.width} ${svgSize.height}`}
              aria-hidden="true"
            >
              <defs>
                <marker id="log-arrow-forward" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
                  <path d="M 0 1.5 L 9.5 5 L 0 8.5 L 2.2 5 z" fill="#7c3aed" />
                </marker>
                <marker id="log-arrow-branch" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
                  <path d="M 0 1.5 L 9.5 5 L 0 8.5 L 2.2 5 z" fill="#3b82f6" />
                </marker>
                <marker id="log-arrow-loop" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
                  <path d="M 0 1.5 L 9.5 5 L 0 8.5 L 2.2 5 z" fill="#d97706" />
                </marker>
              </defs>
              {arrows.map((arrow) => (
                <g key={arrow.id}>
                  <path
                    d={arrow.d}
                    className={`log-dynamic-path kind-${arrow.kind}`}
                    markerEnd={`url(#log-arrow-${arrow.kind})`}
                  />
                  {arrow.label && arrow.labelX !== undefined && arrow.labelY !== undefined && (
                    <text
                      x={arrow.labelX}
                      y={arrow.labelY}
                      textAnchor="middle"
                      className="log-dynamic-label"
                    >
                      {arrow.label}
                    </text>
                  )}
                </g>
              ))}
            </svg>
          )}

          <div className="log-arch-diagram">
            {flowStages.map((stage) => (
              <section key={stage.id} className={`log-arch-stage ${stage.hasLoop ? "has-loop" : ""}`}>
                <header className="log-arch-stage-head">
                  <strong className="log-arch-stage-title">{stage.title}</strong>
                  <span className="log-arch-stage-sub">{stage.subtitle}</span>
                </header>

                {stage.hubStep && stage.items[0]?.step.key !== stage.hubStep.step.key ? (
                  <div className="log-stage-skill-grid">
                    <div className="log-stage-skill-hub">
                      {renderFlowNode(stage.hubStep.step, stage.hubStep.index, true)}
                    </div>
                    <div className="log-arch-nodes-flex log-stage-tools-row">
                      {stage.items.map(({ step: s, index: idx }) => renderFlowNode(s, idx))}
                    </div>
                  </div>
                ) : (
                  <div className="log-arch-nodes-flex">
                    {stage.items.map(({ step: s, index: idx }) => renderFlowNode(s, idx))}
                  </div>
                )}
              </section>
            ))}
          </div>
        </div>
      </section>

      <section className="log-screen-detail-card log-detail-bottom" aria-label="Chi tiết bước đang chọn">
        <div className="log-inspector-head">
          <div className="log-inspector-head-left">
            <span className={`agy-kind-badge kind-${step.kind.toLowerCase()}`}>{step.kind}</span>
            <h3 className="log-inspector-title">{step.title}</h3>
            <span className={`log-status-pill ${statusClass}`}>{statusLabel}</span>
            {step.durationMs !== undefined && (
              <span className="log-inspector-duration">{formatDuration(step.durationMs)}</span>
            )}
            <span className="log-step-counter">
              Bước {stepIndex + 1}/{Math.max(1, turnSteps.length)}
            </span>
          </div>
          <div className="log-inspector-actions">
            {step.filePath && onOpenFile && (
              <button
                type="button"
                className="log-inspector-action-btn"
                onClick={() => onOpenFile(step.filePath!)}
              >
                Open File
              </button>
            )}
            <button
              type="button"
              className="log-inspector-action-btn"
              onClick={() => {
                void navigator.clipboard?.writeText(rawJson).then(() => {
                  setCopied(true);
                  window.setTimeout(() => setCopied(false), 1600);
                });
              }}
            >
              {copied ? "Copied" : "Copy JSON"}
            </button>
          </div>
        </div>

        <div className="log-screen-body">
          <div className="log-overview-card">
            <div className="log-overview-grid">
              <div className="log-lineage-vertical" aria-label="Nguồn gốc và bước tiếp theo">
                <div className="log-lineage-row">
                  <span className="log-lineage-label">
                    Nhận từ {lineage.sources.length > 1 ? `(${lineage.sources.length} nguồn)` : ""}
                  </span>
                  <div className="log-lineage-chips">
                    {lineage.sources.map((src, idx) =>
                      src.step ? (
                        <button
                          key={`${src.label}-${idx}`}
                          type="button"
                          className="log-lineage-chip"
                          onClick={() => onSelectStep(src.step!)}
                          title={src.note}
                        >
                          <span>{src.label}</span>
                          {src.note && <small className="log-lineage-note">({src.note})</small>}
                        </button>
                      ) : (
                        <span key={`${src.label}-${idx}`} className="log-lineage-static">
                          {src.label}
                        </span>
                      ),
                    )}
                  </div>
                </div>

                <div className="log-lineage-row no-bottom-border">
                  <span className="log-lineage-label">
                    Chuyển tới {lineage.targets.length > 1 ? `(${lineage.targets.length} đích)` : ""}
                  </span>
                  <div className="log-lineage-chips">
                    {lineage.targets.map((tgt, idx) =>
                      tgt.step ? (
                        <button
                          key={`${tgt.label}-${idx}`}
                          type="button"
                          className="log-lineage-chip"
                          onClick={() => onSelectStep(tgt.step!)}
                          title={tgt.note}
                        >
                          <span>{tgt.label}</span>
                          {tgt.note && <small className="log-lineage-note">({tgt.note})</small>}
                        </button>
                      ) : (
                        <span key={`${tgt.label}-${idx}`} className="log-lineage-static">
                          {tgt.label}
                        </span>
                      ),
                    )}
                  </div>
                </div>
              </div>

              <div className="log-mechanism-col">
                <div className="log-lineage-row-head">
                  <span className="log-lineage-label">Công đoạn và cơ chế xử lý</span>
                  {onOpenAgentCode && (
                    <button
                      type="button"
                      className="log-open-impl-btn"
                      onClick={() => onOpenAgentCode(impl.path, impl.startLine, impl.endLine)}
                    >
                      Xem code ({impl.label}) →
                    </button>
                  )}
                </div>
                <div className="log-mechanism-box">
                  <div className="log-mechanism-method">
                    <strong>Cách thực thi:</strong> {mechanism.method}
                  </div>
                  <code className="log-mechanism-cmd">{mechanism.funcSignature}</code>
                  <div className="log-mechanism-note">{mechanism.callDetail}</div>
                </div>
              </div>
            </div>

            <div className="log-meta-inline" aria-label="Span metadata">
              <span>Loại: <strong>{meta.spanType}</strong></span>
              {meta.seqRange !== "—" && (
                <span>Seq: <strong>{meta.seqRange}</strong></span>
              )}
              {meta.timeRange !== "—" && (
                <span>Thời điểm: <strong>{meta.timeRange}</strong></span>
              )}
              {step.durationMs !== undefined && (
                <span>Thời lượng: <strong>{formatDuration(step.durationMs)}</strong></span>
              )}
            </div>
          </div>

          <div className="log-meaning-banner">
            <span className="log-meaning-label">Diễn giải từ Trace JSON</span>
            <p className="log-meaning-text">{meaning}</p>
          </div>

          {step.kind === "SKILL" && (
            <div className="log-model-thinking-card">
              <div className="log-lineage-row-head">
                <span className="log-meaning-label">Ngữ cảnh và Prompt Skill đóng gói gửi Model</span>
                {onOpenAgentCode && (
                  <button
                    type="button"
                    className="log-open-impl-btn"
                    onClick={() =>
                      onOpenAgentCode("src/agent_system/subagents/issue_agent/prompts.py", 1, 70)
                    }
                  >
                    Xem prompt hệ thống (prompts.py) →
                  </button>
                )}
              </div>
              <p className="log-thinking-summary">
                Câu hỏi người dùng: “{prompt}”
              </p>
              <p className="log-thinking-reason">
                <strong>Dữ liệu Skill gom được:</strong>{" "}
                {outputs.find(([k]) => k === "tools")?.[1]
                  ? `Đã chạy ${outputs.find(([k]) => k === "tools")?.[1]}`
                  : "Thu thập ngữ cảnh mã nguồn"}
                {outputs.find(([k]) => k === "keywords")?.[1]
                  ? ` với từ khóa [${outputs.find(([k]) => k === "keywords")?.[1]}]`
                  : ""}
                {outputs.find(([k]) => k === "files_found")?.[1]
                  ? `, tìm thấy ${outputs.find(([k]) => k === "files_found")?.[1]} tệp và ${outputs.find(([k]) => k === "source_count")?.[1] ?? "?"} nguồn bằng chứng.`
                  : "."}
              </p>
            </div>
          )}

          {Boolean(step.tool) && (
            <div className="log-model-thinking-card">
              <span className="log-meaning-label">Tổng hợp các Tool đã dùng trong lượt này</span>
              <div className="log-tools-summary-list">
                {turnSteps
                  .filter((ts) => Boolean(ts.tool))
                  .map((ts, tIdx) => (
                    <button
                      key={ts.key}
                      type="button"
                      className={`log-tool-summary-item ${ts.key === step.key ? "active" : ""}`}
                      onClick={() => onSelectStep(ts)}
                    >
                      <span className={`agy-kind-badge kind-${ts.kind.toLowerCase()}`}>{ts.kind}</span>
                      <span className="log-tool-summary-name">#{tIdx + 1} {ts.title}</span>
                      <span className="log-tool-summary-detail">{ts.detail || ts.filePath || "—"}</span>
                      {ts.durationMs !== undefined && (
                        <span className="log-tool-summary-time">{formatDuration(ts.durationMs)}</span>
                      )}
                    </button>
                  ))}
              </div>
            </div>
          )}

          {(step.kind === "LLM" || step.kind === "CHECK" || step.kind === "ROUTE") &&
            entry.turnResult?.ticket && (
              <div className="log-model-thinking-card">
                <span className="log-meaning-label">Lập luận và quyết định của Model</span>
                {entry.turnResult.ticket.summary && (
                  <p className="log-thinking-summary">{entry.turnResult.ticket.summary}</p>
                )}
                {entry.turnResult.ticket.priority_reason && (
                  <p className="log-thinking-reason">
                    <strong>Lý do phân loại:</strong> {entry.turnResult.ticket.priority_reason}
                  </p>
                )}
                <div className="log-thinking-tags">
                  {entry.turnResult.ticket.type && (
                    <span className="chip">Loại: {entry.turnResult.ticket.type}</span>
                  )}
                  {entry.turnResult.ticket.priority && (
                    <span className="chip">Mức độ: {entry.turnResult.ticket.priority}</span>
                  )}
                  {entry.turnResult.ticket.route && (
                    <span className="chip">Hướng xử lý: {entry.turnResult.ticket.route}</span>
                  )}
                </div>
              </div>
            )}

          {errorText && (
            <div className="log-error-banner">
              <strong>Lỗi:</strong> {errorText}
            </div>
          )}

          {(inputs.length > 0 || outputs.length > 0) && (
            <div className={`log-io-grid ${inputs.length === 0 || outputs.length === 0 ? "single-col" : ""}`}>
              {inputs.length > 0 && (
                <section className="log-kv-card">
                  <header className="log-kv-card-head">Tham số đầu vào</header>
                  <dl className="log-kv-list">
                    {inputs.map(([k, v]) => (
                      <div key={k} className="log-kv-row">
                        <dt>{KEY_LABELS[k] ?? k}</dt>
                        <dd>{v}</dd>
                      </div>
                    ))}
                  </dl>
                </section>
              )}

              {outputs.length > 0 && (
                <section className="log-kv-card">
                  <header className="log-kv-card-head">Dữ liệu đầu ra</header>
                  <dl className="log-kv-list">
                    {outputs.map(([k, v]) => (
                      <div key={k} className="log-kv-row">
                        <dt>{KEY_LABELS[k] ?? k}</dt>
                        <dd>{v}</dd>
                      </div>
                    ))}
                  </dl>
                </section>
              )}
            </div>
          )}

          <div className="log-raw-section">
            <button
              type="button"
              className="log-raw-toggle"
              onClick={() => setShowRawJson((v) => !v)}
            >
              <span>{showRawJson ? "▾ Ẩn Raw JSON gốc" : "▸ Xem Raw JSON gốc"}</span>
              <span className="log-raw-hint">{step.raw.length} event</span>
            </button>
            {showRawJson && (
              <pre className="log-inspector-json">
                <code>{rawJson}</code>
              </pre>
            )}
          </div>
        </div>
      </section>

      {contextMenu && (
        <div
          className="log-context-menu"
          style={{
            top: Math.min(contextMenu.y, window.innerHeight - 160),
            left: Math.min(contextMenu.x, window.innerWidth - 280),
          }}
          role="menu"
          onClick={(e) => e.stopPropagation()}
        >
          <div className="log-context-menu-head">
            <span className={`agy-kind-badge kind-${contextMenu.step.kind.toLowerCase()}`}>
              {contextMenu.step.kind}
            </span>
            <span>{formatStepPillLabel(contextMenu.step)}</span>
          </div>
          {onOpenAgentCode && (() => {
            const impl = resolveStepImplementation(contextMenu.step);

  return (
              <button
                type="button"
                className="log-context-item"
                role="menuitem"
                onClick={() => {
                  onOpenAgentCode(impl.path, impl.startLine, impl.endLine);
                  setContextMenu(null);
                }}
              >
                <span>Xem code xử lý ({impl.label})</span>
              </button>
            );
          })()}
          {contextMenu.step.filePath && onOpenFile && (
            <button
              type="button"
              className="log-context-item"
              role="menuitem"
              onClick={() => {
                onOpenFile(contextMenu.step.filePath!);
                setContextMenu(null);
              }}
            >
              <span>Mở tệp đích ({contextMenu.step.filePath})</span>
            </button>
          )}
          <button
            type="button"
            className="log-context-item"
            role="menuitem"
            onClick={() => {
              onSelectStep(contextMenu.step);
              setContextMenu(null);
            }}
          >
            <span>Xem chi tiết bước này</span>
          </button>
        </div>
      )}
    </div>
  );
}
