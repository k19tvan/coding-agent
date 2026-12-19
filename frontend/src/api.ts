import { currentAccountId, workspaceRequestSignal } from "./authContext";
import type {
  AppInfo,
  ApprovalRequest,
  ApprovalRespondResponse,
  BrowseRepoResponse,
  DecisionType,
  EvalReport,
  AuditEvent,
  MemoryResponse,
  MemoryEntry,
  FeatureTaskReport,
  RagQueryResponse,
  RepoFileResponse,
  RepoTreeResponse,
  ResolveRepoResponse,
  SendMessageResponse,
  SessionDetail,
  SessionSummary,
  TraceStep,
  RunJob,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public code?: string,
  ) {
    super(message);
  }
}

function checkSession(accountId: string | null, status: number) {
  if (accountId && status === 401 && currentAccountId() === accountId) {
    window.dispatchEvent(new Event("opencubex:session-expired"));
  }
}

// Match this tab's account to the session cookie, which is shared between tabs.
export async function workspaceFetch(url: string, init?: RequestInit): Promise<Response> {
  const signal = workspaceRequestSignal(init?.signal);
  const accountId = currentAccountId();
  if (!accountId) return fetch(url, init);
  const headers = new Headers(init?.headers);
  headers.set("X-Workspace-Account", accountId);
  const res = await fetch(url, {
    ...init, headers, signal, mode: "same-origin", credentials: "same-origin", redirect: "error", cache: "no-store",
  });
  checkSession(accountId, res.status);
  signal?.throwIfAborted();
  return res;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await workspaceFetch(url, init);
  let data: unknown = null;
  try {
    data = await res.json();
  } catch {
    workspaceRequestSignal(init?.signal)?.throwIfAborted();
    // Non-JSON body; the status check below reports the failure.
  }
  if (!res.ok) {
    const body = data as { error?: string; code?: string } | null;
    throw new ApiError(res.status, body?.error ?? `HTTP ${res.status}`, body?.code);
  }
  return data as T;
}

const jsonRequest = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

const sessionUrl = (id: string) => `/api/sessions/${encodeURIComponent(id)}`;

export const getInfo = () => request<AppInfo>("/api/info");

export const resetDemo = () =>
  request<{ reset: true; file_count: number }>("/api/repo/reset-demo", jsonRequest("POST", { confirmed: true }));

export const listSessions = () => request<{ sessions: SessionSummary[] }>("/api/sessions");

export const createSession = (repoPath?: string) =>
  request<SessionDetail>(
    "/api/sessions",
    jsonRequest("POST", repoPath && repoPath.trim() ? { repo_path: repoPath.trim() } : {}),
  );

export const getSession = (id: string, signal?: AbortSignal) =>
  request<SessionDetail>(sessionUrl(id), { signal });

export const updateSession = (id: string, body: { title?: string; repo_path?: string | null; dismiss_rollback?: string; expected_updated_at?: string }) =>
  request<SessionDetail>(sessionUrl(id), jsonRequest("PATCH", body));

export const deleteSession = (id: string, expectedUpdatedAt?: string) => {
  const query = expectedUpdatedAt ? "?" + new URLSearchParams({ expected_updated_at: expectedUpdatedAt }) : "";
  return request<{ ok: boolean }>(sessionUrl(id) + query, { method: "DELETE" });
};

export const deleteSessionLog = (sessionId: string, messageId: string) =>
  request<{ session: SessionDetail }>(
    `${sessionUrl(sessionId)}/logs/${encodeURIComponent(messageId)}`,
    { method: "DELETE" },
  );

export const sendMessage = (id: string, content: string, repoPath: string) =>
  request<SendMessageResponse>(
    `${sessionUrl(id)}/messages`,
    jsonRequest("POST", repoPath.trim() ? { content, repo_path: repoPath.trim() } : { content }),
  );

// The server emits a single JSON data line per event. Use the same decoder for
// session streams and authenticated run streams, including split UTF-8 chunks.
async function readFrames(body: ReadableStream<Uint8Array>, onFrame: (frame: string) => void) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() ?? "";
      frames.forEach(onFrame);
      if (done) break;
    }
    if (buffer.trim()) onFrame(buffer);
  } finally {
    await reader.cancel().catch(() => {});
  }
}

