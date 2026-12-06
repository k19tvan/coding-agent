import { useEffect, useMemo, useState, type ReactElement } from "react";
import type { IssueResult, TraceStep } from "../types";

type StepTone = "ok" | "error" | "warn" | "info";

export interface DisplayStep {
  key: string;
  kind: string; // e.g. SKILL, READ, SEARCH, LIST, CMD, TEST, PATCH, RAG, LLM, ROUTE, CHECK
  tool?: string;
  filePath?: string;
  inputs?: string[];
  outputs?: Record<string, number>;
  icon: IconName;
  title: string;
  detail?: string;
  tone: StepTone;
  durationMs?: number;
  ts?: string;
  raw: TraceStep[];
}

type IconName =
  | "route"
  | "search"
  | "file"
  | "folder"
  | "tool"
  | "terminal"
  | "spark"
  | "check"
  | "shield"
  | "retry"
  | "alert"
  | "db"
  | "skill"
  | "dot";

const COLLAPSE_THRESHOLD = 10;
const HEAD_COUNT = 4;
const TAIL_COUNT = 4;

const ORCHESTRATOR_ROUTES = new Set(["issue_agent", "conversation_agent", "rag_qa"]);

const ROUTE_NAMES: Record<string, string> = {
  issue_agent: "issue_agent",
  conversation_agent: "conversation_agent",
  rag_qa: "rag_qa",
  ask_user: "ask_user",
  fix: "fix",
  implement: "implement",
  refactor: "refactor",
  docs: "docs",
};

const TOOL_META: Record<string, { kind: string; title: string; icon: IconName }> = {
  read_file: { kind: "READ", title: "read_file", icon: "file" },
  search_code: { kind: "SEARCH", title: "search_code", icon: "search" },
  list_files: { kind: "LIST", title: "list_files", icon: "folder" },
  run_command: { kind: "CMD", title: "run_command", icon: "terminal" },
  run_tests: { kind: "TEST", title: "run_tests", icon: "terminal" },
  apply_patch: { kind: "PATCH", title: "apply_patch", icon: "tool" },
  git_diff: { kind: "GIT", title: "git_diff", icon: "tool" },
  git_status: { kind: "GIT", title: "git_status", icon: "tool" },
};

const str = (v: unknown): string | undefined =>
  typeof v === "string" && v.trim() ? v.trim() : typeof v === "number" ? String(v) : undefined;
const num = (v: unknown): number | undefined => (typeof v === "number" && Number.isFinite(v) ? v : undefined);
const plural = (n: number, word: string, many = `${word}s`) => `${n} ${n === 1 ? word : many}`;
const humanize = (name: string) => name.replace(/[_-]+/g, " ").trim();
const truncate = (s: string, max = 90) => (s.length > max ? `${s.slice(0, max - 1)}…` : s);

export function formatDuration(ms: number): string {
  if (ms < 1000) return `${Math.max(Math.round(ms), 1)}ms`;
  const s = ms / 1000;
  if (s < 60) return `${s < 10 ? s.toFixed(1) : Math.round(s)}s`;
  const m = Math.floor(s / 60);
  return `${m}m ${Math.round(s % 60)}s`;
}

function extractFilePath(input: unknown): string | undefined {
  if (!input || typeof input !== "object") return undefined;
  const obj = input as Record<string, unknown>;
  return str(obj.file_path) ?? str(obj.path);
}

function describeToolInput(input: unknown): string | undefined {
  if (!input || typeof input !== "object") return str(input);
  const obj = input as Record<string, unknown>;
  const cmd = str(obj.command) ?? str(obj.cmd);
  if (cmd) return truncate(`$ ${cmd}`, 80);
  const value =
    str(obj.file_path) ??
    str(obj.path) ??
    str(obj.pattern) ??
    str(obj.query) ??
    str(obj.directory) ??
    str(obj.value);
  return value ? truncate(value, 80) : undefined;
}

function toolOutputCounts(output: unknown): Record<string, number> {
  if (!output || typeof output !== "object") return {};
  const o = output as Record<string, unknown>;
  const counts: Record<string, number> = {};
  if (num(o.match_count) !== undefined) counts.match = o.match_count as number;
  if (num(o.file_count) !== undefined) counts.file = o.file_count as number;
  if (num(o.line_count) !== undefined) counts.line = o.line_count as number;
  return counts;
}

function formatCounts(counts: Record<string, number>): string | undefined {
  const parts: string[] = [];
  if (counts.match !== undefined) parts.push(plural(counts.match, "match", "matches"));
  if (counts.file !== undefined) parts.push(plural(counts.file, "file"));
  if (counts.line !== undefined) parts.push(plural(counts.line, "line"));
  return parts.length ? parts.join(", ") : undefined;
}

