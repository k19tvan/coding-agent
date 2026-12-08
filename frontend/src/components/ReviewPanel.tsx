import { useState } from "react";
import type { ReviewFinding, ReviewReport } from "../types";
import { DiffViewer } from "./DiffViewer";

export function ReviewPanel({ report, diff, onOpenFile }: {
  report: ReviewReport;
  diff: string;
  onOpenFile?: (path: string, first?: number, last?: number) => void;
}) {
  const [selected, setSelected] = useState<ReviewFinding | null>(null);
  const verdict = report.verdict === "approve" ? "Approved" : "Changes requested";

  return (
    <section className="review-panel" aria-label="Diff review">
      <header className="review-panel-header">
        <h3>Code review</h3>
        <span className={`review-verdict ${report.verdict}`}>{verdict}</span>
      </header>
      {report.findings.length > 0 && (
        <ol className="review-findings">
          {report.findings.map((finding, index) => (
            <li key={index}>
              <button type="button" className="review-location"
                onClick={() => setSelected({ ...finding })}>
                {finding.file}:{finding.line}
              </button>
              <span className="review-rule">{finding.severity} · {finding.rule}</span>
              <p>{finding.message}</p>
              {finding.suggestion && <p className="review-suggestion">{finding.suggestion}</p>}
            </li>
          ))}
        </ol>
      )}
      <DiffViewer diff={diff} defaultMode="split" allowSplitToggle
        findings={report.findings} focusFinding={selected} onOpenFile={onOpenFile} />
    </section>
  );
}
