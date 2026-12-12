import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { MemoryView } from "./components/MemoryView";
import { RunMonitor } from "./components/RunMonitor";
import { TaskView } from "./components/TaskView";
import { Dashboard } from "./components/Dashboard";
import App from "./App";
import "./styles.css";

const params = new URLSearchParams(location.search);
const runId = params.get("run");
const memoryRepo = params.get("memory");
const taskId = params.get("task");
const dashboard = params.get("workspace");

let view = <App />;
if (runId) view = <RunMonitor id={runId} />;
else if (memoryRepo !== null) view = <MemoryView initialRepo={memoryRepo} />;
else if (taskId !== null) view = <TaskView initialId={taskId} initialRepo={params.get("repo") ?? ""} />;
else if (dashboard === "evaluations" || dashboard === "approvals") view = <Dashboard view={dashboard} />;

const root = createRoot(document.getElementById("root")!);
const app = <StrictMode>{view}</StrictMode>;
if (import.meta.env.VITE_BROWSER_WORKSPACES === "1") {
  void import("./AccountGate").then(({ AccountGate }) => root.render(<AccountGate>{app}</AccountGate>));
} else {
  root.render(app);
}
