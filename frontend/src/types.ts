export type BugType = string;
export type Severity = string;
export type Confidence = string;
export type IssueType = string;
export type Status =
  | "completed"
  | "needs_user"
  | "failed"
  | "waiting_for_approval"
  | "approved"
  | "rejected"
  | "edited"
  | string;

export interface Citation {
  file_path: string;
  start_line: number;
  end_line: number;
  snippet?: string | null;
  symbol?: string | null;
  raw?: string | null;
}

export interface LineRange {
  path: string;
  startLine: number;
  endLine: number;
  nonce?: number;
}

export type DecisionType = "approve" | "reject" | "edit";
export type ApprovalStatus = "pending" | "approved" | "rejected" | "edited";

export interface ApprovalRequest {
  approval_id: string;
  request_id?: string;
  run_id?: string | null;
  session_id?: string | null;
  action_type: string;
  tool_name: string;
  risk_level: string;
  reason: string;
  payload: Record<string, unknown>;
  editable_input?: Record<string, unknown>;
  command_preview?: string | null;
  diff_preview?: string | null;
  allowed_decisions?: DecisionType[];
  can_edit?: boolean;
  status: ApprovalStatus;
}

export type EvidenceItem =
  | string
  | {
      file_path?: string;
      path?: string;
      start_line?: number;
      end_line?: number;
      snippet?: string | null;
      description?: string;
    };

export interface Ticket {
  summary?: string;
  type?: IssueType;
  priority?: Severity;
  priority_reason?: string;
  route?: string;
  affected_files?: string[];
  reproduction_steps?: string[];
  evidence?: EvidenceItem[];
  acceptance_criteria?: string[];
  missing_info?: string[];
  clarification_questions?: string[];
  citations?: Citation[];
}

export interface TraceStep {
  step?: string;
  action?: string;
  selected?: string;
  tools?: string[] | string;
  attempt?: number;
  tool?: string;
  status?: string;
  error?: string;
  reason?: string;
  approval_id?: string;
  decision?: string;
  seq?: number;
  ts?: string;
  duration_ms?: number;
  [key: string]: unknown;
}

export interface PendingClarification {
  questions?: string[];
  context?: Record<string, unknown>;
}

export interface BugFixReport {
  next_steps?: string[];
  status: string;
  stop_reason?: string;
  root_cause?: string;
  diff?: string;
  files?: string[];
  evidence?: string[];
  tests?: {
    status?: string;
    outcomes?: Record<string, string>;
    failures?: string[];
    duration?: number;
  }[];
  iterations?: number;
}

export interface ReviewFinding {
  file: string;
  line: number;
  severity: string;
  rule: string;
  message: string;
  suggestion?: string | null;
}

export interface ReviewReport {
  verdict: "approve" | "request_changes";
  findings: ReviewFinding[];
}

export interface FeatureTaskSummary {
  task_id: string;
  title?: string;
  goal?: string;
  status: "running" | "completed" | "failed" | "blocked" | "needs_user" | string;
  detail?: string;
  repo_path?: string;
  files_changed?: string[];
  diff?: string;
  steps_done?: number;
  steps_total?: number;
  applied?: boolean;
  reverted?: boolean;
  backup_id?: string | null;
}

export interface IssueResult {
  status: Status;
  repo_path?: string;
  message?: string;
  ticket?: Ticket | null;
  warnings?: string[];
  trace?: TraceStep[];
  run_id?: string;
  approval_requests?: ApprovalRequest[];
  citations?: Citation[];
  evidence?: EvidenceItem[];
  bugfix_report?: BugFixReport | null;
  feature_task?: FeatureTaskSummary | null;
  specialist_report?: Record<string, unknown> | null;
  review_report?: ReviewReport;
  review_diff?: string;
  applied?: boolean;
  backup_id?: string;
  rollback_dismissed?: boolean;
}

export interface Outcome {
  status?: Status;
  message?: string;
  ticket?: Ticket | null;
  result?: IssueResult | null;
  approval_requests?: ApprovalRequest[];
  citations?: Citation[];
}

export interface LLMInfo {
  provider: string;
  model: string;
  is_offline: boolean;
}

export interface HealthResponse {
  status: string;
}

export interface AppInfo {
  llm: LLMInfo;
  agent_root?: string;
  default_repo_path?: string;
  rag?: { embedder: string; model: string | null; device: string };
}

export type InfoResponse = AppInfo;

