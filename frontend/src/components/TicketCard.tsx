import { useState } from "react";
import type { Citation, EvidenceItem, IssueResult, TraceStep } from "../types";
import { Badge } from "./ui";

export interface TicketCardProps {
  result: IssueResult;
  onOpenFile?: (path: string, startLine?: number, endLine?: number) => void;
}

const CITATION_REF_REGEX = /^([A-Za-z0-9_./\\-]+\.[A-Za-z0-9_]+)(?::L?(\d+)(?:-L?(\d+))?)?$/;

function parseFileReference(raw: string): {
  cleanPath: string;
  startLine?: number;
  endLine?: number;
  label: string;
} {
  const trimmed = raw.trim();
  const match = CITATION_REF_REGEX.exec(trimmed);
  if (!match) {
    return { cleanPath: trimmed, label: trimmed };
  }
  const cleanPath = match[1].replace(/\\/g, "/").replace(/^(?:\.\/+|\/+)/, "");
  const startLine = match[2] ? Number.parseInt(match[2], 10) : undefined;
  const endLine = match[3]
    ? Number.parseInt(match[3], 10)
    : startLine;
  const label =
    startLine !== undefined
      ? endLine && endLine !== startLine
        ? `${cleanPath}:L${startLine}-L${endLine}`
        : `${cleanPath}:L${startLine}`
      : cleanPath;
  return { cleanPath, startLine, endLine, label };
}

