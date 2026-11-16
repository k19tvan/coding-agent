import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as api from "./api";
import { ApprovalModal } from "./components/ApprovalModal";
import { ChatView, type ChatMode } from "./components/ChatView";
import { CodeWorkspace } from "./components/CodeWorkspace/CodeWorkspace";
import { Sidebar } from "./components/Sidebar";
import type {
  AppInfo,
  ApprovalRequest,
  ChatMessage,
  DecisionType,
  LineRange,
  SessionDetail,
  SessionSummary,
} from "./types";

const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));

const normalizeRepoFilePath = (rawPath: string): string =>
  rawPath.trim().replace(/\\/g, "/").replace(/^(?:\.\/+|\/+)/, "");

function collectApprovalsFromSession(
  session: SessionDetail | null,
  extraApprovals: ApprovalRequest[] = [],
): ApprovalRequest[] {
  const map = new Map<string, ApprovalRequest>();

  const register = (items?: ApprovalRequest[]) => {
    if (!items) return;
    for (const item of items) {
      if (item && item.approval_id) {
        map.set(item.approval_id, item);
      }
    }
  };

  if (session) {
    register(session.pending_approvals);
    for (const msg of session.messages ?? []) {
      register(msg.approval_requests);
      register(msg.result?.approval_requests);
      register(msg.outcome?.approval_requests);
      register(msg.outcome?.result?.approval_requests);
    }
  }

  register(extraApprovals);

  return Array.from(map.values());
}