export interface SessionSummary {
  id: string;
  title: string;
  repo_path?: string | null;
  updated_at: string;
  message_count: number;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  created_at: string;
  route?: string;
  result?: IssueResult | null;
  outcome?: Outcome | null;
  citations?: Citation[];
  approval_requests?: ApprovalRequest[];
  grounded?: boolean;
  insufficient_evidence?: boolean;
  issue_followup?: {
    agent: string;
    decision: "pending" | "approved" | "skipped";
  };
}

export interface IssueAction {
  message_id: string;
  decision: "approve" | "skip";
}

export interface SessionDetail {
  id: string;
  title: string;
  repo_path: string | null;
  created_at: string;
  updated_at: string;
  messages: ChatMessage[];
  archived_messages?: ChatMessage[];
  pending_approvals?: ApprovalRequest[];
  pending_clarification?: PendingClarification | null;
  orchestrator_context?: OrchestratorContext;
}

export interface ContextMessage {
  role: string;
  content: string;
}

export interface OrchestratorContext {
  repo_path: string | null;
  messages: ContextMessage[];
  execution_messages: ContextMessage[];
  estimated_tokens: number;
  context_window: number;
  compaction_budget: number;
  is_processing: boolean;
}

export type Session = SessionDetail;

export interface SendMessageResponse {
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  session: SessionSummary & { pending_approvals?: ApprovalRequest[] };
  pending_approvals?: ApprovalRequest[];
  approval_requests?: ApprovalRequest[];
}

export interface ApprovalRespondResponse {
  approval: ApprovalRequest;
  result: IssueResult;
  trace: TraceStep[];
  session?: Session | null;
  assistant_message?: ChatMessage | null;
}

export interface RagQueryResponse {
  run_id?: string;
  query: string;
  repo_path?: string | null;
  answer: string;
  citations: Citation[];
  invalid_citations?: Citation[];
  grounded: boolean;
  insufficient_evidence: boolean;
  trace: TraceStep[];
}

export interface RunJob<T = unknown> { run_id: string; status: "running" | "completed" | "failed" | "interrupted"; result?: T; error?: string }

export interface FileNode {
  name: string;
  path: string;
  type: "file" | "directory";
  size?: number;
  children?: FileNode[];
}

export interface RepoTreeResponse {
  repo_path: string;
  root_name: string;
  tree: FileNode[];
}

export interface RepoFileResponse {
  edit_version?: string | null;
  repo_path: string;
  path: string;
  name: string;
  content: string;
  size: number;
  lines: number;
  language: string;
}

export interface BrowseRepoResponse {
  path: string | null;
  name?: string | null;
  canceled?: boolean;
  error?: string;
}

export interface ResolveRepoResponse {
  path: string | null;
  name?: string | null;
  exists: boolean;
}

export interface OpenFileTab {
  edit_version?: string | null;
  path: string;
  name: string;
  language: string;
  content?: string;
  size?: number;
  lines?: number;
  loading?: boolean;
  error?: string | null;
}

export interface MemoryEntry {
  key: string;
  value: string;
  source_run_id: string;
  created_at: string;
}

export interface MemoryResponse {
  repo_path: string;
  entries: MemoryEntry[];
}
export interface FeatureTaskReport {
  task_id: string;
  status: "running" | "completed" | "failed" | "blocked" | "needs_user";
  detail: string;
  repo_path?: string;
  files_changed?: string[];
  applied_backup_id?: string | null;
  plan: {
    goal: string;
    constraints: string[];
    acceptance_criteria: string[];
    conventions: Record<string, string>;
    steps: {
      id: string;
      title: string;
      files: string[];
      status: "todo" | "doing" | "done" | "failed";
      result: string;
    }[];
  } | null;
  diff: string;
  next_steps: string[];
}

export interface EvalSuite {
  suite: string;
  status: "passed" | "failed" | "blocked";
  total: number;
  passed: number;
  failed: number;
  blocked: number;
  metrics: Record<string, number | null>;
}

export interface EvalReport {
  id: string;
  run_id: string;
  created_at?: string;
  mode?: string;
  embedder?: string;
  llm_model?: string | null;
  note?: string;
  suites: EvalSuite[];
}

export interface AuditEvent {
  event_id: string;
  timestamp: string;
  run_id: string;
  action_type: string;
  user_decision: string;
  executed_status: string;
  approver?: string | null;
}
