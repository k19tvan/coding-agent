import type {
  AppInfo,
  ApprovalRequest,
  ApprovalRespondResponse,
  DecisionType,
  RagQueryResponse,
  RepoFileResponse,
  RepoTreeResponse,
  SendMessageResponse,
  SessionDetail,
  SessionSummary,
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

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  let data: unknown = null;
  try {
    data = await res.json();
  } catch {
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

export const listSessions = () => request<{ sessions: SessionSummary[] }>("/api/sessions");

export const createSession = () => request<SessionDetail>("/api/sessions", jsonRequest("POST", {}));

export const getSession = (id: string) => request<SessionDetail>(sessionUrl(id));

export const deleteSession = (id: string) => request<{ ok: boolean }>(sessionUrl(id), { method: "DELETE" });

export const sendMessage = (id: string, content: string, repoPath: string) =>
  request<SendMessageResponse>(
    `${sessionUrl(id)}/messages`,
    jsonRequest("POST", repoPath.trim() ? { content, repo_path: repoPath.trim() } : { content }),
  );

export const getRepoTree = (repoPath?: string) => {
  const query = repoPath && repoPath.trim() ? `?repo_path=${encodeURIComponent(repoPath.trim())}` : "";
  return request<RepoTreeResponse>(`/api/repo/tree${query}`);
};

export const getRepoFile = (path: string, repoPath?: string) => {
  const params = new URLSearchParams({ path });
  if (repoPath && repoPath.trim()) {
    params.set("repo_path", repoPath.trim());
  }
  return request<RepoFileResponse>(`/api/repo/file?${params.toString()}`);
};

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

export const queryRag = (body: {
  query: string;
  repo_path?: string | null;
  session_id?: string;
  top_k?: number;
}): Promise<RagQueryResponse> =>
  request<RagQueryResponse>("/api/rag/query", jsonRequest("POST", body));
