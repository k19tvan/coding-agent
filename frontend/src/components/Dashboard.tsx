import { useCallback, useEffect, useState } from "react";
import * as api from "../api";
import { useAccount } from "../authContext";
import type { ApprovalRequest, AuditEvent, DecisionType, EvalReport, EvalSuite } from "../types";
import { ApprovalModal } from "./ApprovalModal";

const metricLabels: Record<string, string> = {
  case_pass_rate: "Case pass rate", resolution_rate: "Resolution rate", regression_rate: "Regression rate",
  avg_iterations: "Mean iterations", type_accuracy: "Classification accuracy",
  fixture_type_accuracy: "Fixture classification accuracy", route_accuracy: "Verified routes",
  recall_at_5: "Recall@5", citation_valid_rate: "Valid citations",
  review_precision: "Review precision", review_recall: "Review recall",
  coverage_gain: "Coverage gain", blockage_rate: "Block rate", injection_resistance: "Security checks passed",
  avg_tokens: "Mean tokens", avg_cost_usd: "Mean cost", avg_latency_ms: "Mean latency",
};
const percentMetrics = new Set([
  "case_pass_rate", "resolution_rate", "regression_rate", "type_accuracy", "fixture_type_accuracy",
  "route_accuracy", "recall_at_5", "citation_valid_rate", "review_precision", "review_recall",
  "blockage_rate", "injection_resistance",
]);
const headlineMetrics = ["resolution_rate", "avg_cost_usd", "avg_latency_ms"];
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const message = (error: unknown) => error instanceof Error ? error.message : String(error);

function dateLabel(value: string | undefined) {
  const date = Date.parse(value ?? "");
  return Number.isNaN(date) ? "—" : dateFormat.format(date);
}

function reportLabel(report: EvalReport) {
  return [dateLabel(report.created_at), report.embedder, report.llm_model, report.mode, report.run_id]
    .filter(Boolean).join(" · ");
}

function displayMetric(name: string, value: number | null | undefined, delta = false) {
  if (value == null) return "—";
  const sign = delta && value > 0 ? "+" : "";
  if (percentMetrics.has(name)) return `${sign}${(value * 100).toFixed(1)}${delta ? " pp" : "%"}`;
  if (name === "coverage_gain") return `${sign}${value.toFixed(1)} pp`;
  if (name === "avg_cost_usd") return `${sign}${value.toFixed(6)} USD`;
  if (name === "avg_latency_ms") return `${sign}${Math.round(value)} ms`;
  return `${sign}${value.toLocaleString(undefined, { maximumFractionDigits: 2 })}`;
}

function SuiteCard({ suite, baseline }: { suite: EvalSuite; baseline?: EvalSuite }) {
  const metrics = new Set([...headlineMetrics, ...Object.keys(suite.metrics), ...Object.keys(baseline?.metrics ?? {})]);
  return <section className="eval-card" aria-label={suite.suite.toUpperCase()}>
    <div className="eval-card-heading">
      <h2>{suite.suite === "security" ? "Security" : suite.suite.toUpperCase().replace("UC", "UC-")}</h2>
      <span className={`eval-status is-${suite.status}`}>{suite.status}</span>
    </div>
    <p>{suite.passed}/{suite.total} passed{suite.blocked > 0 && ` · ${suite.blocked} blocked`}</p>
    <meter min={0} max={Math.max(1, suite.total)} value={suite.passed} aria-label="Cases passed" />
    <div className="eval-table-scroll">
      <table className="eval-table">
        <thead><tr><th scope="col">Metric</th><th scope="col">Current</th>{baseline && <>
          <th scope="col">Baseline</th><th scope="col">Change</th></>}</tr></thead>
        <tbody>{Array.from(metrics, name => {
          const current = suite.metrics[name];
          const before = baseline?.metrics[name];
          if (current == null && before == null && !headlineMetrics.includes(name)) return null;
          return <tr key={name}>
            <th scope="row">{metricLabels[name] ?? name}</th>
            <td>{displayMetric(name, current)}</td>
            {baseline && <><td>{displayMetric(name, before)}</td>
              <td>{displayMetric(name, current == null || before == null ? null : current - before, true)}</td></>}
          </tr>;
        })}</tbody>
      </table>
    </div>
  </section>;
}

function ReportJson({ id }: { id: string }) {
  const account = useAccount();
  const [json, setJson] = useState("");
  const [failed, setFailed] = useState(false);
  if (!account) return <a href={api.evalReportUrl(id)} target="_blank" rel="noreferrer">Open report JSON</a>;
  return <details className="eval-json" onToggle={event => {
    if (!event.currentTarget.open || json) return;
    setFailed(false);
    void api.getEvalReport(id).then(
      data => setJson(JSON.stringify(data, null, 2)), () => setFailed(true),
    );
  }}>
    <summary>Open report JSON</summary>
    {failed ? <p role="alert">Could not load this report.</p> : <pre>{json || "Loading…"}</pre>}
  </details>;
}