function Section({ title, items }: { title: string; items?: string[] }) {
  if (!items?.length) return null;
  return (
    <section className="ticket-section">
      <h4>{title}</h4>
      <ul>
        {items.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </ul>
    </section>
  );
}

export function EvidenceRow({
  item,
  onOpenFile,
}: {
  item: EvidenceItem;
  onOpenFile?: (path: string, startLine?: number, endLine?: number) => void;
}) {
  if (typeof item === "string") {
    const inlineMatch = /([A-Za-z0-9_./\\-]+\.[A-Za-z0-9_]+):L?(\d+)(?:-L?(\d+))?/.exec(item);
    if (inlineMatch) {
      const cleanPath = inlineMatch[1].replace(/\\/g, "/").replace(/^(?:\.\/+|\/+)/, "");
      const startLine = Number.parseInt(inlineMatch[2], 10);
      const endLine = inlineMatch[3] ? Number.parseInt(inlineMatch[3], 10) : startLine;
      const chipLabel =
        endLine !== startLine
          ? `${cleanPath}:L${startLine}-L${endLine}`
          : `${cleanPath}:L${startLine}`;
      return (
        <li className="evidence-row">
          <button
            type="button"
            className="citation-chip"
            onClick={() => onOpenFile?.(cleanPath, startLine, endLine)}
            title={`Open ${chipLabel} in Code Workspace`}
          >
            <code>{chipLabel}</code>
          </button>
          {item !== inlineMatch[0] && <span className="evidence-desc"> — {item.replace(inlineMatch[0], "").replace(/^[\s:—-]+/, "")}</span>}
        </li>
      );
    }

    const parsed = parseFileReference(item);
    if (parsed.startLine !== undefined || /\.[A-Za-z0-9_]+$/.test(parsed.cleanPath)) {
      return (
        <li className="evidence-row">
          <button
            type="button"
            className="citation-chip"
            onClick={() => onOpenFile?.(parsed.cleanPath, parsed.startLine, parsed.endLine)}
            title={`Open ${parsed.label} in Code Workspace`}
          >
            <code>{parsed.label}</code>
          </button>
        </li>
      );
    }

    return <li className="evidence-row">{item}</li>;
  }

  const rawPath = item.file_path ?? item.path ?? "";
  const cleanPath = rawPath.replace(/\\/g, "/").replace(/^(?:\.\/+|\/+)/, "");
  const startLine = item.start_line;
  const endLine = item.end_line ?? startLine;
  const label =
    startLine !== undefined
      ? endLine && endLine !== startLine
        ? `${cleanPath}:L${startLine}-L${endLine}`
        : `${cleanPath}:L${startLine}`
      : cleanPath;

  return (
    <li className="evidence-row">
      {cleanPath && (
        <button
          type="button"
          className="citation-chip"
          onClick={() => onOpenFile?.(cleanPath, startLine, endLine)}
          title={`Open ${label} in Code Workspace`}
        >
          <code>{label}</code>
        </button>
      )}
      {item.description && <span className="evidence-desc"> {item.description}</span>}
      {item.snippet && <pre className="evidence-snippet"><code>{item.snippet}</code></pre>}
    </li>
  );
}

const traceLabel = (step: TraceStep) =>
  [step.step ?? step.action ?? "step", step.selected ?? step.tool, step.status, step.decision]
    .filter(Boolean)
    .join(" · ");

const formatCitationLabel = (c: Citation): string => {
  const cleanPath = c.file_path.replace(/\\/g, "/").replace(/^(?:\.\/+|\/+)/, "");
  if (c.end_line && c.end_line !== c.start_line) {
    return `${cleanPath}:L${c.start_line}-L${c.end_line}`;
  }
  return `${cleanPath}:L${c.start_line}`;
};

export function TicketCard({ result, onOpenFile }: TicketCardProps) {
  const [showTrace, setShowTrace] = useState(false);
  const ticket = result.ticket;
  const trace = result.trace ?? [];
  const citations = result.citations ?? ticket?.citations ?? [];
  const evidenceItems = result.evidence ?? ticket?.evidence ?? [];

  return (
    <div className="ticket">
      <div className="ticket-head">
        <Badge status={result.status} />
        {ticket?.type && <span className="chip">{ticket.type}</span>}
        {ticket?.priority && <span className="chip">{ticket.priority}</span>}
        {ticket?.route && <span className="chip">{ticket.route}</span>}
      </div>
      {ticket?.summary && <p className="ticket-summary">{ticket.summary}</p>}
      {ticket?.priority_reason && <p className="ticket-note">{ticket.priority_reason}</p>}
      {ticket?.affected_files && ticket.affected_files.length > 0 && (
        <section className="ticket-section">
          <h4>Affected files</h4>
          <div className="affected-files-list">
            {ticket.affected_files.map((file, i) => {
              const parsed = parseFileReference(file);
              return (
                <button
                  key={i}
                  type="button"
                  className="affected-file-btn"
                  onClick={() => onOpenFile?.(parsed.cleanPath, parsed.startLine, parsed.endLine)}
                  title={`Open ${parsed.label} in Code Workspace`}
                >
                  <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                    <polyline points="14 2 14 8 20 8" />
                  </svg>
                  <code>{parsed.label}</code>
                </button>
              );
            })}
          </div>
        </section>
      )}
      {evidenceItems.length > 0 && (
        <section className="ticket-section">
          <h4>Evidence</h4>
          <ul className="evidence-list">
            {evidenceItems.map((item, i) => (
              <EvidenceRow key={i} item={item} onOpenFile={onOpenFile} />
            ))}
          </ul>
        </section>
      )}
      {citations.length > 0 && (
        <section className="ticket-section">
          <h4>Source Citations</h4>
          <div className="citations-chip-list">
            {citations.map((c, i) => {
              const cleanPath = c.file_path.replace(/\\/g, "/").replace(/^(?:\.\/+|\/+)/, "");
              const label = formatCitationLabel(c);
              return (
                <button
                  key={`${cleanPath}-${c.start_line}-${c.end_line}-${i}`}
                  type="button"
                  className="citation-chip"
                  onClick={() => onOpenFile?.(cleanPath, c.start_line, c.end_line)}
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
        </section>
      )}
      <Section title="Acceptance criteria" items={ticket?.acceptance_criteria} />
      <Section title="Clarification questions" items={ticket?.clarification_questions} />
      <Section title="Warnings" items={result.warnings} />
      {trace.length > 0 && (
        <>
          <button type="button" className="link" onClick={() => setShowTrace((v) => !v)}>
            {showTrace ? "Hide" : "Show"} trace ({trace.length} steps)
          </button>
          {showTrace && (
            <ol className="trace">
              {trace.map((step, i) => (
                <li key={i}>
                  <code>{traceLabel(step)}</code>
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </div>
  );
}
