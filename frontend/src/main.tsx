import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { MemoryView } from "./components/MemoryView";
import { RunMonitor } from "./components/RunMonitor";
import App from "./App";
import "./styles.css";

const params = new URLSearchParams(location.search);
const runId = params.get("run");
const memoryRepo = params.get("memory");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {runId ? <RunMonitor id={runId} /> : memoryRepo !== null ? <MemoryView initialRepo={memoryRepo} /> : <App />}
  </StrictMode>,
);
