import type { EvidenceItem, IssueResult } from "../types";
import { DiffViewer } from "./DiffViewer";
import { Badge } from "./ui";

export interface TicketCardProps {
  result: IssueResult;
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

function Section({ title, items, emptyText }: { title: string; items?: string[]; emptyText?: string }) {
  if (!items?.length && !emptyText) return null;
  return (
    <section className="ticket-section">
      <h4>{title}</h4>
      {items?.length ? (
        <ul>
          {items.map((item, i) => (
            <li key={i}>{renderInlineCode(item)}</li>
          ))}
        </ul>
      ) : (
        <p className="ticket-note">{emptyText}</p>
      )}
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

export function TicketCard({ result, onOpenFile, onInspectDiff, onReviewDiff }: TicketCardProps) {
  const ticket = result.ticket;
  const bugfix = result.bugfix_report;
  const evidenceItems = result.evidence ?? ticket?.evidence ?? [];
  const summaryClean = ticket?.summary?.trim() ?? "";
  const hasEvidence = evidenceItems.length > 0;
  const hasWarnings = Boolean(result.warnings && result.warnings.length > 0);
  const absentField = "Chưa có dữ liệu trong phiếu issue.";

  let sectionNum = 0;
  const nextNum = () => ++sectionNum;

  return (
    <div className="ticket agy-cli-report" role="region" aria-label={ticket && !bugfix ? "Phiếu issue — UC-01" : "Báo cáo phân tích chi tiết"}>
      <div className="agy-report-banner">{ticket && !bugfix ? "Phiếu issue — UC-01" : "Báo cáo phân tích chi tiết"}</div>
      <div className="agy-report-table-wrap">
        <table className="agy-report-table">
          <thead>
            <tr>
              <th>Trạng thái</th>
              {ticket && <th>Loại (type)</th>}
              {ticket && <th>Ưu tiên (priority)</th>}
              {ticket && <th>Nhánh xử lý (route)</th>}
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>
                <Badge status={result.status} />
              </td>
              {ticket && (
                <td>
                  <code className="agy-report-code">{ticket.type ?? absentField}</code>
                </td>
              )}
              {ticket && (
                <td>
                  <code className="agy-report-code">{ticket.priority ?? absentField}</code>
                </td>
              )}
              {ticket && (
                <td>
                  <code className="agy-report-code agy-report-route">{ticket.route ?? absentField}</code>
                </td>
              )}
            </tr>
          </tbody>
        </table>
      </div>

      {ticket && (
        <section className="agy-report-section">
          <h4 className="agy-report-heading">{nextNum()}. Tóm tắt phân tích</h4>
          {summaryClean && (
            <p className="ticket-summary">{renderInlineCode(summaryClean)}</p>
          )}
          <p className="ticket-note">
            <strong>Lý do ưu tiên (priority_reason): </strong>
            {renderInlineCode(ticket.priority_reason || absentField)}
          </p>
        </section>
      )}

      {ticket && (
        <section className="agy-report-section">
          <h4 className="agy-report-heading">{nextNum()}. Tệp ảnh hưởng (affected_files)</h4>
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
          {!ticket.affected_files?.length && (
            <p className="ticket-note">
              {ticket.affected_files === undefined ? absentField : "Chưa xác định được tệp ảnh hưởng."}
            </p>
          )}
        </section>
      )}

      {ticket && (
        <>
          <Section
            title={`${nextNum()}. Bước tái hiện (reproduction_steps)`}
            items={ticket.reproduction_steps}
            emptyText={ticket.reproduction_steps === undefined ? absentField : ticket.type === "bug"
              ? "Chưa suy ra được bước tái hiện." : "Không áp dụng cho loại issue này."}
          />
          <Section
            title={`${nextNum()}. Tiêu chí chấp nhận (acceptance_criteria)`}
            items={ticket.acceptance_criteria}
            emptyText={ticket.acceptance_criteria === undefined ? absentField : "Phiếu chưa có tiêu chí chấp nhận."}
          />
          <Section
            title={`${nextNum()}. Thông tin còn thiếu (missing_info)`}
            items={ticket.missing_info}
            emptyText={ticket.missing_info === undefined ? absentField : "Không có thông tin cần bổ sung."}
          />
          <Section title={`${nextNum()}. Câu hỏi làm rõ`} items={ticket.clarification_questions} />
        </>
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