function toolDetail(step: DisplayStep): string | undefined {
  const inputs = step.inputs ?? [];
  const input = inputs.length > 1 ? truncate(inputs.join(", "), 80) : inputs[0];
  const outcome = formatCounts(step.outputs ?? {});
  if (input && outcome) return `${input} → ${outcome}`;
  return input ?? outcome;
}

/**
 * Converts raw backend trace into compact AGY CLI-style execution steps,
 * preserving skills, commands, and individual tool calls (read_file, search_code, etc.).
 */
export function buildDisplaySteps(trace: TraceStep[]): DisplayStep[] {
  const out: DisplayStep[] = [];
  const pendingTools = new Map<string, DisplayStep>();
  let pendingSkill: DisplayStep | null = null;
  let pendingLlm: DisplayStep | null = null;

  trace.forEach((step, i) => {
    const name = step.step ?? step.action ?? "step";
    const key = `${name}-${step.seq ?? i}`;
    const duration = num(step.duration_ms);
    const ts = str(step.ts);

    const push = (s: Omit<DisplayStep, "key" | "raw"> & { raw?: TraceStep[] }) => {
      const entry: DisplayStep = { key, ts, raw: [step], ...s };
      out.push(entry);
      return entry;
    };

    switch (name) {
      case "request_received":
      case "run_summary":
      case "llm_call":
        return; // hidden from timeline (tokens/cost shown in the summary line)

      case "route": {
        const selected = str(step.selected) ?? "";
        const label = ROUTE_NAMES[selected] ?? selected ?? "agent";
        push({
          kind: "ROUTE",
          icon: "route",
          title: ORCHESTRATOR_ROUTES.has(selected) ? `route → ${label}` : `next → ${label}`,
          detail: str(step.reason) ? truncate(str(step.reason)!, 100) : step.fallback ? "fallback" : undefined,
          tone: "info",
        });
        return;
      }

      case "skill_start": {
        const skillName = str(step.skill) ?? "context_skill";
        pendingSkill = push({
          kind: "SKILL",
          icon: "skill",
          title: skillName,
          tone: "info",
        });
        return;
      }

      case "skill_end": {
        const files = num(step.files_found);
        const sources = num(step.source_count);
        const parts = [
          files !== undefined && plural(files, "file"),
          sources !== undefined && plural(sources, "source"),
        ].filter(Boolean);
        const detail = parts.join(" · ") || undefined;
        if (pendingSkill) {
          pendingSkill.raw.push(step);
          pendingSkill.tone = "ok";
          pendingSkill.detail = detail;
          pendingSkill.durationMs = duration ?? pendingSkill.durationMs;
          pendingSkill = null;
        } else {
          push({
            kind: "SKILL",
            icon: "skill",
            title: str(step.skill) ?? "gather_context",
            detail,
            tone: "ok",
            durationMs: duration,
          });
        }
        return;
      }

      case "skill_error": {
        if (pendingSkill) {
          pendingSkill.raw.push(step);
          pendingSkill.tone = "error";
          pendingSkill.detail = str(step.error);
          pendingSkill.durationMs = duration;
          pendingSkill = null;
        } else {
          push({
            kind: "SKILL",
            icon: "alert",
            title: str(step.skill) ?? "skill_error",
            detail: str(step.error),
            tone: "error",
            durationMs: duration,
          });
        }
        return;
      }

      case "tool_call": {
        const tool = str(step.tool) ?? "tool";
        const meta = TOOL_META[tool];
        const input = describeToolInput(step.input);
        const filePath = tool === "read_file" ? extractFilePath(step.input) : undefined;
        const entry = push({
          kind: meta?.kind ?? "TOOL",
          icon: meta?.icon ?? "tool",
          title: meta?.title ?? tool,
          filePath,
          tone: "info",
        });
        entry.tool = tool;
        entry.inputs = input ? [input] : [];
        entry.outputs = {};
        entry.detail = toolDetail(entry);
        pendingTools.set(tool, entry);
        return;
      }

      case "tool_result":
      case "tool_error": {
        const tool = str(step.tool) ?? "tool";
        const meta = TOOL_META[tool];
        const failed = name === "tool_error" || step.success === false;
        const target = pendingTools.get(tool);
        pendingTools.delete(tool);
        if (target) {
          target.raw.push(step);
          if (duration !== undefined) target.durationMs = (target.durationMs ?? 0) + duration;
          target.tone = failed ? "error" : "ok";
          if (failed) {
            target.detail = str(step.error);
          } else {
            const counts = toolOutputCounts(step.output);
            const merged = { ...(target.outputs ?? {}) };
            for (const [k, v] of Object.entries(counts)) merged[k] = (merged[k] ?? 0) + v;
            target.outputs = merged;
            target.detail = toolDetail(target);
          }
        } else {
          const detail = failed ? str(step.error) : formatCounts(toolOutputCounts(step.output));
          push({
            kind: meta?.kind ?? "TOOL",
            icon: meta?.icon ?? "tool",
            title: meta?.title ?? tool,
            tool,
            detail,
            tone: failed ? "error" : "ok",
            durationMs: duration,
          });
        }
        return;
      }

      case "llm_request": {
        const attempt = num(step.attempt) ?? 1;
        pendingLlm = push({
          kind: "LLM",
          icon: "spark",
          title: attempt > 1 ? `llm.generate (retry #${attempt})` : "llm.generate",
          detail: [str(step.provider), str(step.model)].filter(Boolean).join(" / ") || undefined,
          tone: "info",
        });
        return;
      }

      case "llm_response": {
        if (pendingLlm) {
          pendingLlm.raw.push(step);
          pendingLlm.tone = "ok";
          pendingLlm.durationMs = duration;
          pendingLlm = null;
        } else {
          push({ kind: "LLM", icon: "spark", title: "llm.generate", tone: "ok", durationMs: duration });
        }
        return;
      }

      case "llm_error":
      case "rag_llm_error": {
        if (pendingLlm) {
          pendingLlm.raw.push(step);
          pendingLlm.tone = "error";
          pendingLlm.detail = str(step.error);
          pendingLlm.durationMs = duration;
          pendingLlm = null;
        } else {
          push({ kind: "LLM", icon: "alert", title: "llm.error", detail: str(step.error), tone: "error", durationMs: duration });
        }
        return;
      }

      case "validation": {
        const errors = Array.isArray(step.errors) ? step.errors.length : 0;
        push({
          kind: "CHECK",
          icon: "shield",
          title: step.valid === false ? `validate (${plural(errors, "issue")})` : "validate_ticket",
          detail: step.valid === false ? str((step.errors as unknown[] | undefined)?.[0]) : "schema ok",
          tone: step.valid === false ? "warn" : "ok",
        });
        return;
      }

      case "retry":
        push({
          kind: "RETRY",
          icon: "retry",
          title: `retry #${str(step.next_attempt) ?? "?"}`,
          detail: str(step.reason),
          tone: "warn",
        });
        return;

      case "retry_exhausted":
        push({
          kind: "ERR",
          icon: "alert",
          title: "retry_exhausted",
          detail: str((step.errors as unknown[] | undefined)?.[0]),
          tone: "error",
        });
        return;

      case "affected_files_filtered": {
        const removed = Array.isArray(step.removed) ? (step.removed as string[]) : [];
        if (!removed.length) return;
        push({
          kind: "GUARD",
          icon: "file",
          title: `path_guard (-${removed.length})`,
          detail: truncate(removed.join(", ")),
          tone: "warn",
        });
        return;
      }

      case "rag_qa_start":
        return;

      case "rag_index_stats": {
        const indexed = num(step.indexed_files);
        const total = num(step.total_files);
        const chunks = num(step.total_chunks);
        const parts = [
          total !== undefined && `${plural(total, "file")}`,
          chunks !== undefined && `${plural(chunks, "chunk")}`,
          indexed ? `${indexed} re-indexed` : undefined,
        ].filter(Boolean);
        push({
          kind: "INDEX",
          icon: "db",
          title: "rag.index",
          detail: parts.join(" · ") || undefined,
          tone: "ok",
        });
        return;
      }

      case "rag_retrieval": {
        const count = num(step.retrieved_count) ?? 0;
        push({
          kind: "RAG",
          icon: "search",
          title: `rag.retrieve (${count})`,
          detail: str(step.query) ? `"${truncate(str(step.query)!, 70)}"` : undefined,
          tone: count ? "ok" : "warn",
        });
        return;
      }

      case "rag_qa_finish": {
        const cited = Array.isArray(step.cited_files) ? step.cited_files.length : 0;
        push({
          kind: "RAG",
          icon: "check",
          title: "rag.compose",
          detail: cited ? `${plural(cited, "citation")}` : "no citations",
          tone: "ok",
        });
        return;
      }

      case "rag_qa_error":
      case "unexpected_error":
      case "repo_memory_error":
        push({
          kind: "ERR",
          icon: "alert",
          title: name,
          detail: str(step.error) ?? str(step.error_type),
          tone: "error",
        });
        return;

      case "missing_repo_path":
        push({ kind: "WARN", icon: "folder", title: "missing_repo_path", tone: "warn" });
        return;

      case "context_compacted":
        push({ kind: "MEM", icon: "dot", title: "context_compacted", tone: "info" });
        return;

      case "conversation_reply":
        push({ kind: "LLM", icon: "spark", title: "conversation_reply", tone: "ok", durationMs: duration });
        return;

      case "finish": {
        const status = str(step.status);
        if (status === "failed") push({ kind: "ERR", icon: "alert", title: "finish: failed", tone: "error" });
        else if (status === "needs_user") push({ kind: "WAIT", icon: "dot", title: "finish: needs_user", tone: "warn" });
        return;
      }

      default: {
        const decision = str(step.decision);
        const failed = Boolean(step.error) || step.status === "failed";
        push({
          kind: step.approval_id ? "HITL" : failed ? "ERR" : "STEP",
          icon: step.approval_id ? "shield" : failed ? "alert" : "dot",
          title: decision ? `approval:${decision}` : humanize(name),
          detail: str(step.error) ?? str(step.reason) ?? str(step.tool) ?? str(step.selected),
          tone: failed ? "error" : "info",
          durationMs: duration,
        });
      }
    }
  });

  return out;
}

