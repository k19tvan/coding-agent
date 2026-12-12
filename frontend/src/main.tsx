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
const showApp = () => root.render(<StrictMode>{view}</StrictMode>);

// Hosted workspaces use an HttpOnly browser cookie. Set it before the first
// session and repository requests, including on direct links to subviews.
async function openWorkspace() {
  const restore = new URLSearchParams(location.hash.slice(1)).get("restore");
  if (restore) history.replaceState(null, "", location.pathname + location.search);
  const headers: Record<string, string> = { "X-Workspace-Init": "1" };
  if (restore) headers["X-Restore"] = restore;
  root.render(<main className="workspace-opening" role="status">Đang mở không gian làm việc…</main>);
  try {
    const response = await fetch("/api/workspace", {
      method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", headers,
    });
    if (response.status !== 204) throw new Error("Workspace unavailable");
    showApp();
  } catch {
    root.render(
      <main className="workspace-opening" role="alert">
        <p>Chưa mở được không gian làm việc. Vui lòng thử lại sau.</p>
        <button onClick={() => location.reload()}>Thử lại</button>
      </main>
    );
  }
}

if (import.meta.env.VITE_BROWSER_WORKSPACES === "1") void openWorkspace();
else showApp();
