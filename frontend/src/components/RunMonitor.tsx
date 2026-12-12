import { useEffect, useState } from "react";
import { watchRun } from "../api";
import { useTheme } from "../useTheme";
import type { TraceStep } from "../types";
import { AgentTrace, LiveActivity } from "./AgentTrace";
interface RepairResult {
  bugfix_report: { status: string; stop_reason: string };
}

export function RunMonitor({ id }: { id: string }) {
  useTheme();
  const [trace, setTrace] = useState<TraceStep[]>([]);
  const [result, setResult] = useState<RepairResult | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    watchRun<RepairResult>(id, setTrace, controller.signal).then(setResult).catch(reason => {
      if (!controller.signal.aborted) setError(String(reason));
    });
    return () => controller.abort();
  }, [id]);
  return <main className="run-monitor">
    <header><a href="./">Back to chat</a><h1>Repair activity</h1><code>{id}</code></header>
    {error && <p role="alert">{error}</p>}
    {result || error ? <AgentTrace trace={trace} failed={!!error} /> : <LiveActivity mode="triage" events={trace} />}
    {result && <section className="run-live" aria-label="Repair result">
      <strong>Bug fix · {result.bugfix_report.status}</strong>
      <p>{result.bugfix_report.stop_reason.replace(/_/g, " ")}</p>
    </section>}
  </main>;
}