export default function App() {
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [connectError, setConnectError] = useState(false);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [active, setActive] = useState<SessionDetail | null>(null);
  const [repoPath, setRepoPath] = useState("");
  const [pendingText, setPendingText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<ChatMode>("triage");

  // VSCode-style Code Workspace & Citation Range Highlighting state
  const [showWorkspace, setShowWorkspace] = useState(true);
  const [activeFilePath, setActiveFilePath] = useState<string | null>(null);
  const [highlightRange, setHighlightRange] = useState<LineRange | null>(null);

  // Human-in-the-Loop (HITL) Approval state
  const [fetchedApprovals, setFetchedApprovals] = useState<ApprovalRequest[]>([]);
  const [activeApproval, setActiveApproval] = useState<ApprovalRequest | null>(null);
  const [approvalModalOpen, setApprovalModalOpen] = useState(false);
  const [approvalSubmitting, setApprovalSubmitting] = useState(false);
  const [approvalError, setApprovalError] = useState<string | null>(null);
  const dismissedApprovalIdsRef = useRef<Set<string>>(new Set());

  const refreshSessions = useCallback(async () => {
    const res = await api.listSessions();
    setSessions(res.sessions);
  }, []);

  const syncSessionApprovals = useCallback(async (sessionId: string) => {
    try {
      const res = await api.listApprovals(sessionId, "all");
      setFetchedApprovals(res.approvals ?? []);
    } catch {
      // Endpoint may not be mounted yet or session has no approvals
    }
  }, []);

  useEffect(() => {
    api
      .getInfo()
      .then(setInfo)
      .catch(() => setConnectError(true));
    refreshSessions().catch(() => setConnectError(true));
  }, [refreshSessions]);

  const allSessionApprovals = useMemo(
    () => collectApprovalsFromSession(active, fetchedApprovals),
    [active, fetchedApprovals],
  );

  const pendingApprovals = useMemo(
    () => allSessionApprovals.filter((a) => a.status === "pending"),
    [allSessionApprovals],
  );

  // Auto-open modal when a new pending approval arrives
  useEffect(() => {
    if (pendingApprovals.length === 0) {
      setApprovalModalOpen(false);
      setActiveApproval(null);
      return;
    }

    const nextPending =
      pendingApprovals.find((a) => a.approval_id === activeApproval?.approval_id) ??
      pendingApprovals[0];

    setActiveApproval(nextPending);
    if (!dismissedApprovalIdsRef.current.has(nextPending.approval_id)) {
      setApprovalModalOpen(true);
    }
  }, [pendingApprovals, activeApproval?.approval_id]);

  const openSession = async (id: string) => {
    if (pendingText !== null) return;
    setError(null);
    setApprovalError(null);
    dismissedApprovalIdsRef.current.clear();
    try {
      const detail = await api.getSession(id);
      setActive(detail);
      setRepoPath(detail.repo_path ?? "");
      setFetchedApprovals(detail.pending_approvals ?? []);
      void syncSessionApprovals(id);
    } catch (e) {
      setError(errorText(e));
    }
  };

  const newChat = () => {
    if (pendingText !== null) return;
    setActive(null);
    setRepoPath("");
    setError(null);
    setFetchedApprovals([]);
    setActiveApproval(null);
    setApprovalModalOpen(false);
    setApprovalError(null);
    dismissedApprovalIdsRef.current.clear();
  };

  const removeSession = async (id: string) => {
    setError(null);
    try {
      await api.deleteSession(id);
      if (active?.id === id) newChat();
      await refreshSessions();
    } catch (e) {
      setError(errorText(e));
    }
  };

  const openFileInWorkspace = useCallback(
    (path: string, startLine?: number, endLine?: number) => {
      const normalizedPath = normalizeRepoFilePath(path);
      if (!normalizedPath) return;

      setShowWorkspace(true);
      setActiveFilePath(normalizedPath);

      if (startLine !== undefined && startLine > 0) {
        const effectiveEnd = endLine !== undefined && endLine >= startLine ? endLine : startLine;
        setHighlightRange({
          path: normalizedPath,
          startLine,
          endLine: effectiveEnd,
          nonce: Date.now(),
        });
      } else {
        setHighlightRange(null);
      }
    },
    [],
  );

  const handleOpenApprovalModal = useCallback((approval: ApprovalRequest) => {
    dismissedApprovalIdsRef.current.delete(approval.approval_id);
    setActiveApproval(approval);
    setApprovalError(null);
    setApprovalModalOpen(true);
  }, []);

  const handleDismissApprovalModal = useCallback(() => {
    if (activeApproval) {
      dismissedApprovalIdsRef.current.add(activeApproval.approval_id);
    }
    setApprovalModalOpen(false);
  }, [activeApproval]);

  const handleRespondApproval = async (
    decision: DecisionType,
    editedPayload?: Record<string, unknown>,
  ) => {
    if (!activeApproval || approvalSubmitting) return;
    setApprovalSubmitting(true);
    setApprovalError(null);

    const sessionId = active?.id ?? activeApproval.session_id ?? undefined;
    try {
      let res: Awaited<ReturnType<typeof api.respondApproval>>;
      try {
        res = await api.respondApproval(activeApproval.approval_id, {
          decision,
          payload: editedPayload,
          session_id: sessionId,
          run_id: activeApproval.run_id ?? undefined,
        });
      } catch (err) {
        if (err instanceof api.ApiError && err.status === 404 && sessionId) {
          res = await api.resumeSession(sessionId, {
            decision,
            approval_id: activeApproval.approval_id,
            payload: editedPayload,
          });
        } else {
          throw err;
        }
      }

      const updatedApproval = res.approval;
      setFetchedApprovals((prev) => {
        const filtered = prev.filter((a) => a.approval_id !== updatedApproval.approval_id);
        const nextFromResult = res.result?.approval_requests ?? [];
        return [...filtered, updatedApproval, ...nextFromResult];
      });

      if (res.session) {
        setActive(res.session);
      } else if (sessionId) {
        try {
          const freshDetail = await api.getSession(sessionId);
          setActive(freshDetail);
        } catch {
          // Fallback local state update if getSession fails
          setActive((latest) => {
            if (!latest || latest.id !== sessionId) return latest;
            const nextMessages = [...latest.messages];
            if (res.assistant_message) {
              nextMessages.push(res.assistant_message);
            } else if (res.result && nextMessages.length > 0) {
              const lastIdx = nextMessages.length - 1;
              const lastMsg = nextMessages[lastIdx];
              if (lastMsg.role === "assistant") {
                nextMessages[lastIdx] = {
                  ...lastMsg,
                  content: res.result.message || lastMsg.content,
                  result: res.result,
                };
              }
            }
            const remainingPending = (latest.pending_approvals ?? []).filter(
              (a) => a.approval_id !== updatedApproval.approval_id,
            );
            return {
              ...latest,
              messages: nextMessages,
              pending_approvals: [
                ...remainingPending,
                ...(res.result?.approval_requests?.filter((a) => a.status === "pending") ?? []),
              ],
            };
          });
        }
      }

      await refreshSessions().catch(() => undefined);
    } catch (e) {
      setApprovalError(errorText(e));
    } finally {
      setApprovalSubmitting(false);
    }
  };

  const send = async (content: string, requestedMode?: ChatMode): Promise<boolean> => {
    const trimmed = content.trim();
    const isSlashAsk = trimmed.toLowerCase().startsWith("/ask ") || trimmed.toLowerCase().startsWith("/qa ");
    const isSlashIssue = trimmed.toLowerCase().startsWith("/issue ") || trimmed.toLowerCase().startsWith("/triage ");
    const effectiveMode: ChatMode = isSlashAsk ? "rag" : (isSlashIssue ? "triage" : (requestedMode ?? mode));
    
    let queryText = trimmed;
    if (isSlashAsk) {
      queryText = trimmed.toLowerCase().startsWith("/ask ") ? trimmed.slice(5).trim() : trimmed.slice(4).trim();
    } else if (isSlashIssue) {
      queryText = trimmed.toLowerCase().startsWith("/issue ") ? trimmed.slice(7).trim() : trimmed.slice(8).trim();
    }

    if (!queryText) return false;

    setPendingText(content);
    setError(null);

    try {
      const session = active ?? (await api.createSession());
      if (!active) setActive(session);

      if (effectiveMode === "rag") {
        const nowIso = new Date().toISOString();
        const userMessage: ChatMessage = {
          id: `user-rag-${Date.now()}`,
          role: "user",
          content,
          created_at: nowIso,
        };

        try {
          const ragRes = await api.queryRag({
            query: queryText,
            repo_path: repoPath.trim() || session.repo_path || null,
            session_id: session.id,
          });

          const assistantMessage: ChatMessage = {
            id: `assistant-rag-${Date.now()}`,
            role: "assistant",
            route: "rag_qa",
            content: ragRes.answer,
            created_at: new Date().toISOString(),
            citations: ragRes.citations,
            grounded: ragRes.grounded,
            insufficient_evidence: ragRes.insufficient_evidence,
            result:
              ragRes.trace && ragRes.trace.length > 0
                ? {
                    status: ragRes.insufficient_evidence ? "needs_user" : "completed",
                    trace: ragRes.trace,
                    citations: ragRes.citations,
                  }
                : null,
          };

          setActive((latest) =>
            latest?.id === session.id
              ? {
                  ...latest,
                  repo_path: repoPath.trim() || latest.repo_path,
                  messages: [...latest.messages, userMessage, assistantMessage],
                }
              : latest,
          );
          return true;
        } catch (ragErr) {
          if (ragErr instanceof api.ApiError && ragErr.status === 503) {
            setError(
              `Codebase Q&A (RAG) is currently unavailable (503): ${ragErr.message}`,
            );
            return false;
          }
          throw ragErr;
        }
      }

      const res = await api.sendMessage(session.id, isSlashIssue ? (queryText || content) : content, repoPath);
      const newApprovals = [
        ...(res.pending_approvals ?? []),
        ...(res.approval_requests ?? []),
        ...(res.assistant_message.approval_requests ?? []),
        ...(res.assistant_message.result?.approval_requests ?? []),
      ];

      if (newApprovals.length > 0) {
        setFetchedApprovals((prev) => {
          const map = new Map(prev.map((a) => [a.approval_id, a]));
          for (const item of newApprovals) {
            map.set(item.approval_id, item);
          }
          return Array.from(map.values());
        });
      }

      setActive((latest) =>
        latest?.id === session.id
          ? {
              ...latest,
              title: res.session.title,
              repo_path: repoPath.trim() || latest.repo_path,
              messages: [...latest.messages, res.user_message, res.assistant_message],
              pending_approvals:
                res.pending_approvals ??
                res.session.pending_approvals ??
                latest.pending_approvals,
            }
          : latest,
      );
      void syncSessionApprovals(session.id);
      await refreshSessions();
      return true;
    } catch (e) {
      setError(errorText(e));
      await refreshSessions().catch(() => undefined);
      return false;
    } finally {
      setPendingText(null);
    }
  };

  return (
    <div className={`app ${showWorkspace ? "has-workspace" : "no-workspace"}`}>
      <Sidebar
        sessions={sessions}
        activeId={active?.id ?? null}
        info={info}
        connectError={connectError}
        locked={pendingText !== null}
        onSelect={openSession}
        onNew={newChat}
        onDelete={removeSession}
      />
      <ChatView
        session={active}
        repoPath={repoPath}
        pendingText={pendingText}
        error={error}
        showWorkspace={showWorkspace}
        mode={mode}
        pendingApprovals={pendingApprovals}
        recentApprovals={allSessionApprovals}
        onModeChange={setMode}
        onRepoChange={setRepoPath}
        onSend={send}
        onToggleWorkspace={() => setShowWorkspace((v) => !v)}
        onOpenFile={openFileInWorkspace}
        onOpenApprovalModal={handleOpenApprovalModal}
      />
      {showWorkspace && (
        <CodeWorkspace
          repoPath={repoPath}
          activeFilePath={activeFilePath}
          highlightRange={highlightRange}
          onSelectFile={(path) => {
            setActiveFilePath(path);
          }}
          onCloseWorkspace={() => setShowWorkspace(false)}
        />
      )}
      <ApprovalModal
        approval={activeApproval}
        open={approvalModalOpen}
        submitting={approvalSubmitting}
        error={approvalError}
        onRespond={handleRespondApproval}
        onDismiss={handleDismissApprovalModal}
      />
    </div>
  );
}
