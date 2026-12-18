import { useEffect, useMemo, useState } from "react";
import * as api from "../api";
import { useAccount } from "../authContext";
import "./AccountControls.css";
import { ResetDemo } from "./ResetDemo";
import { groupChatHistory, workspacePath } from "./chatHistory";
import type { AppInfo, ChatMessage, IssueResult, SessionDetail, SessionSummary } from "../types";
import { buildDisplaySteps, formatDuration, totalDuration, type DisplayStep, type InspectedLogEntry } from "./AgentTrace";

interface Props {
  sessions: SessionSummary[];
  activeId: string | null;
  activeSession: SessionDetail | null;
  info: AppInfo | null;
  connectError: boolean;
  locked: boolean;
  inspectedLogId?: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDemoReset: () => void;
  onNewInFolder: (repoPath: string) => void;
  onDelete: (id: string) => void;
  onRename?: (id: string, title: string) => void;
  onFocusMessage?: (messageId: string) => void;
  onOpenFile?: (path: string) => void;
  onInspectLog?: (entry: InspectedLogEntry | null) => void;
  onDeleteLog?: (messageId: string) => void;
}

const formatTime = (iso: string) => {
  const date = new Date(iso);
  const sameDay = date.toDateString() === new Date().toDateString();
  return sameDay
    ? date.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" })
    : date.toLocaleDateString("en-US", { month: "short", day: "numeric" });
};