export function totalDuration(trace: TraceStep[]): number | undefined {
  const times = trace.map((s) => (typeof s.ts === "string" ? Date.parse(s.ts) : NaN)).filter((t) => !Number.isNaN(t));
  if (times.length >= 2) {
    const span = Math.max(...times) - Math.min(...times);
    if (span > 0) return span;
  }
  const sum = trace.reduce((acc, s) => acc + (num(s.duration_ms) ?? 0), 0);
  return sum > 0 ? sum : undefined;
}

export function StepIcon({ name }: { name: IconName }) {
  const common = { fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  const paths: Record<IconName, ReactElement> = {
    route: <path d="M6 3v12M18 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM18 9a9 9 0 0 1-9 9" {...common} />,
    search: <path d="M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.3-4.3" {...common} />,
    file: <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6" {...common} />,
    folder: <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" {...common} />,
    tool: <path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.4-.6-.6-2.4z" {...common} />,
    terminal: <path d="M4 17l6-6-6-6M12 19h8" {...common} />,
    skill: <path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z" {...common} />,
    spark: <path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z" {...common} />,
    check: <path d="M20 6L9 17l-5-5" {...common} />,
    shield: <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" {...common} />,
    retry: <path d="M3 12a9 9 0 0 1 15-6.7L21 8M21 3v5h-5M21 12a9 9 0 0 1-15 6.7L3 16M3 21v-5h5" {...common} />,
    alert: <path d="M12 9v4M12 17h.01M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" {...common} />,
    db: <path d="M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" {...common} />,
    dot: <circle cx="12" cy="12" r="3" {...common} />,
  };
  return (
    <svg viewBox="0 0 24 24" width="12" height="12" aria-hidden="true">
      {paths[name]}
    </svg>
  );
}

function StepRow({
  step,
  onOpenFile,
  onInspect,
}: {
  step: DisplayStep;
  onOpenFile?: (path: string) => void;
  onInspect?: (step: DisplayStep) => void;
}) {
  const [open, setOpen] = useState(false);

  return (
    <li className={`agy-step tone-${step.tone}`}>
      <div className="agy-step-line">
        <span className={`agy-step-icon tone-${step.tone}`}>
          <StepIcon name={step.icon} />
        </span>

        <button
          type="button"
          className="agy-step-head"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
        >
          <span className={`agy-kind-badge kind-${step.kind.toLowerCase()}`}>{step.kind}</span>
          <span className="agy-step-title">{step.title}</span>
          {step.detail && (
            <span className="agy-step-detail" title={step.detail}>
              {step.detail}
            </span>
          )}
          <span className="agy-step-right">
            {step.durationMs !== undefined && (
              <span className="agy-step-time">{formatDuration(step.durationMs)}</span>
            )}
            <svg className={`agy-step-chevron ${open ? "open" : ""}`} viewBox="0 0 24 24" width="12" height="12" aria-hidden="true">
              <path d="M9 6l6 6-6 6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </span>
        </button>

        {step.filePath && onOpenFile && (
          <button
            type="button"
            className="agy-open-file-btn"
            onClick={(e) => {
              e.stopPropagation();
              onOpenFile(step.filePath!);
            }}
            title={`Open ${step.filePath} in Code Workspace`}
          >
            Open
          </button>
        )}

        {onInspect && (
          <button
            type="button"
            className="agy-open-file-btn agy-inspect-step-btn"
            onClick={(e) => {
              e.stopPropagation();
              onInspect(step);
            }}
            title="Mở bước này trong Session Log Inspector"
          >
            Session
          </button>
        )}
      </div>

      {open && (
        <pre className="agy-step-raw">
          <code>{JSON.stringify(step.raw.length === 1 ? step.raw[0] : step.raw, null, 2)}</code>
        </pre>
      )}
    </li>
  );
}

function runUsage(trace: TraceStep[]): { tokens: number; cost: number } | null {
  const summary = [...trace].reverse().find((s) => s.step === "run_summary");
  const tokens = summary?.tokens as { total?: number } | undefined;
  if (!summary || !tokens?.total) return null;
  return { tokens: tokens.total, cost: num(summary.cost_usd) ?? 0 };
}

export interface InspectedLogEntry {
  uid: string;
  prompt: string;
  createdAt?: string;
  step: DisplayStep;
  turnSteps: DisplayStep[];
  turnResult?: IssueResult;
  filterMode?: "all" | "tools" | "skills";
}

export function AgentTrace({
  trace,
  failed = false,
  onOpenFile,
  onInspectStep,
}: {
  trace: TraceStep[];
  failed?: boolean;
  onOpenFile?: (path: string) => void;
  onInspectStep?: (step: DisplayStep, allSteps: DisplayStep[]) => void;
}) {
  const steps = useMemo(() => buildDisplaySteps(trace), [trace]);
  const duration = useMemo(() => totalDuration(trace), [trace]);
  const errorCount = steps.filter((s) => s.tone === "error").length;
  const [expanded, setExpanded] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const [viewMode, setViewMode] = useState<"cli" | "tree">("cli");
  const cliLines = useMemo(() => buildLiveLines(trace).lines, [trace]);

  const summaryChips = useMemo(() => {
    const chips: string[] = [];
    const seen = new Set<string>();
    for (const s of steps) {
      if (s.kind === "SKILL" || s.tool) {
        const label = s.kind === "SKILL" ? `skill:${s.title}` : s.title;
        if (!seen.has(label)) {
          seen.add(label);
          chips.push(label);
        }
      }
      if (chips.length >= 4) break;
    }
    return chips;
  }, [steps]);

  if (steps.length === 0) return null;

  const usage = runUsage(trace);
  const toolCount = trace.filter((r) => r.step === "tool_call").length;
  const collapsible = !showAll && steps.length > COLLAPSE_THRESHOLD;
  const hidden = collapsible ? steps.length - HEAD_COUNT - TAIL_COUNT : 0;
  const visible = collapsible ? [...steps.slice(0, HEAD_COUNT), ...steps.slice(-TAIL_COUNT)] : steps;

  return (
    <div className={`agent-trace agy-trace ${expanded ? "expanded" : ""} ${failed || errorCount > 0 ? "has-error" : ""}`}>
      <button
        type="button"
        className="agent-trace-toggle agy-trace-toggle"
        onClick={() => setExpanded((v) => !v)}
        aria-expanded={expanded}
      >
        <span className={`agy-status-dot ${failed || errorCount > 0 ? "err" : "ok"}`} />
        <span className="agy-trace-summary-label">
          {plural(steps.length, "step")}
          {toolCount > 0 ? ` (${plural(toolCount, "tool")})` : ""}
          {usage ? ` · ${usage.tokens.toLocaleString()} tokens · $${usage.cost.toFixed(usage.cost < 0.01 ? 4 : 2)}` : ""}
        </span>
        {summaryChips.length > 0 && (
          <span className="agy-trace-chips">
            {summaryChips.map((c) => (
              <code key={c} className="agy-mini-chip">
                {c}
              </code>
            ))}
          </span>
        )}
        <span className="agy-trace-meta-right">
          {onInspectStep && steps.length > 0 && (
            <span
              role="button"
              tabIndex={0}
              className="agy-open-session-pill"
              onClick={(e) => {
                e.stopPropagation();
                onInspectStep(steps[0], steps);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  e.stopPropagation();
                  onInspectStep(steps[0], steps);
                }
              }}
              title="Mở toàn bộ luồng này trong Session Log Inspector"
            >
              Xem trong Session →
            </span>
          )}
          {errorCount > 0 && <span className="agent-trace-err">{plural(errorCount, "error")}</span>}
          {duration !== undefined && <span className="agy-total-time">{formatDuration(duration)}</span>}
          <svg className="agent-trace-chevron" viewBox="0 0 24 24" width="13" height="13" aria-hidden="true">
            <path d="M9 6l6 6-6 6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </span>
      </button>

      {expanded && (
        <div className="cc-trace-body">
          <div className="cc-trace-toolbar">
            <div className="cc-trace-tabs" role="tablist" aria-label="Trace view mode">
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === "cli"}
                className={`cc-trace-tab ${viewMode === "cli" ? "is-active" : ""}`}
                onClick={() => setViewMode("cli")}
              >
                CLI Stream
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === "tree"}
                className={`cc-trace-tab ${viewMode === "tree" ? "is-active" : ""}`}
                onClick={() => setViewMode("tree")}
              >
                Step Tree
              </button>
            </div>
          </div>

          {viewMode === "cli" ? (
            <div className="cc-live-stream cc-live-stream-done">
              <div className="cc-live-lines">
                {cliLines.map((line) => {
                  const dotClass =
                    line.status === "error"
                      ? "is-err"
                      : line.status === "thought"
                        ? "is-thought"
                        : "is-ok";
                  const dotGlyph = line.status === "thought" ? "○" : "●";
                  return (
                    <div key={line.id} className="cc-live-row is-done">
                      <span className={`cc-live-dot ${dotClass}`} aria-hidden="true">
                        {dotGlyph}
                      </span>
                      <span className="cc-live-text">
                        <strong className={`cc-live-verb ${line.status === "error" ? "is-err" : ""}`}>
                          {line.verb}
                        </strong>{" "}
                        <span className="cc-live-detail">({line.cmd})</span>
                        {line.meta && <span className="cc-live-timer">→ {line.meta}</span>}
                      </span>
                    </div>
                  );
                })}
                <div className="cc-live-tip">
                  <span className="cc-live-tree" aria-hidden="true">└</span>
                  <span>
                    Hoàn tất {plural(cliLines.length, "bước")}
                    {duration !== undefined ? ` trong ${formatDuration(duration)}` : ""} · Bấm <strong>Xem trong Session →</strong> để mở sơ đồ chi tiết.
                  </span>
                </div>
              </div>
            </div>
          ) : (
            <ol className="agy-trace-list">
              {visible.map((s, idx) => (
                <StepFragment
                  key={s.key}
                  step={s}
                  showGap={collapsible && idx === HEAD_COUNT - 1}
                  hidden={hidden}
                  onShowAll={() => setShowAll(true)}
                  onOpenFile={onOpenFile}
                  onInspect={onInspectStep ? (target) => onInspectStep(target, steps) : undefined}
                />
              ))}
            </ol>
          )}
        </div>
      )}
    </div>
  );
}

