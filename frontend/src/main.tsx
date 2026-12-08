import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { MemoryView } from "./components/MemoryView";
import { RunMonitor } from "./components/RunMonitor";
import { Dashboard } from "./components/Dashboard";
import App from "./App";
import "./styles.css";

const params = new URLSearchParams(location.search);
const runId = params.get("run");
const memoryRepo = params.get("memory");
const dashboard = params.get("workspace");

let view = <App />;
if (runId) view = <RunMonitor id={runId} />;
else if (memoryRepo !== null) view = <MemoryView initialRepo={memoryRepo} />;
else if (dashboard === "evaluations" || dashboard === "approvals") view = <Dashboard view={dashboard} />;

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {view}
  </StrictMode>,
);
