import { useEffect, useMemo, useState, type ReactElement } from "react";
import type { TraceStep } from "../types";

type StepTone = "ok" | "error" | "warn" | "info";

interface DisplayStep {
  key: string;
  tool?: string;
  inputs?: string[];
  outputs?: Record<string, number>;
  icon: IconName;
  title: string;
  detail?: string;
  tone: StepTone;
  durationMs?: number;
  raw: TraceStep[];
}

type IconName = "route" | "search" | "file" | "folder" | "tool" | "spark" | "check" | "shield" | "retry" | "alert" | "db" | "dot";

const COLLAPSE_THRESHOLD = 8;
const HEAD_COUNT = 3;
const TAIL_COUNT = 3;

const ORCHESTRATOR_ROUTES = new Set(["issue_agent", "conversation_agent", "rag_qa"]);

const ROUTE_NAMES: Record<string, string> = {
  issue_agent: "Issue analysis",
  conversation_agent: "Conversation",
  rag_qa: "Codebase Q&A",
  ask_user: "Ask for clarification",
  fix: "Fix",
  implement: "Implement",
  refactor: "Refactor",
  docs: "Documentation",
};

const TOOL_LABELS: Record<string, { title: string; icon: IconName }> = {
  search_code: { title: "Searched the codebase", icon: "search" },
  read_file: { title: "Read file", icon: "file" },
  list_files: { title: "Listed files", icon: "folder" },
};

const str = (v: unknown): string | undefined =>
  typeof v === "string" && v.trim() ? v.trim() : typeof v === "number" ? String(v) : undefined;
const num = (v: unknown): number | undefined => (typeof v === "number" && Number.isFinite(v) ? v : undefined);
const plural = (n: number, word: string, many = `${word}s`) => `${n} ${n === 1 ? word : many}`;
const humanize = (name: string) => {
  const s = name.replace(/[_-]+/g, " ").trim();
  return s.charAt(0).toUpperCase() + s.slice(1);
};
const truncate = (s: string, max = 90) => (s.length > max ? `${s.slice(0, max - 1)}…` : s);

export function formatDuration(ms: number): string {
  if (ms < 1000) return `${Math.max(ms, 1)}ms`;
  const s = ms / 1000;
  if (s < 60) return `${s < 10 ? s.toFixed(1) : Math.round(s)}s`;
  const m = Math.floor(s / 60);
  return `${m}m ${Math.round(s % 60)}s`;
}

function describeToolInput(input: unknown): string | undefined {
  if (!input || typeof input !== "object") return str(input);
  const obj = input as Record<string, unknown>;
  const value =
    str(obj.pattern) ?? str(obj.query) ?? str(obj.path) ?? str(obj.file_path) ?? str(obj.directory) ?? str(obj.value);
  return value ? truncate(value, 70) : undefined;
}

function toolOutputCounts(output: unknown): Record<string, number> {
  if (!output || typeof output !== "object") return {};
  const o = output as Record<string, unknown>;
  const counts: Record<string, number> = {};
  if (num(o.match_count) !== undefined) counts.match = o.match_count as number;
  if (num(o.file_count) !== undefined) counts.file = o.file_count as number;
  return counts;
}

function formatCounts(counts: Record<string, number>): string | undefined {
  const parts: string[] = [];
  if (counts.match !== undefined) parts.push(plural(counts.match, "match", "matches"));
  if (counts.file !== undefined) parts.push(plural(counts.file, "file"));
  return parts.length ? parts.join(", ") : undefined;
}

function toolDetail(step: DisplayStep): string | undefined {
  const inputs = step.inputs ?? [];
  const input = inputs.length > 1 ? truncate(inputs.join(", "), 70) : inputs[0];
  const outcome = formatCounts(step.outputs ?? {});
  if (input && outcome) return `${input} → ${outcome}`;
  return input ?? outcome;
}

/**
 * Collapses the raw backend trace into a short list of human-readable steps:
 * request/response pairs are merged and bookkeeping steps are dropped.
 */
