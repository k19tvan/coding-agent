import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as api from "./api";
import { isUploadedRepo } from "./repoUpload";
import {
  pickBrowserDirectory,
  startBrowserBridge,
  supportsBrowserDirectoryPicker,
} from "./browserBridge";
import { ApprovalModal } from "./components/ApprovalModal";
import type { InspectedLogEntry } from "./components/AgentTrace";
import { ChatView, type ChatMode } from "./components/ChatView";
import { CodeWorkspace } from "./components/CodeWorkspace/CodeWorkspace";
import { OpenFolderModal, saveRecentRepo } from "./components/CodeWorkspace/OpenFolderModal";
import { Sidebar } from "./components/Sidebar";
import type {
  AppInfo,
  ApprovalRequest,
  DecisionType,
  LineRange,
  SessionDetail,
  SessionSummary,
  TraceStep,
  RagQueryResponse,
  SendMessageResponse,
} from "./types";

const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));

const normalizeRepoFilePath = (rawPath: string): string =>
  rawPath.trim().replace(/\\/g, "/").replace(/^(?:\.\/+|\/+)/, "");

const DEFAULT_LEFT_WIDTH = 272;
const MIN_LEFT_WIDTH = 220;
const MAX_LEFT_WIDTH = 460;
const DEFAULT_RIGHT_WIDTH = 560;
const MIN_RIGHT_WIDTH = 360;
const MIN_CENTER_WIDTH = 340;