async function readSseStream<T>(
  url: string,
  payload: Record<string, unknown>,
  onTraceEvent?: (event: TraceStep) => void,
): Promise<T | null> {
  const res = await workspaceFetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  if (res.status === 404 || !res.body) {
    return null;
  }
  if (!res.ok) {
    const errBody = await res.json().catch(() => ({}));
    throw new ApiError(res.status, errBody?.error || res.statusText || "Request failed", errBody?.code);
  }

  let finalPayload: T | null = null;

  const processFrame = (frame: string) => {
    const lines = frame.split(/\r?\n/);
    for (const line of lines) {
      if (!line.startsWith("data:")) continue;
      const raw = line.slice(5).trim();
      if (!raw) continue;
      let msg: { type?: string; event?: TraceStep; payload?: T; status?: number; error?: string; code?: string };
      try {
        msg = JSON.parse(raw);
      } catch {
        continue;
      }
      if (msg.type === "trace" && msg.event && onTraceEvent) {
        onTraceEvent(msg.event);
      } else if (msg.type === "done" && msg.payload) {
        finalPayload = msg.payload;
      } else if (msg.type === "error") {
        throw new ApiError(msg.status ?? 500, msg.error || "Stream error", msg.code);
      }
    }
  };

  await readFrames(res.body, processFrame);
  if (!finalPayload) {
    throw new ApiError(500, "Stream ended without final response", "stream_incomplete");
  }
  return finalPayload;
}

export async function sendMessageStream(
  id: string,
  content: string,
  repoPath: string,
  onTraceEvent?: (event: TraceStep) => void,
): Promise<SendMessageResponse> {
  const payload = repoPath.trim() ? { content, repo_path: repoPath.trim() } : { content };
  const streamed = await readSseStream<SendMessageResponse>(`${sessionUrl(id)}/messages/stream`, payload, onTraceEvent);
  if (streamed !== null) return streamed;
  return sendMessage(id, content, repoPath);
}

export interface RunFixResponse {
  approval_required?: boolean;
  approval?: ApprovalRequest;
  assistant_message?: import("./types").ChatMessage;
  result?: import("./types").IssueResult;
  session?: SessionSummary;
}

export async function runBugFixStream(
  id: string,
  body: { title: string; description: string; repo_path?: string; confirmed?: boolean },
  onTraceEvent?: (event: TraceStep) => void,
): Promise<RunFixResponse> {
  const streamed = await readSseStream<RunFixResponse>(`${sessionUrl(id)}/fix/stream`, body, onTraceEvent);
  if (streamed !== null) return streamed;
  return request<RunFixResponse>(`${sessionUrl(id)}/fix`, jsonRequest("POST", body));
}

export const applyPatch = (
  id: string,
  body: { diff: string; repo_path?: string; confirmed: boolean },
) =>
  request<{ applied: boolean; backup_id?: string; assistant_message: import("./types").ChatMessage; session: SessionSummary }>(
    `${sessionUrl(id)}/apply-patch`,
    jsonRequest("POST", body),
  );

export const revertPatch = (
  id: string,
  backupId: string,
) =>
  request<{ reverted: boolean; files: string[]; assistant_message: import("./types").ChatMessage; session: SessionSummary }>(
    `${sessionUrl(id)}/revert-patch`,
    jsonRequest("POST", { backup_id: backupId, confirmed: true }),
  );

export const getRepoTree = (repoPath?: string, sessionId?: string) => {
  const params = new URLSearchParams();
  if (repoPath && repoPath.trim()) params.set("repo_path", repoPath.trim());
  if (sessionId && sessionId.trim()) params.set("session_id", sessionId.trim());
  const qs = params.toString();
  return request<RepoTreeResponse>(`/api/repo/tree${qs ? `?${qs}` : ""}`);
};

export const getRepoFile = (path: string, repoPath?: string, sessionId?: string) => {
  const params = new URLSearchParams({ path });
  if (repoPath && repoPath.trim()) {
    params.set("repo_path", repoPath.trim());
  }
  if (sessionId && sessionId.trim()) {
    params.set("session_id", sessionId.trim());
  }
  return request<RepoFileResponse>(`/api/repo/file?${params.toString()}`);
};

