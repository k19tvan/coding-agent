import type { EvidenceItem, IssueResult } from "../types";
import { DiffViewer } from "./DiffViewer";
import { Badge } from "./ui";

export interface TicketCardProps {
  result: IssueResult;
  duplicateText?: string;
  onOpenFile?: (path: string, startLine?: number, endLine?: number) => void;
  onInspectDiff?: (diff: string) => void;
  onReviewDiff?: (diff: string) => void;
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

function renderInlineCode(text: string) {
  const parts = text.split(/(`[^`]+`)/g);
  return parts.map((part, idx) =>
    part.startsWith("`") && part.endsWith("`") && part.length > 2 ? (
      <code key={idx} className="agy-inline-code">
        {part.slice(1, -1)}
      </code>
    ) : (
      <span key={idx}>{part}</span>
    ),
  );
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

export function TicketCard({ result, duplicateText, onOpenFile, onInspectDiff, onReviewDiff }: TicketCardProps) {
  const ticket = result.ticket;
  const bugfix = result.bugfix_report;
  const evidenceItems = result.evidence ?? ticket?.evidence ?? [];
  const summaryClean = ticket?.summary?.trim() ?? "";
  const dupLower = (duplicateText ?? "").toLowerCase();
  const isSummaryDuplicated =
    Boolean(summaryClean) &&
    Boolean(dupLower) &&
    dupLower.includes(summaryClean.toLowerCase());

  const remainingClarifications = (ticket?.clarification_questions ?? []).filter(
    (q) => !dupLower || !dupLower.includes(q.trim().toLowerCase()),
  );

  const hasSummaryBlock = Boolean((summaryClean && !isSummaryDuplicated) || ticket?.priority_reason);
  const hasFiles = Boolean(ticket?.affected_files && ticket.affected_files.length > 0);
  const hasEvidence = evidenceItems.length > 0;
  const hasClarifications = remainingClarifications.length > 0;
  const hasWarnings = Boolean(result.warnings && result.warnings.length > 0);

  let sectionNum = 0;
  const nextNum = () => ++sectionNum;

  return (
    <div className="ticket agy-cli-report">
      <div className="agy-report-banner">Báo cáo phân tích chi tiết</div>
      <div className="agy-report-table-wrap">
        <table className="agy-report-table">
          <thead>
            <tr>
              <th>Trạng thái</th>
              {ticket?.type && <th>Loại</th>}
              {ticket?.priority && <th>Ưu tiên</th>}
              {ticket?.route && <th>Nhánh xử lý</th>}
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>
                <Badge status={result.status} />
              </td>
              {ticket?.type && (
                <td>
                  <code className="agy-report-code">{ticket.type}</code>
                </td>
              )}
              {ticket?.priority && (
                <td>
                  <code className="agy-report-code">{ticket.priority}</code>
                </td>
              )}
              {ticket?.route && (
                <td>
                  <code className="agy-report-code agy-report-route">{ticket.route}</code>
                </td>
              )}
            </tr>
          </tbody>
        </table>
      </div>

      {hasSummaryBlock && (
        <section className="agy-report-section">
          <h4 className="agy-report-heading">{nextNum()}. Tóm tắt phân tích</h4>
          {summaryClean && !isSummaryDuplicated && (
            <p className="ticket-summary">{renderInlineCode(summaryClean)}</p>
          )}
          {ticket?.priority_reason && (
            <p className="ticket-note">{renderInlineCode(ticket.priority_reason)}</p>
          )}
        </section>
      )}

      {hasFiles && (
        <section className="agy-report-section">
          <h4 className="agy-report-heading">{nextNum()}. Tệp ảnh hưởng</h4>
          <div className="affected-files-list">
            {(ticket?.affected_files ?? []).map((file, i) => {
              const parsed = parseFileReference(file);
              return (
                <button
                  key={i}
                  type="button"
                  className="affected-file-btn agy-report-file-chip"
                  onClick={() => onOpenFile?.(parsed.cleanPath, parsed.startLine, parsed.endLine)}
                  title={`Open ${parsed.label} in Code Workspace`}
                >
                  <code>{parsed.label}</code>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {hasEvidence && (
        <section className="agy-report-section">
          <h4 className="agy-report-heading">{nextNum()}. Bằng chứng mã nguồn</h4>
          <ul className="evidence-list agy-report-bullets">
            {evidenceItems.map((item, i) => (
              <EvidenceRow key={i} item={item} onOpenFile={onOpenFile} />
            ))}
          </ul>
        </section>
      )}

      {hasClarifications && (
        <Section title={`${nextNum()}. Câu hỏi làm rõ`} items={remainingClarifications} />
      )}

      {hasWarnings && (
        <Section title={`${nextNum()}. Cảnh báo`} items={result.warnings} />
      )}

      {bugfix && (
        <section className="agy-report-section">
          <h4 className="agy-report-heading">Bản vá đề xuất (Sandbox)</h4>
          {bugfix.next_steps?.map((message, index) => (
            <p key={index} className="ticket-note" style={{ whiteSpace: 'pre-wrap' }}>{message}</p>
          ))}
          {bugfix.tests && bugfix.tests.length > 0 && (
            <div className="agy-test-runs">
              {bugfix.tests.map((t, idx) => {
                const outcomes = Object.entries(t.outcomes ?? {});
                const passed = outcomes.filter(([, s]) => s === "passed").length;
                const failed = outcomes.filter(([, s]) => s !== "passed").length;
                return (
                  <div key={idx} className="agy-test-pill">
                    <span>Run #{idx + 1}:</span>
                    <strong>{passed} passed</strong>
                    {failed > 0 && <span className="agy-test-fail">{failed} failed</span>}
                  </div>
                );
              })}
            </div>
          )}
          {bugfix.diff ? (
            <>
              <DiffViewer diff={bugfix.diff} defaultMode="unified" allowSplitToggle />
              {onReviewDiff && (
                <button type="button" className="agy-action-btn" onClick={() => onReviewDiff(bugfix.diff!)}>
                  Review patch
                </button>
              )}
              {onInspectDiff && (
                <div className="agy-report-actions">
                  <button
                    type="button"
                    className="agy-action-btn"
                    onClick={() => onInspectDiff(bugfix.diff!)}
                  >
                    Xem Trước / Sau trong Code Workspace →
                  </button>
                </div>
              )}
            </>
          ) : (
            <p className="ticket-note">Không có diff nào được áp dụng ({bugfix.stop_reason || bugfix.status}).</p>
          )}
        </section>
      )}
    </div>
  );
}
