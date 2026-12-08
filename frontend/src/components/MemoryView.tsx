import { useCallback, useEffect, useState } from "react";
import * as api from "../api";
import type { MemoryResponse } from "../types";

const formatDate = (iso: string) => {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
};

export function MemoryView({ initialRepo }: { initialRepo: string }) {
  const [repo, setRepo] = useState(initialRepo);
  const [memory, setMemory] = useState<MemoryResponse | null>(null);
  const [key, setKey] = useState("");
  const [value, setValue] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (target: string, update?: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await update?.();
      setMemory(await api.listMemory(target));
      return true;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
      return false;
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    if (initialRepo.trim()) void load(initialRepo.trim());
  }, [initialRepo, load]);

  const target = repo.trim();
  const savedRepo = memory?.repo_path;
  const entries = memory?.entries ?? [];
  return <main className="run-monitor memory-view">
    <header>
      <a className="workflow-back" href="./">Back to chat</a>
      <h1>Repository memory</h1>
    </header>
    <div className="workflow-card">
      <form onSubmit={event => { event.preventDefault(); if (target && !busy) void load(target); }}>
        <label>Repository path<input value={repo} onChange={event => setRepo(event.target.value)} placeholder="/path/to/repo" /></label>
        <button type="submit" disabled={!target || busy}>Load</button>
      </form>
      {error && <p role="alert" className="workflow-error">{error}</p>}
      {busy && <p role="status">Loading memory…</p>}
      {savedRepo && <p className="memory-path">Showing <code>{savedRepo}</code></p>}
      {memory && !entries.length && <p>No conventions saved for this repository.</p>}
      {savedRepo && entries.length > 0 && <div className="memory-table-scroll">
        <table className="memory-table" aria-label="Saved conventions">
          <thead><tr><th>Key</th><th>Value</th><th>Source run</th><th>Saved</th><th /></tr></thead>
          <tbody>{entries.map(entry => <tr key={entry.key}>
            <td><code>{entry.key}</code></td><td>{entry.value}</td>
            <td><code>{entry.source_run_id}</code></td><td>{formatDate(entry.created_at)}</td>
            <td><button type="button" aria-label={`Delete ${entry.key}`} disabled={busy}
              onClick={() => void load(savedRepo, () => api.deleteMemory(savedRepo, entry.key))}>Delete</button></td>
          </tr>)}</tbody>
        </table>
      </div>}
    </div>
    {savedRepo && <form className="workflow-card memory-edit" onSubmit={event => {
      event.preventDefault();
      if (!key.trim() || !value.trim() || busy) return;
      void load(savedRepo, () => api.saveMemory(savedRepo, key.trim(), value.trim())).then(saved => {
        if (saved) { setKey(""); setValue(""); }
      });
    }}>
      <h2>Add or edit a convention</h2>
      <label>Key<input value={key} onChange={event => setKey(event.target.value)} placeholder="test_command" /></label>
      <label>Value<input value={value} onChange={event => setValue(event.target.value)} placeholder="pytest -q" /></label>
      <button className="workflow-primary" type="submit" disabled={!key.trim() || !value.trim() || busy}>Save</button>
      {entries.length > 0 && <button type="button" disabled={busy} onClick={() => {
        if (window.confirm("Delete all saved conventions for this repository?")) void load(savedRepo, () => api.deleteMemory(savedRepo));
      }}>Clear all</button>}
    </form>}
  </main>;
}