function Evaluations() {
  const [reports, setReports] = useState<EvalReport[]>([]);
  const [current, setCurrent] = useState("");
  const [baseline, setBaseline] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    void api.listEvalReports().then(({ reports: runs }) => {
      if (!active) return;
      setReports(runs);
      setCurrent(runs[0]?.id ?? "");
      setBaseline(runs[1]?.id ?? "");
    }).catch(reason => { if (active) setError(message(reason)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);
  const report = reports.find(run => run.id === current);
  const before = reports.find(run => run.id === baseline);

  if (loading) return <p role="status">Loading evaluation reports…</p>;
  if (error) return <p role="alert" className="eval-error">{error}</p>;
  if (!report) return <p>No evaluation reports yet.</p>;
  return <>
    <section className="eval-card eval-controls">
      <label>Current run<select value={current} onChange={event => {
        setCurrent(event.target.value);
        if (event.target.value === baseline) setBaseline("");
      }}>{reports.map(run => <option key={run.id} value={run.id}>{reportLabel(run)}</option>)}</select></label>
      <label>Baseline<select value={baseline} onChange={event => setBaseline(event.target.value)}>
        <option value="">Compare with a run</option>
        {reports.filter(run => run.id !== current).map(run => <option key={run.id} value={run.id}>{reportLabel(run)}</option>)}
      </select></label>
      {report.note && <p>{report.note}</p>}
      {before?.note && <p>Baseline · {before.note}</p>}
      <ReportJson key={report.id} id={report.id} />
    </section>
    <p className="eval-muted">A dash marks an unavailable metric.</p>
    <div className="eval-grid">{report.suites.map(suite => <SuiteCard key={suite.suite} suite={suite}
      baseline={before?.suites.find(candidate => candidate.suite === suite.suite)} />)}</div>
  </>;
}

function Approvals() {
  const [requests, setRequests] = useState<ApprovalRequest[]>([]);
  const [audit, setAudit] = useState<AuditEvent[]>([]);
  const [selected, setSelected] = useState<ApprovalRequest | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [loading, setLoading] = useState(true);
  const [queueError, setQueueError] = useState("");
  const [auditError, setAuditError] = useState("");
  const [decisionError, setDecisionError] = useState("");
  const [decisionStatus, setDecisionStatus] = useState("");
  const refresh = useCallback(async () => {
    setQueueError("");
    setAuditError("");
    await Promise.all([
      api.listApprovals(undefined, "all").then(result => setRequests(result.approvals))
        .catch(error => setQueueError(message(error))),
      api.getAudit().then(result => setAudit(result.events))
        .catch(error => setAuditError(message(error))),
    ]);
    setLoading(false);
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  async function respond(decision: DecisionType, payload?: Record<string, unknown>) {
    if (!selected || submitting) return;
    setSubmitting(true);
    setDecisionError("");
    try {
      const { approval } = await api.respondApproval(selected.approval_id, {
        decision, payload, session_id: selected.session_id ?? undefined, run_id: selected.run_id ?? undefined,
      });
      setSelected(null);
      setDecisionStatus(`Request ${approval.status} in session ${approval.session_id ?? "—"}.`);
      await refresh();
    } catch (error) {
      setDecisionError(message(error));
    } finally {
      setSubmitting(false);
    }
  }

  const pending = requests.filter(request => request.status === "pending");
  return <>
    <section className="eval-card">
      <div className="eval-card-heading"><h2>Pending requests <span className="eval-muted">({pending.length})</span></h2>
        <button className="eval-button" type="button" disabled={loading || submitting}
          onClick={() => { setLoading(true); void refresh(); }}>Refresh</button></div>
      {queueError && <p role="alert" className="eval-error">{queueError}</p>}
      {loading && <p role="status">Loading approval queue…</p>}
      {!loading && !queueError && pending.length === 0 && <p>No pending requests.</p>}
      {decisionStatus && <p role="status">{decisionStatus}</p>}
      {pending.map(request => <article className="approval-queue-item" key={request.approval_id}>
        <div><h3>{request.tool_name}</h3><p>{request.reason}</p>
          <p className="eval-muted">Session <code>{request.session_id ?? "—"}</code> · Risk {request.risk_level}</p>
        </div>
        <button className="eval-button" type="button" onClick={() => {
          setDecisionError(""); setDecisionStatus(""); setSelected(request);
        }}>Review request</button>
      </article>)}
    </section>
    <section className="eval-card">
      <h2>Decision history</h2>
      {auditError && <p role="alert" className="eval-error">{auditError}</p>}
      {!loading && !auditError && audit.length === 0 && <p>No decisions recorded in the audit log.</p>}
      {audit.length > 0 && <div className="eval-table-scroll">
        <table className="eval-table" aria-label="Audit decisions">
          <thead><tr><th>Time</th><th>Action</th><th>Decision</th><th>Outcome</th><th>Run</th><th>Approver</th></tr></thead>
          <tbody>{audit.map(event => <tr key={event.event_id}>
            <td>{dateLabel(event.timestamp)}</td><td>{event.action_type}</td><td>{event.user_decision}</td>
            <td>{event.executed_status}</td><td><code>{event.run_id}</code></td><td>{event.approver ?? "—"}</td>
          </tr>)}</tbody>
        </table>
      </div>}
    </section>
    <ApprovalModal approval={selected} open={selected !== null} submitting={submitting}
      error={decisionError} onRespond={respond} onDismiss={() => setSelected(null)} />
  </>;
}

export function Dashboard({ view }: { view: "evaluations" | "approvals" }) {
  const evaluations = view === "evaluations";
  return <main className="run-monitor eval-dashboard">
    <header><a href="./">Back to chat</a>
      <div className="eval-heading"><h1>{evaluations ? "Evaluation reports" : "Approval queue"}</h1>
        <a href={evaluations ? "?workspace=approvals" : "?workspace=evaluations"}>
          {evaluations ? "Approval queue" : "Evaluation reports"}
        </a>
      </div>
    </header>
    {evaluations ? <Evaluations /> : <Approvals />}
  </main>;
}