export function saveRepoFile(sessionId: string, path: string, version: string, content: string) {
  return request<{ edit_version: string; size: number }>(
    `${sessionUrl(sessionId)}/save-file`,
    jsonRequest("POST", { path, version, content, confirmed: true }),
  );
}

export const createBridgeToken = (sessionId: string) =>
  request<{
    session_id: string;
    token: string;
    status: { connected: boolean; client_type: string | null; root_name: string | null };
  }>(`${sessionUrl(sessionId)}/bridge/token`, { method: "POST", body: "{}" });

export const getBridgeStatus = (sessionId: string) =>
  request<{ connected: boolean; client_type: string | null; root_name: string | null }>(
    `${sessionUrl(sessionId)}/bridge/status`,
  );

export const disconnectBridge = (sessionId: string) =>
  request<{ ok: boolean }>(`${sessionUrl(sessionId)}/bridge/disconnect`, {
    method: "POST",
    body: "{}",
  });

export const clearCiMemory = (repoPath?: string) => {
  const qs = repoPath && repoPath.trim() ? `?repo_path=${encodeURIComponent(repoPath.trim())}` : "";
  return request<{ ok: boolean }>(`/api/ci-memory${qs}`, { method: "DELETE" });
};

const memoryUrl = (repoPath: string, key?: string) =>
  `/api/memory?repo_path=${encodeURIComponent(repoPath)}${key ? `&key=${encodeURIComponent(key)}` : ""}`;

export const listMemory = (repoPath: string) => request<MemoryResponse>(memoryUrl(repoPath));

export const saveMemory = (repoPath: string, key: string, value: string) =>
  request<{ entry: MemoryEntry }>("/api/memory", jsonRequest("PUT", { repo_path: repoPath, key, value }));

export const deleteMemory = (repoPath: string, key?: string) =>
  request<{ deleted: number }>(memoryUrl(repoPath, key), { method: "DELETE" });

const taskUrl = (id: string) => `/api/tasks/${encodeURIComponent(id)}`;

export const createFeatureTask = (body: {
  task_id: string;
  repo_path: string;
  title: string;
  description: string;
  session_id?: string;
}) => request<FeatureTaskReport>("/api/tasks", jsonRequest("POST", body));

export const getFeatureTask = (id: string, signal?: AbortSignal) =>
  request<FeatureTaskReport>(taskUrl(id), { signal });

export const resumeFeatureTask = (id: string, sessionId?: string) =>
  request<FeatureTaskReport>(
    `${taskUrl(id)}/resume`,
    jsonRequest("POST", sessionId ? { session_id: sessionId } : {}),
  );

export const applyFeatureTask = (
  id: string,
  body: { confirmed: boolean; repo_path?: string; session_id?: string },
) =>
  request<{ applied: boolean; task_id: string; backup_id: string; repo_path: string; files: string[] }>(
    `${taskUrl(id)}/apply`,
    jsonRequest("POST", body),
  );

export const revertFeatureTask = (id: string, backupId: string, sessionId?: string) =>
  request<{ reverted: boolean; task_id: string; repo_path: string; files: string[] }>(
    `${taskUrl(id)}/revert`,
    jsonRequest("POST", {
      backup_id: backupId,
      confirmed: true,
      ...(sessionId ? { session_id: sessionId } : {}),
    }),
  );

export const browseRepoFolder = (initialDir?: string) =>
  request<BrowseRepoResponse>(
    "/api/repo/browse",
    jsonRequest("POST", initialDir ? { initial_dir: initialDir } : {}),
  );

export const resolveRepoFolder = (query: { path?: string; name?: string }) =>
  request<ResolveRepoResponse>("/api/repo/resolve", jsonRequest("POST", query));

export const listApprovals = (
  sessionId?: string,
  status: "pending" | "all" = "pending",
): Promise<{ approvals: ApprovalRequest[] }> => {
  const params = new URLSearchParams();
  if (sessionId && sessionId.trim()) {
    params.set("session_id", sessionId.trim());
  }
  if (status) {
    params.set("status", status);
  }
  const query = params.toString();
  return request<{ approvals: ApprovalRequest[] }>(`/api/approvals${query ? `?${query}` : ""}`);
};