function StepFragment({
  step,
  showGap,
  hidden,
  onShowAll,
  onOpenFile,
  onInspect,
}: {
  step: DisplayStep;
  showGap: boolean;
  hidden: number;
  onShowAll: () => void;
  onOpenFile?: (path: string) => void;
  onInspect?: (step: DisplayStep) => void;
}) {
  return (
    <>
      <StepRow step={step} onOpenFile={onOpenFile} onInspect={onInspect} />
      {showGap && (
        <li className="agy-step agy-step-gap">
          <button type="button" className="trace-show-more" onClick={onShowAll}>
            ··· Show {hidden} more {hidden === 1 ? "step" : "steps"}
          </button>
        </li>
      )}
    </>
  );
}

const BRAILLE_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"];

const PHASES: Record<
  "triage" | "rag",
  { verb: string; doneVerb: string; skill: string; cmd: string; label: string; kind: "thought" | "tool" }[]
> = {
  triage: [
    {
      verb: "Thinking",
      doneVerb: "Thought",
      skill: "router",
      cmd: "Parsing user intent & routing message",
      label: "Analyzing request...",
      kind: "thought",
    },
    {
      verb: "Exploring",
      doneVerb: "Explored",
      skill: "gather_context",
      cmd: "list_files · search_code · read_file",
      label: "Running gather_context...",
      kind: "tool",
    },
    {
      verb: "Reading",
      doneVerb: "Read",
      skill: "read_file",
      cmd: "Inspecting target repository files",
      label: "Reading source context...",
      kind: "tool",
    },
    {
      verb: "Drafting",
      doneVerb: "Drafted",
      skill: "llm.generate",
      cmd: "OpenAICompatibleClient.complete(messages)",
      label: "Generating structured analysis...",
      kind: "tool",
    },
    {
      verb: "Validating",
      doneVerb: "Validated",
      skill: "validate_ticket",
      cmd: "validate_ticket(ticket, repo_path)",
      label: "Verifying schema & paths...",
      kind: "tool",
    },
  ],
  rag: [
    {
      verb: "Thinking",
      doneVerb: "Thought",
      skill: "rag.query",
      cmd: "parse_query(question)",
      label: "Parsing codebase question...",
      kind: "thought",
    },
    {
      verb: "Indexing",
      doneVerb: "Indexed",
      skill: "rag.index",
      cmd: "IncrementalIndexer.sync(repo_path)",
      label: "Checking repository index...",
      kind: "tool",
    },
    {
      verb: "Searching",
      doneVerb: "Searched",
      skill: "rag.retrieve",
      cmd: "HybridRetriever.search(query, top_k)",
      label: "Retrieving grounded snippets...",
      kind: "tool",
    },
    {
      verb: "Composing",
      doneVerb: "Composed",
      skill: "rag.compose",
      cmd: "QAAgent.answer(chunks)",
      label: "Composing cited answer...",
      kind: "tool",
    },
  ],
};