export function buildDisplaySteps(trace: TraceStep[]): DisplayStep[] {
  const out: DisplayStep[] = [];
  const pendingTools = new Map<string, DisplayStep>();
  let pendingLlm: DisplayStep | null = null;

  trace.forEach((step, i) => {
    const name = step.step ?? step.action ?? "step";
    const key = `${name}-${step.seq ?? i}`;
    const duration = num(step.duration_ms);
    const push = (s: Omit<DisplayStep, "key" | "raw"> & { raw?: TraceStep[] }) => {
      const entry: DisplayStep = { key, raw: [step], ...s };
      out.push(entry);
      return entry;
    };

    switch (name) {
      case "run_summary":
      case "llm_call":
        return; // shown in the summary line (tokens/cost), not as timeline steps
      case "route": {
        const selected = str(step.selected) ?? "";
        const label = ROUTE_NAMES[selected] ?? humanize(selected || "agent");
        push({
          icon: "route",
          title: ORCHESTRATOR_ROUTES.has(selected) ? `Routed to ${label}` : `Decided next step: ${label}`,
          detail: str(step.reason) ? truncate(str(step.reason)!, 110) : step.fallback ? "Fallback route" : undefined,
          tone: "info",
        });
        return;
      }
      case "tool_call": {
        const tool = str(step.tool) ?? "tool";
        const label = TOOL_LABELS[tool];
        const input = describeToolInput(step.input);
        const prev = out[out.length - 1];
        if (prev && prev.tool === tool && prev.tone === "ok") {
          // Consecutive calls of the same tool collapse into a single row.
          prev.raw.push(step);
          if (input) prev.inputs = [...(prev.inputs ?? []), input];
          prev.tone = "info";
          prev.title = `${label?.title ?? `Used ${tool}`} · ${prev.raw.filter((r) => r.step === "tool_call").length} calls`;
          pendingTools.set(tool, prev);
          return;
        }
        const entry = push({
          icon: label?.icon ?? "tool",
          title: label?.title ?? `Used ${tool}`,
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
          push({ icon: "tool", title: `${failed ? "Failed" : "Ran"} ${tool}`, detail, tone: failed ? "error" : "ok", durationMs: duration });
        }
        return;
      }
      case "skill_start":
      case "request_received":
        return;
      case "skill_end": {
        const files = num(step.files_found);
        const sources = num(step.source_count);
        const parts = [files !== undefined && plural(files, "file"), sources !== undefined && plural(sources, "source")].filter(Boolean);
        push({ icon: "search", title: "Gathered repository context", detail: parts.join(" · ") || undefined, tone: "ok", durationMs: duration });
        return;
      }
      case "skill_error":
        push({ icon: "alert", title: "Context gathering failed", detail: str(step.error), tone: "error", durationMs: duration });
        return;
      case "llm_request": {
        const attempt = num(step.attempt) ?? 1;
        pendingLlm = push({
          icon: "spark",
          title: attempt > 1 ? `Regenerated analysis (attempt ${attempt})` : "Generated analysis",
          detail: str(step.model) ?? str(step.provider),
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
          push({ icon: "spark", title: "Generated analysis", tone: "ok", durationMs: duration });
        }
        return;
      }
      case "llm_error":
      case "rag_llm_error":
        if (pendingLlm) {
          pendingLlm.raw.push(step);
          pendingLlm.tone = "error";
          pendingLlm.title = "Model request failed";
          pendingLlm.detail = str(step.error);
          pendingLlm.durationMs = duration;
          pendingLlm = null;
        } else {
          push({ icon: "alert", title: "Model request failed", detail: str(step.error), tone: "error", durationMs: duration });
        }
        return;
      case "validation": {
        const errors = Array.isArray(step.errors) ? step.errors.length : 0;
        push({
          icon: "shield",
          title: step.valid === false ? `Validation found ${plural(errors, "issue")}` : "Validated ticket",
          detail: step.valid === false ? str((step.errors as unknown[] | undefined)?.[0]) : undefined,
          tone: step.valid === false ? "warn" : "ok",
        });
        return;
      }
      case "retry":
        push({ icon: "retry", title: `Retrying (attempt ${str(step.next_attempt) ?? "?"})`, detail: str(step.reason), tone: "warn" });
        return;
      case "retry_exhausted":
        push({ icon: "alert", title: "Gave up after retries", detail: str((step.errors as unknown[] | undefined)?.[0]), tone: "error" });
        return;
      case "affected_files_filtered": {
        const removed = Array.isArray(step.removed) ? (step.removed as string[]) : [];
        if (!removed.length) return;
        push({ icon: "file", title: `Removed ${plural(removed.length, "invalid file")}`, detail: truncate(removed.join(", ")), tone: "warn" });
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
        push({ icon: "db", title: "Indexed repository", detail: parts.join(" · ") || undefined, tone: "ok" });
        return;
      }
      case "rag_retrieval": {
        const count = num(step.retrieved_count) ?? 0;
        push({ icon: "search", title: `Retrieved ${plural(count, "relevant snippet")}`, detail: str(step.query) ? `“${truncate(str(step.query)!, 70)}”` : undefined, tone: count ? "ok" : "warn" });
        return;
      }
      case "rag_qa_finish": {
        const cited = Array.isArray(step.cited_files) ? step.cited_files.length : 0;
        push({ icon: "check", title: "Composed answer", detail: cited ? `Cited ${plural(cited, "file")}` : "No sources cited", tone: "ok" });
        return;
      }
      case "rag_qa_error":
      case "unexpected_error":
      case "repo_memory_error":
        push({ icon: "alert", title: humanize(name), detail: str(step.error) ?? str(step.error_type), tone: "error" });
        return;
      case "missing_repo_path":
        push({ icon: "folder", title: "No repository path provided", tone: "warn" });
        return;
      case "context_compacted":
        push({ icon: "dot", title: "Summarized earlier conversation", tone: "info" });
        return;
      case "conversation_reply":
        push({ icon: "spark", title: "Wrote reply", tone: "ok", durationMs: duration });
        return;
      case "finish": {
        const status = str(step.status);
        if (status === "failed") push({ icon: "alert", title: "Run failed", tone: "error" });
        else if (status === "needs_user") push({ icon: "dot", title: "Waiting for more information", tone: "warn" });
        // A successful finish is implied by the answer itself.
        return;
      }
      default: {
        const decision = str(step.decision);
        const failed = Boolean(step.error) || step.status === "failed";
        push({
          icon: step.approval_id ? "shield" : failed ? "alert" : "dot",
          title: decision ? `Approval ${decision}` : humanize(name),
          detail: str(step.error) ?? str(step.reason) ?? str(step.tool) ?? str(step.selected),
          tone: failed ? "error" : "info",
          durationMs: duration,
        });
      }
    }
  });

  return out;
}

function totalDuration(trace: TraceStep[]): number | undefined {
  const times = trace.map((s) => (typeof s.ts === "string" ? Date.parse(s.ts) : NaN)).filter((t) => !Number.isNaN(t));
  if (times.length >= 2) {
    const span = Math.max(...times) - Math.min(...times);
    if (span > 0) return span;
  }
  const sum = trace.reduce((acc, s) => acc + (num(s.duration_ms) ?? 0), 0);
  return sum > 0 ? sum : undefined;
}

function StepIcon({ name }: { name: IconName }) {
  const common = { fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  const paths: Record<IconName, ReactElement> = {
    route: <path d="M6 3v12M18 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM18 9a9 9 0 0 1-9 9" {...common} />,
    search: <path d="M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.3-4.3" {...common} />,
    file: <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6" {...common} />,
    folder: <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" {...common} />,
    tool: <path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.4-.6-.6-2.4z" {...common} />,
    spark: <path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9zM19 17l.8 2.2L22 20l-2.2.8L19 23l-.8-2.2L16 20l2.2-.8z" {...common} />,
    check: <path d="M20 6L9 17l-5-5" {...common} />,
    shield: <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" {...common} />,
    retry: <path d="M3 12a9 9 0 0 1 15-6.7L21 8M21 3v5h-5M21 12a9 9 0 0 1-15 6.7L3 16M3 21v-5h5" {...common} />,
    alert: <path d="M12 9v4M12 17h.01M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" {...common} />,
    db: <path d="M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" {...common} />,
    dot: <circle cx="12" cy="12" r="3" {...common} />,
  };
  return (
    <svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true">
      {paths[name]}
    </svg>
  );
}

function StepRow({ step }: { step: DisplayStep }) {
  const [open, setOpen] = useState(false);
  return (
    <li className={`trace-step tone-${step.tone}`}>
      <span className="trace-step-icon">
        <StepIcon name={step.icon} />
      </span>
      <div className="trace-step-body">
        <button type="button" className="trace-step-head" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
          <span className="trace-step-title">{step.title}</span>
          {step.durationMs !== undefined && <span className="trace-step-time">{formatDuration(step.durationMs)}</span>}
        </button>
        {step.detail && <div className="trace-step-detail" title={step.detail}>{step.detail}</div>}
        {open && (
          <pre className="trace-step-raw">
            <code>{JSON.stringify(step.raw.length === 1 ? step.raw[0] : step.raw, null, 2)}</code>
          </pre>
        )}
      </div>
    </li>
  );
}

function runUsage(trace: TraceStep[]): { tokens: number; cost: number } | null {
  const summary = [...trace].reverse().find((s) => s.step === "run_summary");
  const tokens = summary?.tokens as { total?: number } | undefined;
  if (!summary || !tokens?.total) return null;
  return { tokens: tokens.total, cost: num(summary.cost_usd) ?? 0 };
}

export function AgentTrace({ trace, failed = false }: { trace: TraceStep[]; failed?: boolean }) {
  const steps = useMemo(() => buildDisplaySteps(trace), [trace]);
  const duration = useMemo(() => totalDuration(trace), [trace]);
  const errorCount = steps.filter((s) => s.tone === "error").length;
  const [expanded, setExpanded] = useState(failed || errorCount > 0);
  const [showAll, setShowAll] = useState(false);

  if (steps.length === 0) return null;

  const usage = runUsage(trace);
  const toolCount = trace.filter((r) => r.step === "tool_call").length;
  const collapsible = !showAll && steps.length > COLLAPSE_THRESHOLD;
  const hidden = collapsible ? steps.length - HEAD_COUNT - TAIL_COUNT : 0;
  const visible = collapsible ? [...steps.slice(0, HEAD_COUNT), ...steps.slice(-TAIL_COUNT)] : steps;

  const summaryParts = [
    duration !== undefined ? `Worked for ${formatDuration(duration)}` : "Agent activity",
    plural(steps.length, "step"),
    toolCount ? plural(toolCount, "tool call") : null,
    usage ? `${usage.tokens.toLocaleString()} tokens · $${usage.cost.toFixed(usage.cost < 0.01 ? 4 : 2)}` : null,
  ].filter(Boolean);

  return (
    <div className={`agent-trace ${expanded ? "expanded" : ""}`}>
      <button type="button" className="agent-trace-toggle" onClick={() => setExpanded((v) => !v)} aria-expanded={expanded}>
        <span>{summaryParts.join(" · ")}</span>
        {errorCount > 0 && <span className="agent-trace-err">{plural(errorCount, "error")}</span>}
        <svg className="agent-trace-chevron" viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
          <path d="M9 6l6 6-6 6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {expanded && (
        <ol className="trace-timeline">
          {visible.map((s, idx) => (
            <StepFragment key={s.key} step={s} showGap={collapsible && idx === HEAD_COUNT - 1} hidden={hidden} onShowAll={() => setShowAll(true)} />
          ))}
        </ol>
      )}
    </div>
  );
}

function StepFragment({ step, showGap, hidden, onShowAll }: { step: DisplayStep; showGap: boolean; hidden: number; onShowAll: () => void }) {
  return (
    <>
      <StepRow step={step} />
      {showGap && (
        <li className="trace-step trace-gap">
          <span className="trace-step-icon">
            <StepIcon name="dot" />
          </span>
          <button type="button" className="trace-show-more" onClick={onShowAll}>
            Show {hidden} more {hidden === 1 ? "step" : "steps"}
          </button>
        </li>
      )}
    </>
  );
}

const PHASES: Record<"triage" | "rag", string[]> = {
  triage: ["Understanding the request", "Searching the repository", "Reading relevant files", "Drafting the ticket", "Validating the result"],
  rag: ["Understanding the question", "Indexing the repository", "Retrieving relevant code", "Composing a grounded answer"],
};

/** Shown while a request is in flight; the backend doesn't stream, so phases are estimated by elapsed time. */
export function LiveActivity({ mode }: { mode: "triage" | "rag" }) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const started = Date.now();
    const id = window.setInterval(() => setElapsed(Date.now() - started), 250);
    return () => window.clearInterval(id);
  }, []);
  const phases = PHASES[mode];
  const phaseIndex = Math.min(Math.floor(elapsed / 2500), phases.length - 1);

  return (
    <div className="live-activity" role="status" aria-live="polite">
      <span className="live-spinner" aria-hidden="true" />
      <span className="live-phase shimmer" key={phaseIndex}>
        {phases[phaseIndex]}…
      </span>
      <span className="live-elapsed">{Math.floor(elapsed / 1000)}s</span>
    </div>
  );
}