export const respondApproval = (
  approvalId: string,
  body: {
    decision: DecisionType;
    payload?: Record<string, unknown>;
    session_id?: string;
    run_id?: string;
  },
): Promise<ApprovalRespondResponse> =>
  request<ApprovalRespondResponse>(
    `/api/approvals/${encodeURIComponent(approvalId)}/respond`,
    jsonRequest("POST", body),
  );

export const resumeSession = (
  sessionId: string,
  body: {
    decision: DecisionType;
    approval_id?: string;
    payload?: Record<string, unknown>;
  },
): Promise<ApprovalRespondResponse> =>
  request<ApprovalRespondResponse>(
    `${sessionUrl(sessionId)}/resume`,
    jsonRequest("POST", body),
  );

export const clearSessionMessages = async (sessionId: string): Promise<SessionDetail> =>
  (await request<{ session: SessionDetail }>(`${sessionUrl(sessionId)}/clear`, jsonRequest("POST", {}))).session;

export const queryRag = (body: {
  query: string;
  repo_path?: string | null;
  session_id?: string;
  top_k?: number;
}): Promise<RagQueryResponse> =>
  request<RagQueryResponse>("/api/rag/query", jsonRequest("POST", body));

export const startRun = (kind: "rag" | "chat" | "fix" | "review", body: unknown, sessionId?: string) =>
  request<RunJob>("/api/runs", jsonRequest("POST", { kind, body, session_id: sessionId }));
export const getRun = <T,>(id: string) => request<RunJob<T>>(`/api/runs/${encodeURIComponent(id)}`);
export const getTrace = (id: string) => request<{ trace: TraceStep[] }>(`/api/runs/${encodeURIComponent(id)}/trace`);

export function watchRun<T>(id: string, onTrace: (trace: TraceStep[]) => void, signal?: AbortSignal): Promise<T> {
  signal = workspaceRequestSignal(signal);
  return new Promise((resolve, reject) => {
    let finished = false;
    let source: EventSource | null = null;
    let timer: ReturnType<typeof setInterval> | undefined;
    let polling = false;
    let cursor = 0;
    let trace: TraceStep[] = [];
    let failures = 0;
    const stop = () => { finished = true; source?.close(); if (timer) clearInterval(timer); signal?.removeEventListener("abort", abort); };
    const abort = () => { stop(); reject(new Error("Stopped watching run")); };
    const accept = (job: RunJob<T>) => {
      if (finished || job.status === "running") return;
      stop();
      if (job.status === "completed" && job.result !== undefined) resolve(job.result);
      else reject(new Error(job.error ?? `Run ${job.status}`));
    };
    const poll = async () => {
      if (polling || finished) return;
      polling = true;
      try {
        const [job, snapshot] = await Promise.all([getRun<T>(id), getTrace(id)]);
        if (finished) return;
        trace = snapshot.trace; cursor = trace.length; onTrace([...trace]); failures = 0;
        accept(job);
      } catch (error) {
        if (++failures >= 5) { stop(); reject(error); }
      } finally { polling = false; }
    };
    const onStep = (next: number, data: string) => {
      if (finished || !Number.isInteger(next) || next <= cursor) return;
      cursor = next;
      trace = [...trace, JSON.parse(data) as TraceStep];
      onTrace([...trace]);
    };
    const fallback = () => {
      source?.close();
      if (!finished && !timer) { void poll(); timer = setInterval(() => void poll(), 750); }
    };
    signal?.addEventListener("abort", abort, { once: true });
    if (signal?.aborted) return abort();
    const url = `/api/runs/${encodeURIComponent(id)}/events`;
    if (currentAccountId()) {
      // Native EventSource cannot bind a request to the account in this tab.
      void workspaceFetch(url, { headers: { Accept: "text/event-stream" }, signal }).then(async res => {
        if (!res.ok || !res.body) return;
        await readFrames(res.body, frame => {
          const event = /^event: *([^\r\n]+)/m.exec(frame)?.[1];
          const data = /^data: *([^\r\n]+)/m.exec(frame)?.[1];
          if (!data || finished) return;
          if (event === "trace") onStep(Number(/^id: *(\d+)/m.exec(frame)?.[1]), data);
          if (event === "done") accept(JSON.parse(data) as RunJob<T>);
        });
      }).then(fallback, fallback);
    } else {
      source = new EventSource(url);
      source.addEventListener("trace", (event: MessageEvent) => onStep(Number(event.lastEventId), event.data));
      source.addEventListener("done", (event: MessageEvent) => accept(JSON.parse(event.data) as RunJob<T>));
      source.onerror = fallback;
    }
  });
}

