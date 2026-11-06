import { useState } from "react";
import type { IssueResult, TraceStep } from "../types";
import { Badge } from "./ui";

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

const traceLabel = (step: TraceStep) =>
  [step.step ?? step.action ?? "step", step.selected ?? step.tool, step.status].filter(Boolean).join(" · ");

export function TicketCard({
  result,
  onOpenFile,
}: {
  result: IssueResult;
  onOpenFile?: (path: string) => void;
}) {
  const [showTrace, setShowTrace] = useState(false);
  const ticket = result.ticket;
  const trace = result.trace ?? [];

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
            {ticket.affected_files.map((file, i) => (
              <button
                key={i}
                type="button"
                className="affected-file-btn"
                onClick={() => onOpenFile?.(file)}
                title={`Open ${file} in Code Workspace`}
              >
                <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                  <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                  <polyline points="14 2 14 8 20 8" />
                </svg>
                <code>{file}</code>
              </button>
            ))}
          </div>
        </section>
      )}
      <Section title="Acceptance criteria" items={ticket?.acceptance_criteria} />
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