const formatFullDateTime = (iso: string) => {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const d = date.toLocaleDateString("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });
  const t = date.toLocaleTimeString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
  return `${d} ${t}`;
};

interface TurnLogGroup {
  messageId: string;
  userPrompt: string;
  createdAt: string;
  steps: DisplayStep[];
  durationMs?: number;
  hasError: boolean;
  result?: IssueResult;
}

function buildSessionTurnLogs(messages: ChatMessage[]): TurnLogGroup[] {
  const groups: TurnLogGroup[] = [];
  let lastUserPrompt = "";

  for (const msg of messages) {
    if (msg.role === "user") {
      lastUserPrompt = msg.content;
      continue;
    }
    const trace = msg.result?.trace ?? msg.outcome?.result?.trace ?? [];
    if (trace.length === 0) continue;
    const steps = buildDisplaySteps(trace);
    if (steps.length === 0) continue;
    groups.push({
      messageId: msg.id,
      userPrompt: lastUserPrompt || "Assistant run",
      createdAt: msg.created_at,
      steps,
      durationMs: totalDuration(trace),
      hasError: steps.some((s) => s.tone === "error") || msg.result?.status === "failed",
      result: msg.result ?? msg.outcome?.result ?? undefined,
    });
  }
  return groups;
}

export function Sidebar({
  sessions,
  activeId,
  activeSession,
  info,
  connectError,
  locked,
  inspectedLogId = null,
  onSelect,
  onNew,
  onDemoReset,
  onNewInFolder,
  onDelete,
  onRename,
  onFocusMessage: _onFocusMessage,
  onOpenFile: _onOpenFile,
  onInspectLog,
  onDeleteLog,
}: Props) {
  const account = useAccount();
  const [signingOut, setSigningOut] = useState(false);
  const [signOutFailed, setSignOutFailed] = useState(false);
  const handleSignOut = async () => {
    if (!account || signingOut) return;
    setSigningOut(true);
    setSignOutFailed(false);
    try {
      await account.signOut();
    } catch {
      setSignOutFailed(true);
      setSigningOut(false);
    }
  };

  const [sidebarTab, setSidebarTab] = useState<"chats" | "logs">("chats");
  const folders = useMemo(() => groupChatHistory(sessions), [sessions]);
  const [collapsed, setCollapsed] = useState<Set<string>>(() => new Set());
  const activePath = workspacePath(activeSession?.repo_path);

  // A new chat or a selection from Session Log can activate a closed folder.
  useEffect(() => {
    if (!activeId) return;
    setCollapsed((current) => {
      if (!current.has(activePath)) return current;
      const next = new Set(current);
      next.delete(activePath);
      return next;
    });
  }, [activeId, activePath]);

  const toggleFolder = (path: string) => {
    setCollapsed((current) => {
      const next = new Set(current);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  };

  const [logFilter, setLogFilter] = useState<"all" | "tools" | "skills">("all");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const [pendingDelete, setPendingDelete] = useState<{ id: string; title: string } | null>(null);
  const [linkedMenuOpen, setLinkedMenuOpen] = useState(false);
  const [clearedCiMemory, setClearedCiMemory] = useState(false);

  const startRename = (id: string, currentTitle: string) => {
    setEditingId(id);
    setEditingTitle(currentTitle);
  };

  const commitRename = () => {
    if (editingId && editingTitle.trim() && onRename) {
      onRename(editingId, editingTitle.trim());
    }
    setEditingId(null);
    setEditingTitle("");
  };

  const confirmDelete = (id: string, title: string) => {
    setPendingDelete({ id, title });
  };

  const turnLogs = useMemo(
    () =>
      buildSessionTurnLogs([
        ...(activeSession?.archived_messages ?? []),
        ...(activeSession?.messages ?? []),
      ]),
    [activeSession?.archived_messages, activeSession?.messages],
  );

  const totalLogSteps = useMemo(
    () => turnLogs.reduce((acc, g) => acc + g.steps.length, 0),
    [turnLogs],
  );

  const filteredTurnLogs = useMemo(() => {
    if (logFilter === "all") return turnLogs;
    return turnLogs
      .map((g) => ({
        ...g,
        steps: g.steps.filter((s) => {
          if (logFilter === "skills") return s.kind === "SKILL";
          return (
            Boolean(s.tool) ||
            ["LIST", "SEARCH", "READ", "CMD", "TEST", "PATCH", "RAG"].includes(s.kind)
          );
        }),
      }))
      .filter((g) => g.steps.length > 0);
  }, [turnLogs, logFilter]);

  return (
    <aside className={account ? "sidebar with-account" : "sidebar"}>
      <div className="brand">
        <span className="logo" aria-hidden="true" />
        <strong>opencubex</strong>
      </div>

      <button className="new-chat" onClick={onNew} disabled={locked}>
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
          <path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        New chat
      </button>

      <div className="sidebar-mode-tabs" role="tablist" aria-label="Sidebar view">
        <button
          type="button"
          role="tab"
          aria-selected={sidebarTab === "chats"}
          className={`sidebar-mode-tab ${sidebarTab === "chats" ? "active" : ""}`}
          onClick={() => setSidebarTab("chats")}
        >
          Chats ({sessions.length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={sidebarTab === "logs"}
          className={`sidebar-mode-tab ${sidebarTab === "logs" ? "active" : ""}`}
          onClick={() => setSidebarTab("logs")}
        >
          Session Log ({totalLogSteps})
        </button>
      </div>

      {sidebarTab === "logs" && !activeSession ? (
        <div className="sidebar-log-panel" aria-label="Session execution logs">
          {sessions.length > 0 && (
            <div className="sidebar-log-header">
              <div className="sidebar-log-linked-card">
                <div className="sidebar-log-linked-top">
                  <span className="sidebar-log-linked-label">Linked Chat</span>
                </div>
                <div className="linked-chat-dropdown">
                  <button
                    type="button"
                    className={`linked-chat-trigger ${linkedMenuOpen ? "open" : ""}`}
                    onClick={() => setLinkedMenuOpen((v) => !v)}
                    disabled={locked}
                    aria-expanded={linkedMenuOpen}
                  >
                    <span className="linked-chat-trigger-text">Select a chat…</span>
                    <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
                      <path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  </button>
                  {linkedMenuOpen && (
                    <div className="linked-chat-menu" role="listbox" aria-label="Select chat for session log">
                      {sessions.map((s) => {
                        const folder = s.repo_path
                          ? s.repo_path.replace(/\\/g, "/").split("/").filter(Boolean).pop()
                          : "";
                        return (
                          <button
                            key={s.id}
                            type="button"
                            role="option"
                            aria-selected={false}
                            className="linked-chat-option"
                            onClick={() => {
                              setLinkedMenuOpen(false);
                              onSelect(s.id);
                            }}
                          >
                            <span className="linked-option-title">{s.title}</span>
                            <span className="linked-option-meta">
                              <span className="linked-option-folder">
                                {folder}
                              </span>
                              <span className="linked-option-time">
                                {formatFullDateTime(s.updated_at)}
                              </span>
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
          <div className="sidebar-log-empty-box">
            <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
              <path d="M4 17l6-6-6-6M12 19h8" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            <p>
              {sessions.length > 0
                ? "Select a chat above to view its execution logs."
                : "No chats yet. Start a chat to record execution logs."}
            </p>
          </div>
        </div>
      ) : sidebarTab === "logs" && activeSession ? (
        <div className="sidebar-log-panel" aria-label="Active session execution logs">
          <div className="sidebar-log-header">
            <div className="sidebar-log-linked-card">
              <div className="sidebar-log-linked-top">
                <span className="sidebar-log-linked-label">Linked Chat</span>
                <span className="sidebar-log-linked-count">
                  {formatFullDateTime(activeSession.updated_at)}
                </span>
              </div>
              {sessions.length > 1 ? (
                <div className="linked-chat-dropdown">
                  <button
                    type="button"
                    className={`linked-chat-trigger ${linkedMenuOpen ? "open" : ""}`}
                    onClick={() => setLinkedMenuOpen((v) => !v)}
                    disabled={locked}
                    aria-expanded={linkedMenuOpen}
                  >
                    <span className="linked-chat-trigger-text">{activeSession.title}</span>
                    <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
                      <path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  </button>
                  {linkedMenuOpen && (
                    <div className="linked-chat-menu" role="listbox" aria-label="Switch chat for session log">
                      {sessions.map((s) => {
                        const folder = s.repo_path
                          ? s.repo_path.replace(/\\/g, "/").split("/").filter(Boolean).pop()
                          : "";
                        const isSelected = s.id === activeSession.id;
                        return (
                          <button
                            key={s.id}
                            type="button"
                            role="option"
                            aria-selected={isSelected}
                            className={`linked-chat-option ${isSelected ? "active" : ""}`}
                            onClick={() => {
                              setLinkedMenuOpen(false);
                              onSelect(s.id);
                            }}
                          >
                            <span className="linked-option-title">{s.title}</span>
                            <span className="linked-option-meta" title={folder ? `${folder} — ${formatFullDateTime(s.updated_at)}` : formatFullDateTime(s.updated_at)}>
                              <span className="linked-option-folder">{folder}</span>
                              <span className="linked-option-time">{formatFullDateTime(s.updated_at)}</span>
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              ) : (
                <span className="sidebar-log-session-title" title={activeSession.title}>
                  {activeSession.title}
                </span>
              )}
              {activeSession.repo_path && (
                <div className="sidebar-log-folder-chip" title={activeSession.repo_path}>
                  <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                    <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" strokeLinejoin="round" />
                  </svg>
                  <span className="sidebar-log-folder-name">
                    {activeSession.repo_path.replace(/\\/g, "/").split("/").filter(Boolean).pop()}
                  </span>
                </div>
              )}
              <button
                type="button"
                className={`sidebar-clear-memory-btn ${clearedCiMemory ? "done" : ""}`}
                disabled={locked}
                onClick={async () => {
                  try {
                    await api.clearCiMemory(activeSession.repo_path ?? undefined);
                    setClearedCiMemory(true);
                    window.setTimeout(() => setClearedCiMemory(false), 2000);
                  } catch {
                    // ignore
                  }
                }}
                title="Xóa toàn bộ lịch sử lỗi đã lưu (.agent_memory/ci_error_memory.json) của thư mục này"
              >
                <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                  <path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                <span>{clearedCiMemory ? "Đã xóa bộ nhớ lỗi" : "Xóa bộ nhớ lỗi"}</span>
              </button>
            </div>
            <div className="sidebar-log-filters segmented" role="tablist" aria-label="Filter session logs">
              {(["all", "tools", "skills"] as const).map((f) => (
                <button
                  key={f}
                  type="button"
                  role="tab"
                  aria-selected={logFilter === f}
                  className={`sidebar-log-filter-btn ${logFilter === f ? "active" : ""}`}
                  onClick={() => setLogFilter(f)}
                >
                  {f === "all" ? "All" : f === "tools" ? "Tools" : "Skills"}
                </button>
              ))}
            </div>
          </div>

          <div className="sidebar-log-scroll">
            {filteredTurnLogs.length === 0 ? (
              <div className="sidebar-log-empty-box">
                <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
                  <path d="M4 17l6-6-6-6M12 19h8" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                <p>
                  {totalLogSteps === 0
                    ? "No execution logs yet. Send a prompt to see agent steps."
                    : "No matching log entries."}
                </p>
              </div>
            ) : (
              filteredTurnLogs.map((group) => {
                const allUniqueKinds = Array.from(new Set(group.steps.map((s) => s.kind)));
                const visibleKinds = allUniqueKinds.slice(0, 3);
                const extraKindsCount = Math.max(0, allUniqueKinds.length - visibleKinds.length);
                const isTurnActive = Boolean(inspectedLogId && inspectedLogId.startsWith(`${group.messageId}:`));
                return (
                <div key={group.messageId} className={`sidebar-log-turn ${group.hasError ? "has-error" : ""} ${isTurnActive ? "active-turn" : ""}`}>
                  <div className="sidebar-log-turn-head-wrap">
                    <button
                      type="button"
                      className="sidebar-log-turn-head"
                      onClick={() => {
                        const firstStep = group.steps[0];
                        if (!firstStep) return;
                        onInspectLog?.({
                          uid: `${group.messageId}:${firstStep.key}`,
                          prompt: group.userPrompt,
                          createdAt: group.createdAt,
                          step: firstStep,
                          turnSteps: group.steps,
                          turnResult: group.result,
                          filterMode: logFilter,
                        });
                      }}
                      title="Mở luồng log của câu hỏi này ra màn hình"
                    >
                      <div className="sidebar-log-turn-top">
                        <span className="sidebar-log-prompt">{group.userPrompt}</span>
                        <span className="sidebar-log-turn-meta">
                          {group.durationMs !== undefined ? formatDuration(group.durationMs) : formatFullDateTime(group.createdAt)}
                        </span>
                      </div>
                      <div className="sidebar-log-turn-summary">
                        <span className="sidebar-log-step-count">{group.steps.length} steps</span>
                        <div className="sidebar-log-mini-badges">
                          {visibleKinds.map((kind) => (
                            <span key={kind} className={`agy-kind-badge kind-${kind.toLowerCase()}`}>
                              {kind}
                            </span>
                          ))}
                          {extraKindsCount > 0 && (
                            <span className="sidebar-log-more-count">+{extraKindsCount}</span>
                          )}
                        </div>
                      </div>
                    </button>
                    <button
                      type="button"
                      className="sidebar-log-delete-btn"
                      disabled={locked}
                      onClick={(e) => {
                        e.stopPropagation();
                        onDeleteLog?.(group.messageId);
                      }}
                      aria-label="Xóa log này"
                      title="Xóa log này"
                    >
                      <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                        <path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                    </button>
                  </div>
                </div>
                );
              })
            )}
          </div>
        </div>
      ) : (
        <nav className="session-list" aria-label="Chats">
          {sessions.length === 0 && <p className="empty-list">No chats yet. Start one above.</p>}
          {folders.length > 0 && <div className="section-label">Workspaces</div>}
          {folders.map((group) => (
            <div key={group.path} className="session-group">
              <div className="chat-folder-row">
                <button
                  type="button"
                  className="chat-folder"
                  aria-expanded={!collapsed.has(group.path)}
                  title={group.path || group.name}
                  onClick={() => toggleFolder(group.path)}
                >
                  <svg className="chat-folder-icon" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" aria-hidden="true">
                    <path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
                  </svg>
                  <span className="chat-folder-name">{group.name}</span>
                  {group.hint && <span className="chat-folder-hint">{group.hint}</span>}
                  <span className="chat-folder-count">{group.items.length}</span>
                  <svg className="chat-folder-chevron" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
                    <path d="m6 4 4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                </button>
                {account?.starterPath && account.starterPath === group.repoPath && (
                  <ResetDemo locked={locked} onReset={onDemoReset} />
                )}
                {group.repoPath && (
                  <button
                    type="button"
                    className="chat-folder-new"
                    title={`New chat in ${group.repoPath}`}
                    aria-label={`New chat in ${group.name}${group.hint ? ` (${group.hint})` : ""}`}
                    disabled={locked}
                    onClick={() => onNewInFolder(group.repoPath)}
                  >
                    <svg viewBox="0 0 20 20" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
                      <path d="M10 3.5v13M3.5 10h13" />
                    </svg>
                  </button>
                )}
              </div>
              <div className="chat-folder-items" hidden={collapsed.has(group.path)}>
                {group.items.map((s) => {
                  const isActive = s.id === activeId;
                  return (
                    <div key={s.id} className={`session-item-wrap ${isActive ? "active-wrap" : ""}`}>
                      <div className={`session-item ${isActive ? "active" : ""}`}>
                        {editingId === s.id ? (
                          <input
                            type="text"
                            className="session-rename-input"
                            aria-label="Chat title"
                            value={editingTitle}
                            autoFocus
                            maxLength={80}
                            onChange={(e) => setEditingTitle(e.target.value)}
                            onBlur={commitRename}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") {
                                e.preventDefault();
                                commitRename();
                              } else if (e.key === "Escape") {
                                setEditingId(null);
                                setEditingTitle("");
                              }
                            }}
                          />
                        ) : (
                          <button
                            className="session-open"
                            aria-current={isActive ? "true" : undefined}
                            onClick={() => onSelect(s.id)}
                            onDoubleClick={() => onRename && startRename(s.id, s.title)}
                            disabled={locked}
                            title={`${s.title} — ${formatFullDateTime(s.updated_at)}`}
                          >
                            <span className="session-title">{s.title}</span>
                            <time dateTime={s.updated_at} className="chat-updated">{formatTime(s.updated_at)}</time>
                          </button>
                        )}
                        {onRename && editingId !== s.id && (
                          <button
                            type="button"
                            className="icon-btn"
                            aria-label={`Rename ${s.title}`}
                            title="Rename chat"
                            onClick={() => startRename(s.id, s.title)}
                          >
                            <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
                              <path
                                d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"
                                fill="none"
                                stroke="currentColor"
                                strokeWidth="1.8"
                                strokeLinecap="round"
                                strokeLinejoin="round"
                              />
                            </svg>
                          </button>
                        )}
                        <button
                          className="icon-btn"
                          aria-label={`Delete ${s.title}`}
                          onClick={() => confirmDelete(s.id, s.title)}
                        >
                          <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
                            <path
                              d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"
                              fill="none"
                              stroke="currentColor"
                              strokeWidth="1.8"
                              strokeLinecap="round"
                              strokeLinejoin="round"
                            />
                          </svg>
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>
      )}

      {account && (
        <section className="account-controls" aria-label="Account">
          <span className="account-initial" aria-hidden="true">
            {Array.from(account.user.name)[0]?.toUpperCase()}
          </span>
          <div className="account-details">
            <strong title={account.user.name}>{account.user.name}</strong>
            <span title={account.user.email}>{account.user.email}</span>
          </div>
          <button
            type="button"
            className="account-signout"
            onClick={handleSignOut}
            disabled={signingOut}
            aria-busy={signingOut}
            aria-label="Sign out"
            title="Đăng xuất"
          >
            <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5M9 12h12m-5-5 5 5-5 5" />
            </svg>
            <span>{signingOut ? "…" : "Sign out"}</span>
          </button>
          {signOutFailed && <p role="alert">Chưa đăng xuất được. Vui lòng thử lại.</p>}
        </section>
      )}

      <div className="sidebar-footer">
        <span className={`dot ${connectError ? "bad" : info ? (info.llm.is_offline ? "warn" : "ok") : ""}`} />
        <span className="footer-text">
          {connectError
            ? "Backend unreachable"
            : info
              ? info.llm.is_offline
                ? "Offline mode"
                : `${info.llm.provider} · ${info.llm.model}`
              : "Connecting…"}
        </span>
      </div>

      {pendingDelete && (
        <div
          className="confirm-modal-overlay"
          role="dialog"
          aria-modal="true"
          aria-labelledby="confirm-delete-title"
          onClick={() => setPendingDelete(null)}
          onKeyDown={(e) => {
            if (e.key === "Escape") setPendingDelete(null);
          }}
        >
          <div className="confirm-modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="confirm-modal-head">
              <span className="confirm-modal-icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </span>
              <h3 id="confirm-delete-title">Delete chat?</h3>
            </div>
            <p className="confirm-modal-desc">
              Are you sure you want to delete <strong>“{pendingDelete.title}”</strong>? This conversation and its logs will be permanently removed.
            </p>
            <div className="confirm-modal-actions">
              <button
                type="button"
                className="confirm-btn-cancel"
                onClick={() => setPendingDelete(null)}
                autoFocus
              >
                Cancel
              </button>
              <button
                type="button"
                className="confirm-btn-danger"
                onClick={() => {
                  const targetId = pendingDelete.id;
                  setPendingDelete(null);
                  onDelete(targetId);
                }}
              >
                Delete
              </button>
            </div>
          </div>
        </div>
      )}
    </aside>
  );
}