export const listEvalReports = () => request<{ reports: EvalReport[] }>("/api/evals/reports");

export const evalReportUrl = (id: string) => `/api/evals/reports/${encodeURIComponent(id)}`;

export const getEvalReport = (id: string) => request<unknown>(evalReportUrl(id));

export const getAudit = () => request<{ events: AuditEvent[] }>("/api/audit");

export interface UploadedRepo {
  repo_path: string;
  name: string;
  file_count: number;
  skipped: number;
}

export function uploadRepo(
  folder: import("./repoUpload").FolderUpload,
  signal: AbortSignal,
  onProgress: (percent: number) => void,
): Promise<UploadedRepo> {
  signal = workspaceRequestSignal(signal) ?? signal;
  signal.throwIfAborted();
  const data = new FormData();
  data.append("manifest", JSON.stringify({ name: folder.name, paths: folder.files.map(file => file.path) }));
  for (const file of folder.files) data.append("files", file.content, "file");

  // Upload progress events are available on XMLHttpRequest.upload.
  return new Promise((resolve, reject) => {
    const req = new XMLHttpRequest();
    const abort = () => req.abort();
    req.open("POST", "/api/repo/upload");
    const accountId = currentAccountId();
    if (accountId) req.setRequestHeader("X-Workspace-Account", accountId);
    req.responseType = "json";
    req.timeout = 180_000;
    req.upload.onprogress = event => {
      if (event.lengthComputable) onProgress(Math.floor(event.loaded * 100 / event.total));
    };
    req.onload = () => {
      checkSession(accountId, req.status);
      if (signal.aborted) return reject(signal.reason);
      if (req.status >= 200 && req.status < 300 && req.response?.repo_path) {
        resolve(req.response);
        return;
      }
      const message = req.status === 413
        ? "Thư mục quá lớn. Hãy chọn thư mục con có dung lượng nhỏ hơn."
        : req.response?.error || "Không thể tải thư mục lên máy chủ (HTTP " + req.status + ").";
      reject(new ApiError(req.status, message, req.response?.code));
    };
    req.onerror = () => reject(new Error("Mất kết nối khi tải thư mục. Kiểm tra mạng và thử lại."));
    req.ontimeout = () => reject(new Error("Tải thư mục quá lâu. Hãy thử lại với thư mục nhỏ hơn."));
    req.onabort = () => reject(signal.reason);
    req.onloadend = () => signal.removeEventListener("abort", abort);
    signal.addEventListener("abort", abort, { once: true });
    req.send(data);
  });
}

export async function downloadRepo(repoPath: string) {
  const url = "/api/repo/download?" + new URLSearchParams({ repo_path: repoPath });
  const link = document.createElement("a");
  const signal = workspaceRequestSignal();
  if (!signal) {
    link.href = url;
    link.download = "";
    link.click();
    return;
  }
  const response = await workspaceFetch(url);
  if (!response.ok || !response.headers.get("Content-Type")?.startsWith("application/zip")) {
    throw new ApiError(response.status, "Không thể tải bản sao ZIP.");
  }
  const archive = await response.blob();
  signal.throwIfAborted();
  const name = /filename\*=UTF-8''([^;]+)/i.exec(response.headers.get("Content-Disposition") ?? "")?.[1];
  link.download = name ? decodeURIComponent(name).replace(/[\\/]/g, "_") : "workspace.zip";
  link.href = URL.createObjectURL(archive);
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
