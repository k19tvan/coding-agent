import { useCallback, useEffect, useState } from "react";
import * as api from "../api";
import type { MemoryEntry } from "../types";

const formatDate = (iso: string) => {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
};

export function MemoryView({ initialRepo }: { initialRepo: string }) {
  const [repo, setRepo] = useState(initialRepo);
  const [entries, setEntries] = useState<MemoryEntry[]>([]);
  const [key, setKey] = useState("");
  const [value, setValue] = useState("");
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);

  const run = useCallback(async (action: () => Promise<{ entries: MemoryEntry[] }>) => {
    try {
      setEntries((await action()).entries);
      setError("");
      setLoaded(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    }
  }, []);

  useEffect(() => {
    if (initialRepo.trim()) void run(() => api.listMemory(initialRepo.trim()));
  }, [initialRepo, run]);

  const target = repo.trim();
  return <main className="run-monitor memory-view">
    <header><a href="./">Back to chat</a><h1>Repository memory</h1>
      <p>Conventions the agent learned from evidence in this repository. They are given to the agent as untrusted reference data.</p>
    </header>
    <form className="memory-repo" onSubmit={event => { event.preventDefault(); if (target) void run(() => api.listMemory(target)); }}>
      <label>Repository path <input value={repo} onChange={event => setRepo(event.target.value)} placeholder="/path/to/repo" /></label>
      <button type="submit" disabled={!target}>Load</button>
    </form>
    {error && <p role="alert">{error}</p>}
    {loaded && !entries.length && <p>No conventions saved for this repository.</p>}
    {entries.length > 0 && <table className="memory-table" aria-label="Saved conventions">
      <thead><tr><th>Key</th><th>Value</th><th>Source run</th><th>Saved</th><th /></tr></thead>
      <tbody>{entries.map(entry => <tr key={entry.key}>
        <td><code>{entry.key}</code></td><td>{entry.value}</td>
        <td><code>{entry.source_run_id}</code></td><td>{formatDate(entry.created_at)}</td>
        <td><button type="button" onClick={() => void run(() => api.deleteMemory(target, entry.key))}>Delete</button></td>
      </tr>)}</tbody>
    </table>}
    {loaded && <form className="memory-edit" onSubmit={event => {
      event.preventDefault();
      if (!key.trim() || !value.trim()) return;
      void run(() => api.saveMemory(target, key.trim(), value.trim())).then(() => { setKey(""); setValue(""); });
    }}>
      <h2>Add or edit a convention</h2>
      <label>Key <input value={key} onChange={event => setKey(event.target.value)} placeholder="test_command" /></label>
      <label>Value <input value={value} onChange={event => setValue(event.target.value)} placeholder="pytest -q" /></label>
      <button type="submit" disabled={!key.trim() || !value.trim()}>Save</button>
      {entries.length > 0 && <button type="button" onClick={() => {
        if (window.confirm("Delete all saved conventions for this repository?")) void run(() => api.deleteMemory(target));
      }}>Clear all</button>}
    </form>}
  </main>;
}
