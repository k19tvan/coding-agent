import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { MemoryView } from "./components/MemoryView";
import { RunMonitor } from "./components/RunMonitor";
import { TaskView } from "./components/TaskView";
import { Dashboard } from "./components/Dashboard";
import App from "./App";
import { selectedRepo } from "./authContext";
import "./styles.css";

const params = new URLSearchParams(location.search);
const runId = params.get("run");
const memoryRepo = params.get("memory");
const taskId = params.get("task");
const sessionId = params.get("session") ?? "";
const dashboard = params.get("workspace");

// Read account-scoped navigation state only after AccountGate has opened.
function View() {
  if (runId) return <RunMonitor id={runId} />;
  if (memoryRepo !== null) return <MemoryView initialRepo={selectedRepo(memoryRepo)} />;
  if (taskId !== null) {
    return (
      <TaskView
        initialId={taskId}
        initialRepo={selectedRepo(params.get("repo") ?? "")}
        initialSessionId={sessionId}
      />
    );
  }
  if (dashboard === "evaluations" || dashboard === "approvals") return <Dashboard view={dashboard} />;
  return <App />;
}

const root = createRoot(document.getElementById("root")!);
const app = <StrictMode><View /></StrictMode>;
if (import.meta.env.VITE_BROWSER_WORKSPACES === "1") {
  void import("./AccountGate").then(({ AccountGate }) => root.render(<AccountGate>{app}</AccountGate>));
} else {
  root.render(app);
}