type LiveLine = {
  id: string;
  status: "done" | "error" | "running" | "thought";
  verb: string;
  cmd: string;
  meta?: string;
};

function formatToolCallArgs(input: unknown): string {
  if (!input || typeof input !== "object") return "";
  const entries = Object.entries(input as Record<string, unknown>).filter(([, v]) => v !== undefined);
  return entries
    .map(([k, v]) => {
      const val = typeof v === "string" ? JSON.stringify(v) : JSON.stringify(v);
      const compact = val && val.length > 48 ? `${val.slice(0, 45)}…` : val;
      return `${k}=${compact}`;
    })
    .join(", ");
}

function summarizeLiveResult(ev: TraceStep): string | undefined {
  const out = (ev.output ?? {}) as Record<string, unknown>;
  const parts: string[] = [];
  if (typeof out.count === "number") {
    parts.push(`${out.count} ${ev.tool === "search_code" ? "matches" : "files"}`);
  } else if (typeof out.total_lines === "number") {
    parts.push(`${out.total_lines} lines`);
  }
  if (typeof ev.duration_ms === "number") {
    parts.push(`${ev.duration_ms}ms`);
  }
  return parts.length > 0 ? parts.join(" · ") : undefined;
}

function buildLiveLines(events: TraceStep[]): { lines: LiveLine[]; activeLabel: string; activeSkill: string } {
  const lines: LiveLine[] = [];
  const openToolIdx = new Map<string, number>();
  let activeSkill = "orchestrator";
  let activeLabel = "Waiting for model / next step...";

  for (let i = 0; i < events.length; i++) {
    const ev = events[i];
    const step = ev.step;
    if (step === "route") {
      const selected = String(ev.selected ?? "agent");
      lines.push({
        id: `route-${ev.seq ?? i}`,
        status: "thought",
        verb: "Routed",
        cmd: `route_message → ${selected}`,
      });
      activeSkill = selected;
      activeLabel = `Dispatching to ${selected}...`;
    } else if (step === "skill_call") {
      const skill = String(ev.skill ?? "skill");
      activeSkill = skill;
      lines.push({
        id: `skill-${ev.seq ?? i}`,
        status: "running",
        verb: "Running skill",
        cmd: `${skill}(${formatToolCallArgs(ev.input)})`,
      });
      activeLabel = `Executing skill ${skill}...`;
    } else if (step === "skill_result") {
      const skill = String(ev.skill ?? "skill");
      for (let j = lines.length - 1; j >= 0; j--) {
        if (lines[j].status === "running" && lines[j].verb === "Running skill" && lines[j].cmd.startsWith(`${skill}(`)) {
          lines[j] = {
            ...lines[j],
            status: ev.error ? "error" : "done",
            verb: ev.error ? "Skill failed" : "Completed skill",
            meta: typeof ev.duration_ms === "number" ? `${ev.duration_ms}ms` : undefined,
          };
          break;
        }
      }
    } else if (step === "tool_call") {
      const tool = String(ev.tool ?? "tool");
      const args = formatToolCallArgs(ev.input);
      const verb =
        tool === "list_files"
          ? "Exploring"
          : tool === "search_code"
            ? "Searching"
            : tool === "read_file"
              ? "Reading"
              : "Running";
      const idx = lines.length;
      lines.push({
        id: `tool-${ev.seq ?? i}`,
        status: "running",
        verb,
        cmd: `${tool}(${args})`,
      });
      openToolIdx.set(tool, idx);
      activeLabel = `Running ${tool}...`;
    } else if (step === "tool_result" || step === "tool_error") {
      const tool = String(ev.tool ?? "tool");
      const isErr = step === "tool_error" || ev.success === false || Boolean(ev.error);
      const idx = openToolIdx.get(tool);
      const doneVerb =
        isErr
          ? "Failed"
          : tool === "list_files"
            ? "Explored"
            : tool === "search_code"
              ? "Searched"
              : tool === "read_file"
                ? "Read"
                : "Ran";
      const meta = isErr ? String(ev.error || "failed") : summarizeLiveResult(ev);
      if (idx !== undefined && lines[idx]) {
        lines[idx] = {
          ...lines[idx],
          status: isErr ? "error" : "done",
          verb: doneVerb,
          meta,
        };
        openToolIdx.delete(tool);
      } else {
        lines.push({
          id: `tool-res-${ev.seq ?? i}`,
          status: isErr ? "error" : "done",
          verb: doneVerb,
          cmd: `${tool}()`,
          meta,
        });
      }
      activeLabel = "Analyzing tool output...";
    } else if (step === "llm_call") {
      const model = ev.model ? `model=${JSON.stringify(ev.model)}` : "messages";
      lines.push({
        id: `llm-${ev.seq ?? i}`,
        status: "running",
        verb: "Calling LLM",
        cmd: `OpenAICompatibleClient.complete(${model})`,
      });
      activeLabel = "Waiting for model response...";
    } else if (step === "llm_result") {
      for (let j = lines.length - 1; j >= 0; j--) {
        if (lines[j].verb === "Calling LLM" && lines[j].status === "running") {
          lines[j] = {
            ...lines[j],
            status: ev.error ? "error" : "done",
            verb: ev.error ? "LLM failed" : "Generated",
            meta: typeof ev.duration_ms === "number" ? `${ev.duration_ms}ms` : undefined,
          };
          break;
        }
      }
      activeLabel = "Validating & finalizing response...";
    } else if (step === "validate_ticket") {
      lines.push({
        id: `val-${ev.seq ?? i}`,
        status: ev.valid === false ? "error" : "done",
        verb: ev.valid === false ? "Validation failed" : "Validated",
        cmd: "validate_ticket(ticket, repo_path)",
      });
    }
  }

  return { lines, activeLabel, activeSkill };
}

