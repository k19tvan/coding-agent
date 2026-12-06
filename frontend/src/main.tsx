import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RunMonitor } from "./components/RunMonitor";
import App from "./App";
import "./styles.css";

const runId = new URLSearchParams(location.search).get("run");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {runId ? <RunMonitor id={runId} /> : <App />}
  </StrictMode>,
);