function readSavedWidth(key: string, fallback: number, min: number, max: number): number {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return fallback;
    const parsed = Number.parseInt(raw, 10);
    if (Number.isFinite(parsed)) {
      return Math.min(max, Math.max(min, parsed));
    }
  } catch {
    // Ignore storage errors
  }
  return fallback;
}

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
  const [inspectedLog, setInspectedLog] = useState<InspectedLogEntry | null>(null);
  const [workspaceRepoOverride, setWorkspaceRepoOverride] = useState<string | null>(null);
  const [mode, setMode] = useState<ChatMode>("triage");

  // VSCode-style Code Workspace & Citation Range Highlighting state (hidden by default on load)
  const [showWorkspace, setShowWorkspace] = useState(false);
  const [workspaceFullscreen, setWorkspaceFullscreen] = useState(false);
  const [activeFilePath, setActiveFilePath] = useState<string | null>(null);
  const [highlightRange, setHighlightRange] = useState<LineRange | null>(null);
  const [folderModalOpen, setFolderModalOpen] = useState(false);
  const browserBridgeStopRef = useRef<(() => void) | null>(null);
  const [, setBridgeConnected] = useState(false);

  // Synchronized Light / Dark theme for Chat + Code Explorer
  const [theme, setTheme] = useState<"light" | "dark">(() => {
    try {
      const saved = window.localStorage.getItem("opencubex.theme");
      if (saved === "dark" || saved === "light") return saved;
    } catch {
      // ignore
    }
    return "light";
  });

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      window.localStorage.setItem("opencubex.theme", theme);
    } catch {
      // ignore
    }
  }, [theme]);

  const [liveEvents, setLiveEvents] = useState<TraceStep[]>([]);
  const [pendingDiff, setPendingDiff] = useState<{ title: string; diff: string } | null>(null);

  const [workspaceRevision, setWorkspaceRevision] = useState(0);
  const selectWorkspaceFile = useCallback((path: string | null) => {
    setPendingDiff(null);
    setActiveFilePath(path);
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme((t) => (t === "light" ? "dark" : "light"));
  }, []);

  const navigationVersion = useRef(0);

  const handleRepoChange = useCallback((newRepo: string) => {
    setRepoPath(newRepo);
  }, []);

  const refreshSessions = useCallback(async () => {
    const res = await api.listSessions();
    setSessions(res.sessions);
  }, []);

  // A cancelled request can already have committed on the server. Undo only its own revision.
  const discardFolderSelection = useCallback(async (next: SessionDetail, previous?: SessionDetail) => {
    try {
      if (previous) {
        await api.updateSession(next.id, { repo_path: previous.repo_path, expected_updated_at: next.updated_at });
      } else {
        await api.deleteSession(next.id, next.updated_at);
      }
    } catch (err) {
      setError(errorText(err));
    }
    await refreshSessions().catch(err => setError(errorText(err)));
  }, [refreshSessions]);

  const handleOpenBrowserFolder = useCallback(
    async (openInNewChat = true, signal?: AbortSignal) => {
      if (pendingText !== null) return;
      const version = ++navigationVersion.current;
      const dirHandle = await pickBrowserDirectory();
      if (signal?.aborted || version !== navigationVersion.current) return;
      const virtualRepo = `bridge://${dirHandle.name}`;
      const previous = openInNewChat ? undefined : active ?? undefined;
      const targetSession = previous
        ? await api.updateSession(previous.id, { repo_path: virtualRepo })
        : await api.createSession(virtualRepo);
      if (signal?.aborted || version !== navigationVersion.current) {
        await discardFolderSelection(targetSession, previous);
        return;
      }
      setActive(targetSession);
      browserBridgeStopRef.current?.();
      browserBridgeStopRef.current = startBrowserBridge(
        targetSession.id,
        dirHandle,
        setBridgeConnected,
      );
      setRepoPath(virtualRepo);
      setActiveFilePath(null);
      setHighlightRange(null);
      setShowWorkspace(true);
      void refreshSessions().catch(err => setError(errorText(err)));
    },
    [pendingText, active, refreshSessions, discardFolderSelection],
  );

  const handleCreateLocalBridge = useCallback(async (signal?: AbortSignal) => {
    const created = active ? null : await api.createSession(repoPath || undefined);
    const targetId = created?.id ?? active!.id;
    if (signal?.aborted) {
      if (created) await discardFolderSelection(created);
      return null;
    }
    const { token } = await api.createBridgeToken(targetId);
    if (signal?.aborted) {
      if (created) await discardFolderSelection(created);
      return null;
    }
    if (created) {
      setActive(created);
      void refreshSessions().catch(err => setError(errorText(err)));
    }
    const origin = window.location.origin;
    const command = `curl -fsSL "${origin}/api/bridge/script" -o opencubex_bridge.py && python opencubex_bridge.py --server "${origin}" --session "${targetId}" --token "${token}" --repo .`;
    return { sessionId: targetId, token, command };
  }, [active, repoPath, refreshSessions, discardFolderSelection]);

  const handleOpenFolderSelect = useCallback(
    async (newRepo: string, openInNewChat = true, signal?: AbortSignal) => {
      if (pendingText !== null) throw new Error("Hãy đợi tác vụ trong chat hoàn tất rồi mở thư mục.");
      const path = newRepo.trim();
      if (!path) return;
      const version = ++navigationVersion.current;
      const previous = openInNewChat ? undefined : active ?? undefined;
      const next = previous
        ? await api.updateSession(previous.id, { repo_path: path })
        : await api.createSession(path);
      if (signal?.aborted || version !== navigationVersion.current) {
        await discardFolderSelection(next, previous);
        return;
      }
      browserBridgeStopRef.current?.();
      browserBridgeStopRef.current = null;
      setBridgeConnected(false);
      setError(null);
      setActiveApproval(null);
      setFetchedApprovals(next.pending_approvals ?? []);
      setApprovalModalOpen(false);
      setApprovalError(null);
      dismissedApprovalIdsRef.current.clear();
      setActiveFilePath(null);
      setHighlightRange(null);
      setWorkspaceRepoOverride(null);
      setPendingDiff(null);
      setActive(next);
      setRepoPath(next.repo_path ?? path);
      saveRecentRepo(next.repo_path ?? path);
      setShowWorkspace(true);
      void refreshSessions().catch(err => setError(errorText(err)));
    },
    [pendingText, active, refreshSessions, discardFolderSelection],
  );

  const handleClearFolder = useCallback(async () => {
    browserBridgeStopRef.current?.();
    browserBridgeStopRef.current = null;
    setBridgeConnected(false);
    setRepoPath(info?.default_repo_path ?? "");
    setActiveFilePath(null);
    setHighlightRange(null);
    if (active) {
      try {
        const updated = await api.updateSession(active.id, { repo_path: null });
        setActive(updated);
        await refreshSessions();
      } catch {
        setActive((prev) => (prev ? { ...prev, repo_path: null } : prev));
      }
    }
  }, [active, refreshSessions]);

  const renameSession = useCallback(
    async (id: string, title: string) => {
      const trimmed = title.trim();
      if (!trimmed) return;
      try {
        const updated = await api.updateSession(id, { title: trimmed });
        setActive((prev) => (prev?.id === id ? updated : prev));
        await refreshSessions();
      } catch (e) {
        setError(errorText(e));
      }
    },
    [refreshSessions],
  );

  // Resizable side panels
  const [leftWidth, setLeftWidth] = useState(() =>
    readSavedWidth("opencubex.leftWidth", DEFAULT_LEFT_WIDTH, MIN_LEFT_WIDTH, MAX_LEFT_WIDTH),
  );
  const [rightWidth, setRightWidth] = useState(() =>
    readSavedWidth("opencubex.rightWidth", DEFAULT_RIGHT_WIDTH, MIN_RIGHT_WIDTH, 960),
  );
  const [viewportWidth, setViewportWidth] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth : 1440,
  );

  useEffect(() => {
    const onResize = () => setViewportWidth(window.innerWidth);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  // Human-in-the-Loop (HITL) Approval state
  const [fetchedApprovals, setFetchedApprovals] = useState<ApprovalRequest[]>([]);
  const [activeApproval, setActiveApproval] = useState<ApprovalRequest | null>(null);
  const [approvalModalOpen, setApprovalModalOpen] = useState(false);
  const [approvalSubmitting, setApprovalSubmitting] = useState(false);
  const [approvalError, setApprovalError] = useState<string | null>(null);
  const dismissedApprovalIdsRef = useRef<Set<string>>(new Set());

  const syncSessionApprovals = useCallback(async (sessionId: string) => {
    const version = navigationVersion.current;
    try {
      const res = await api.listApprovals(sessionId, "all");
      if (version === navigationVersion.current) setFetchedApprovals(res.approvals ?? []);
    } catch {
      // Endpoint may not be mounted yet or session has no approvals
    }
  }, []);

  useEffect(() => {
    api
      .getInfo()
      .then((data) => { setInfo(data); if (data.default_repo_path) setRepoPath(current => current || data.default_repo_path || ""); })
      .catch(() => setConnectError(true));
    refreshSessions().catch(() => setConnectError(true));
  }, [refreshSessions]);

  useEffect(() => {
    const saved = localStorage.getItem("nhom20.pendingRun");
    if (!saved) return;
    const controller = new AbortController();
    const recover = async () => {
      try {
        const pending = JSON.parse(saved) as { run_id: string; session_id: string; repo_path: string };
        setPendingText("Recovering run…"); setRepoPath(pending.repo_path);
        await api.watchRun(pending.run_id, setLiveEvents, controller.signal);
        if (!controller.signal.aborted) { setActive(await api.getSession(pending.session_id)); await refreshSessions(); }
      } catch (e) { if (!controller.signal.aborted) setError(errorText(e)); }
      finally { if (!controller.signal.aborted) { localStorage.removeItem("nhom20.pendingRun"); setPendingText(null); } }
    };
    void recover();
    return () => controller.abort();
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
      if (activeApproval?.approval_id?.startsWith("uc03-")) {
        return;
      }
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
    const version = ++navigationVersion.current;
    setError(null);
    setApprovalError(null);
    setInspectedLog(null);
    setWorkspaceRepoOverride(null);
    dismissedApprovalIdsRef.current.clear();
    try {
      const detail = await api.getSession(id);
      if (version !== navigationVersion.current) return;
      setActiveApproval(null);
      setApprovalModalOpen(false);
      setActiveFilePath(null);
      setHighlightRange(null);
      setPendingDiff(null);
      setActive(detail);
      setRepoPath(detail.repo_path ?? info?.default_repo_path ?? "");
      setFetchedApprovals(detail.pending_approvals ?? []);
      void syncSessionApprovals(id);
    } catch (e) {
      if (version === navigationVersion.current) setError(errorText(e));
    }
  };

  const clearChat = async () => {
    if (pendingText !== null) return;
    setError(null);
    setInspectedLog(null);
    setFetchedApprovals([]);
    setActiveApproval(null);
    setApprovalModalOpen(false);
    setApprovalError(null);
    dismissedApprovalIdsRef.current.clear();
    if (active) {
      try {
        const cleared = await api.clearSessionMessages(active.id);
        setActive(cleared);
        await refreshSessions();
      } catch (e) {
        setError(errorText(e));
      }
    }
    window.setTimeout(() => {
      document.querySelector<HTMLTextAreaElement>(".composer textarea")?.focus();
    }, 30);
  };

  const deleteSessionLog = async (messageId: string) => {
    if (!active || pendingText !== null) return;
    setError(null);
    try {
      const res = await api.deleteSessionLog(active.id, messageId);
      setActive(res.session);
      setInspectedLog((prev) => (prev && prev.uid.startsWith(`${messageId}:`) ? null : prev));
    } catch (e) {
      setError(errorText(e));
    }
  };

  const newChat = () => {
    if (pendingText !== null) return;
    ++navigationVersion.current;
    setActive(null);
    setInspectedLog(null);
    setWorkspaceRepoOverride(null);
    setRepoPath(info?.default_repo_path ?? "");
    setActiveFilePath(null);
    setHighlightRange(null);
    setFolderModalOpen(false);
    setError(null);
    setFetchedApprovals([]);
    setActiveApproval(null);
    setApprovalModalOpen(false);
    setApprovalError(null);
    dismissedApprovalIdsRef.current.clear();
    window.setTimeout(() => {
      document.querySelector<HTMLTextAreaElement>(".composer textarea")?.focus();
    }, 30);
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
    (path: string, startLine?: number, endLine?: number, customRepoRoot?: string) => {
      const normalizedPath = normalizeRepoFilePath(path);
      if (!normalizedPath) return;

      setWorkspaceRepoOverride(customRepoRoot ?? null);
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

  const executeRunBugFix = useCallback(
    async (sessionId: string, title: string, description: string, targetRepo: string) => {
      setPendingText(`Chạy BugFixAgent trong Sandbox: ${title}`);
      setLiveEvents([]);
      setError(null);
      try {
        const job = await api.startRun("fix", { title, description, repo_path: targetRepo, confirmed: true }, sessionId);
        localStorage.setItem("nhom20.pendingRun", JSON.stringify({
          run_id: job.run_id, session_id: sessionId, repo_path: targetRepo,
        }));
        const fixRes = await api.watchRun<api.RunFixResponse>(job.run_id, setLiveEvents);
        if (fixRes.assistant_message) {
          setActive((latest) =>
            latest?.id === sessionId
              ? { ...latest, messages: [...latest.messages, fixRes.assistant_message!] }
              : latest,
          );
        }
        await refreshSessions().catch(() => undefined);
      } catch (err) {
        setError(errorText(err));
      } finally {
        localStorage.removeItem("nhom20.pendingRun");
        setPendingText(null);
        setLiveEvents([]);
      }
    },
    [refreshSessions],
  );

  const executeApplyPatch = useCallback(
    async (sessionId: string, diffText: string, targetRepo: string) => {
      setPendingText("Đang áp dụng bản vá vào repo...");
      setError(null);
      try {
        const patchRes = await api.applyPatch(sessionId, {
          diff: diffText,
          repo_path: targetRepo,
          confirmed: true,
        });
        setWorkspaceRevision(value => value + 1);
        setActive((latest) =>
          latest?.id === sessionId
            ? { ...latest, messages: [...latest.messages, patchRes.assistant_message] }
            : latest,
        );
        await refreshSessions().catch(() => undefined);
      } catch (err) {
        setError(errorText(err));
      } finally {
        setPendingText(null);
      }
    },
    [refreshSessions],
  );

  const handleKeepPatch = async (backupId: string) => {
    if (!active) return;
    setError(null);
    setPendingText("Đang lưu lựa chọn…");
    try {
      const updated = await api.updateSession(active.id, { dismiss_rollback: backupId });
      setActive(current => current?.id === updated.id ? updated : current);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setPendingText(null);
    }
  };

  const handleRevertPatch = useCallback(
    async (backupId: string) => {
      if (!active) return;
      setPendingText("Đang khôi phục các tệp về trạng thái gốc...");
      setError(null);
      try {
        const res = await api.revertPatch(active.id, backupId);
        setWorkspaceRevision(value => value + 1);
        setActive((latest) =>
          latest?.id === active.id
            ? { ...latest, messages: [...latest.messages, res.assistant_message] }
            : latest,
        );
        await refreshSessions().catch(() => undefined);
      } catch (err) {
        setError(errorText(err));
      } finally {
        setPendingText(null);
      }
    },
    [active, refreshSessions],
  );

  const handleRespondApproval = async (
    decision: DecisionType,
    editedPayload?: Record<string, unknown>,
  ) => {
    if (!activeApproval || approvalSubmitting) return;
    setApprovalSubmitting(true);
    setApprovalError(null);

    const sessionId = activeApproval.session_id ?? active?.id ?? undefined;
    try {
      if (activeApproval.tool_name === "bugfix_sandbox" && sessionId) {
        setApprovalModalOpen(false);
        setActiveApproval(null);
        setApprovalSubmitting(false);
        if (decision === "reject") return;
        const payload = editedPayload ?? activeApproval.payload ?? {};
        await executeRunBugFix(
          sessionId,
          String(payload.title || "Fix reported bug"),
          String(payload.description || payload.title || "Fix reported bug"),
          String(payload.repo_path || repoPath || ""),
        );
        return;
      }

      if (activeApproval.tool_name === "apply_patch" && sessionId) {
        setApprovalModalOpen(false);
        setActiveApproval(null);
        setApprovalSubmitting(false);
        if (decision === "reject") return;
        const payload = editedPayload ?? activeApproval.payload ?? {};
        await executeApplyPatch(
          sessionId,
          String(payload.diff || ""),
          String(payload.repo_path || repoPath || ""),
        );
        return;
      }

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

  const handleRequestRunBugFix = useCallback(
    (title: string, description: string, direct = false) => {
      if (!active) return;
      const targetRepo = repoPath.trim() || active.repo_path || "";
      if (direct) {
        void executeRunBugFix(active.id, title, description, targetRepo);
        return;
      }
      handleOpenApprovalModal({
        approval_id: `uc03-fix-${Date.now()}`,
        session_id: active.id,
        tool_name: "bugfix_sandbox",
        action_type: "run_bugfix_sandbox",
        risk_level: "medium",
        status: "pending",
        reason: `Chạy BugFixAgent trong bản sao cô lập của '${targetRepo || "workspace"}' để tái hiện lỗi, sinh patch và chạy pytest.`,
        payload: {
          title,
          description,
          repo_path: targetRepo,
        },
      });
    },
    [active, executeRunBugFix, handleOpenApprovalModal, repoPath],
  );

  const handleRequestApplyPatch = useCallback(
    (diff: string, direct = false) => {
      if (!active) return;
      const targetRepo = repoPath.trim() || active.repo_path || "";
      if (direct) {
        void executeApplyPatch(active.id, diff, targetRepo);
        return;
      }
      handleOpenApprovalModal({
        approval_id: `uc03-patch-${Date.now()}`,
        session_id: active.id,
        tool_name: "apply_patch",
        action_type: "apply_patch",
        risk_level: "high",
        status: "pending",
        reason: isUploadedRepo(targetRepo)
          ? "Áp dụng bản vá vào bản sao trên máy chủ. Thư mục trên máy bạn giữ nguyên."
          : `Áp dụng bản vá (unified diff) trực tiếp vào thư mục thật '${targetRepo || "workspace"}'.`,
        payload: {
          diff,
          repo_path: targetRepo,
        },
      });
    },
    [active, executeApplyPatch, handleOpenApprovalModal, repoPath],
  );

  const send = async (content: string, requestedMode?: ChatMode): Promise<boolean> => {
    const trimmed = content.trim();
    const isReview = /^\/review(?:\s|$)/i.test(trimmed);
    if (pendingText !== null) return false;
    const menu = trimmed.toLowerCase();
    if (menu === "/eval" || menu === "/approvals") {
      window.location.assign(menu === "/eval" ? "?workspace=evaluations" : "?workspace=approvals");
      return true;
    }

    if (trimmed.toLowerCase() === "/memory") {
      if (!repoPath.trim() || repoPath.startsWith("bridge://")) {
        setError("Select a repository on the backend host to view memory.");
        return false;
      }
      setError(null);
      window.location.assign(`?${new URLSearchParams({ memory: repoPath })}`);
      return true;
    }
    const taskCommand = /^\/plan(?:\s+(\S+))?$/i.exec(trimmed);
    if (taskCommand) {
      const params = new URLSearchParams({ task: taskCommand[1] ?? "" });
      if (!repoPath.startsWith("bridge://")) params.set("repo", repoPath);
      window.location.assign(`?${params}`);
      return true;
    }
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

    setPendingText(isReview ? "/review" : content);
    setLiveEvents([]);
    setError(null);

    try {
      const session = active ?? (await api.createSession(repoPath));
      if (!active) setActive(session);

      const body = isReview
        ? { diff: content.trimStart().slice(7).trimStart(), repo_path: repoPath.trim() || session.repo_path }
        : effectiveMode === "rag"
        ? { query: queryText, repo_path: repoPath.trim() || session.repo_path || null, session_id: session.id }
        : { content: isSlashIssue ? queryText : content, ...(repoPath.trim() ? { repo_path: repoPath.trim() } : {}) };
      const job = await api.startRun(isReview ? "review" : effectiveMode === "rag" ? "rag" : "chat", body, session.id);
      localStorage.setItem("nhom20.pendingRun", JSON.stringify({ run_id: job.run_id, session_id: session.id, repo_path: repoPath }));
      if (isReview || effectiveMode === "rag") {
        await api.watchRun<RagQueryResponse>(job.run_id, setLiveEvents);
        setActive(await api.getSession(session.id));
        await refreshSessions();
        return true;
      }
      const res = await api.watchRun<SendMessageResponse>(job.run_id, setLiveEvents);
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
      localStorage.removeItem("nhom20.pendingRun");
      setPendingText(null);
      setLiveEvents([]);
    }
  };

  // Exit workspace fullscreen on Escape
  useEffect(() => {
    if (!workspaceFullscreen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setWorkspaceFullscreen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [workspaceFullscreen]);

  const startPanelResize = useCallback(
    (side: "left" | "right", e: React.PointerEvent<HTMLDivElement>) => {
      e.preventDefault();
      const startX = e.clientX;
      const startLeft = leftWidth;
      const startRight = rightWidth;
      document.body.classList.add("is-resizing");

      const onMove = (ev: PointerEvent) => {
        const dx = ev.clientX - startX;
        const viewportW = window.innerWidth;
        if (side === "left") {
          const minRight = showWorkspace ? MIN_RIGHT_WIDTH : 0;
          const maxLeft = Math.min(
            MAX_LEFT_WIDTH,
            viewportW - MIN_CENTER_WIDTH - minRight,
          );
          const next = Math.min(Math.max(MIN_LEFT_WIDTH, startLeft + dx), Math.max(MIN_LEFT_WIDTH, maxLeft));
          setLeftWidth(next);
          if (showWorkspace) {
            const availableForRight = viewportW - next - MIN_CENTER_WIDTH;
            if (availableForRight < startRight) {
              const clampedRight = Math.max(MIN_RIGHT_WIDTH, availableForRight);
              setRightWidth(clampedRight);
              try {
                window.localStorage.setItem("opencubex.rightWidth", String(Math.round(clampedRight)));
              } catch {
                // ignore
              }
            }
          }
          try {
            window.localStorage.setItem("opencubex.leftWidth", String(Math.round(next)));
          } catch {
            // ignore
          }
        } else {
          const maxRight = Math.max(MIN_RIGHT_WIDTH, viewportW - leftWidth - MIN_CENTER_WIDTH);
          const next = Math.min(maxRight, Math.max(MIN_RIGHT_WIDTH, startRight - dx));
          setRightWidth(next);
          try {
            window.localStorage.setItem("opencubex.rightWidth", String(Math.round(next)));
          } catch {
            // ignore
          }
        }
      };

      const onUp = () => {
        document.body.classList.remove("is-resizing");
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
      };

      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
    },
    [leftWidth, rightWidth, showWorkspace],
  );

  const focusMessage = useCallback((messageId: string) => {
    const el = document.querySelector<HTMLElement>(`[data-message-id="${CSS.escape(messageId)}"]`);
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.classList.add("msg-flash");
    window.setTimeout(() => el.classList.remove("msg-flash"), 1400);
  }, []);

  const effectiveLeftWidth = showWorkspace
    ? Math.min(leftWidth, Math.max(MIN_LEFT_WIDTH, viewportWidth - MIN_CENTER_WIDTH - MIN_RIGHT_WIDTH - 10))
    : leftWidth;
  const effectiveRightWidth = showWorkspace
    ? Math.max(
        MIN_RIGHT_WIDTH,
        Math.min(rightWidth, viewportWidth - effectiveLeftWidth - MIN_CENTER_WIDTH - 10),
      )
    : rightWidth;

  return (
    <div
      className={`app ${showWorkspace ? "has-workspace" : "no-workspace"} ${workspaceFullscreen ? "workspace-fullscreen" : ""}`}
      style={{
        gridTemplateColumns: showWorkspace
          ? `${effectiveLeftWidth}px 5px minmax(${MIN_CENTER_WIDTH}px, 1fr) 5px ${effectiveRightWidth}px`
          : `${leftWidth}px 5px minmax(0, 1fr)`,
      }}
    >
      <Sidebar
        sessions={sessions}
        activeId={active?.id ?? null}
        activeSession={active}
        info={info}
        connectError={connectError}
        locked={pendingText !== null}
        inspectedLogId={inspectedLog?.uid ?? null}
        onSelect={openSession}
        onNew={newChat}
        onDelete={removeSession}
        onRename={renameSession}
        onFocusMessage={focusMessage}
        onOpenFile={openFileInWorkspace}
        onInspectLog={setInspectedLog}
        onDeleteLog={deleteSessionLog}
      />
      <div
        className="panel-resizer"
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize sidebar"
        title="Drag to resize · Double-click to reset"
        onPointerDown={(e) => startPanelResize("left", e)}
        onDoubleClick={() => {
          setLeftWidth(DEFAULT_LEFT_WIDTH);
          try {
            window.localStorage.setItem("opencubex.leftWidth", String(DEFAULT_LEFT_WIDTH));
          } catch {
            // ignore
          }
        }}
      />
      <ChatView
        session={active}
        repoPath={repoPath}
        pendingText={pendingText}
        liveEvents={liveEvents}
        error={error}
        showWorkspace={showWorkspace}
        theme={theme}
        mode={mode}
        pendingApprovals={pendingApprovals}
        recentApprovals={allSessionApprovals}
        onModeChange={setMode}
        onRepoChange={handleRepoChange}
        onSend={send}
        onToggleWorkspace={() => {
          setShowWorkspace((v) => !v);
          setWorkspaceFullscreen(false);
        }}
        onToggleTheme={toggleTheme}
        onOpenFile={openFileInWorkspace}
        onOpenApprovalModal={handleOpenApprovalModal}
        onRunBugFix={handleRequestRunBugFix}
        onApplyPatch={handleRequestApplyPatch}
        onKeepPatch={handleKeepPatch}
        onRevertPatch={handleRevertPatch}
        onInspectDiff={(diff) => {
          setPendingDiff({ title: "So sánh Trước / Sau thay đổi (Patch Diff)", diff });
          setShowWorkspace(true);
        }}
        onOpenFolder={() => setFolderModalOpen(true)}
        onClearFolder={handleClearFolder}
        onClearChat={clearChat}
        inspectedLog={inspectedLog}
        onSelectInspectedLog={setInspectedLog}
        onCloseInspectedLog={() => setInspectedLog(null)}
        onOpenAgentCode={(path, startLine, endLine) => {
          openFileInWorkspace(path, startLine, endLine, "__agent__");
        }}
      />
      {showWorkspace && (
        <>
          <div
            className="panel-resizer"
            role="separator"
            aria-orientation="vertical"
            aria-label="Resize Code Workspace"
            title="Drag to resize · Double-click to reset"
            onPointerDown={(e) => startPanelResize("right", e)}
            onDoubleClick={() => {
              setRightWidth(DEFAULT_RIGHT_WIDTH);
              try {
                window.localStorage.setItem("opencubex.rightWidth", String(DEFAULT_RIGHT_WIDTH));
              } catch {
                // ignore
              }
            }}
          />
          <CodeWorkspace
            key={JSON.stringify([workspaceRepoOverride ?? repoPath, active?.id])}
            revision={workspaceRevision}
            repoPath={workspaceRepoOverride ?? repoPath}
            sessionId={active?.id ?? null}
            activeFilePath={activeFilePath}
            highlightRange={highlightRange}
            pendingDiff={pendingDiff}
            isFullscreen={workspaceFullscreen}
            hasActiveChat={Boolean(active)}
            onSelectFile={selectWorkspaceFile}
            onCloseDiff={() => setPendingDiff(null)}
            onToggleFullscreen={() => setWorkspaceFullscreen((v) => !v)}
            onCloseWorkspace={() => {
              setShowWorkspace(false);
              setWorkspaceFullscreen(false);
            }}
            onRepoChange={handleOpenFolderSelect}
            onClearFolder={handleClearFolder}
          />
        </>
      )}
      <OpenFolderModal
        isOpen={folderModalOpen}
        currentRepoPath={repoPath}
        hasActiveChat={Boolean(active)}
        onSelectRepo={handleOpenFolderSelect}
        onOpenBrowserFolder={supportsBrowserDirectoryPicker() ? handleOpenBrowserFolder : undefined}
        onCreateLocalBridge={handleCreateLocalBridge}
        onClose={() => setFolderModalOpen(false)}
      />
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