/** Shown while a request is in flight with Claude Code / CLI-style live execution stream. */
export function LiveActivity({ mode, events = [] }: { mode: "triage" | "rag"; events?: TraceStep[] }) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const started = Date.now();
    const id = window.setInterval(() => setElapsed(Date.now() - started), 80);
    return () => window.clearInterval(id);
  }, []);
  const seconds = (elapsed / 1000).toFixed(1);
  const braille = BRAILLE_FRAMES[Math.floor(elapsed / 80) % BRAILLE_FRAMES.length];

  const hasRealEvents = events.length > 0;
  const real = hasRealEvents ? buildLiveLines(events) : null;

  const phases = PHASES[mode];
  const phaseIndex = Math.min(Math.floor(elapsed / 2000), phases.length - 1);
  const current = phases[phaseIndex];

  const displayLines: LiveLine[] = real
    ? real.lines
    : [
        ...phases.slice(0, phaseIndex).map((p, idx) => ({
          id: `ph-done-${idx}`,
          status: (p.kind === "thought" ? "thought" : "done") as LiveLine["status"],
          verb: p.doneVerb,
          cmd: p.cmd,
        })),
        {
          id: `ph-active-${phaseIndex}`,
          status: "running",
          verb: current.verb,
          cmd: current.cmd,
        },
      ];

  const bottomLabel = real ? real.activeLabel : current.label;
  const bottomSkill = real ? real.activeSkill : current.skill;

  return (
    <div className="cc-live-stream" role="status" aria-live="polite">
      <div className="cc-live-lines">
        {displayLines.map((line) => {
          const isActive = line.status === "running";
          const dotClass =
            line.status === "error"
              ? "is-err"
              : line.status === "running"
                ? "is-running"
                : line.status === "thought"
                  ? "is-thought"
                  : "is-ok";
          const dotGlyph = line.status === "done" || line.status === "error" ? "●" : "○";
          return (
            <div key={line.id} className={`cc-live-row ${isActive ? "is-active" : "is-done"}`}>
              <span className={`cc-live-dot ${dotClass}`} aria-hidden="true">
                {dotGlyph}
              </span>
              <span className="cc-live-text">
                <strong className={`cc-live-verb ${isActive ? "is-running" : line.status === "error" ? "is-err" : ""}`}>
                  {line.verb}
                </strong>{" "}
                <span className="cc-live-detail">({line.cmd})</span>
                {line.meta && <span className="cc-live-timer">→ {line.meta}</span>}
                {isActive && <span className="cc-live-timer">{seconds}s</span>}
              </span>
            </div>
          );
        })}

        <div className="cc-live-subrow">
          <span className="cc-live-braille" aria-hidden="true">{braille}</span>
          <span className="cc-live-shimmer">{bottomLabel}</span>
          {!displayLines.some((l) => l.status === "running") && (
            <span className="cc-live-timer">{seconds}s</span>
          )}
        </div>

        <div className="cc-live-tip">
          <span className="cc-live-tree" aria-hidden="true">└</span>
          <span>
            Active: <code>{bottomSkill}</code> · Gõ <code>/option</code> để xem lệnh hoặc mở Session Log sau khi hoàn tất.
          </span>
        </div>
      </div>
    </div>
  );
}
