import type { AppInfo, SessionSummary } from "../types";

interface Props {
  sessions: SessionSummary[];
  activeId: string | null;
  info: AppInfo | null;
  connectError: boolean;
  locked: boolean;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
}

const formatTime = (iso: string) => {
  const date = new Date(iso);
  const sameDay = date.toDateString() === new Date().toDateString();
  return sameDay
    ? date.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" })
    : date.toLocaleDateString("en-US", { month: "short", day: "numeric" });
};

const DAY_MS = 86_400_000;

function groupSessions(sessions: SessionSummary[]): { label: string; items: SessionSummary[] }[] {
  const startOfToday = new Date();
  startOfToday.setHours(0, 0, 0, 0);
  const t0 = startOfToday.getTime();
  const buckets: [string, (t: number) => boolean][] = [
    ["Today", (t) => t >= t0],
    ["Yesterday", (t) => t >= t0 - DAY_MS],
    ["Previous 7 days", (t) => t >= t0 - 7 * DAY_MS],
    ["Previous 30 days", (t) => t >= t0 - 30 * DAY_MS],
    ["Older", () => true],
  ];
  const groups = buckets.map(([label]) => ({ label, items: [] as SessionSummary[] }));
  for (const s of sessions) {
    const t = new Date(s.updated_at).getTime();
    const idx = buckets.findIndex(([, test]) => test(Number.isNaN(t) ? 0 : t));
    groups[idx].items.push(s);
  }
  return groups.filter((g) => g.items.length > 0);
}

export function Sidebar({ sessions, activeId, info, connectError, locked, onSelect, onNew, onDelete }: Props) {
  const confirmDelete = (id: string, title: string) => {
    if (window.confirm(`Delete "${title}"?`)) onDelete(id);
  };

  return (
    <aside className="sidebar">
      <div className="brand">
        <span className="logo" aria-hidden="true" />
        <strong>opencubex</strong>
      </div>

      <button className="new-chat" onClick={onNew} disabled={locked}>
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
          <path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        New chat
      </button>

      <nav className="session-list" aria-label="Chats">
        {sessions.length === 0 && <p className="empty-list">No chats yet. Start one above.</p>}
        {groupSessions(sessions).map((group) => (
          <div key={group.label} className="session-group">
            <div className="section-label">{group.label}</div>
            {group.items.map((s) => (
              <div key={s.id} className={`session-item ${s.id === activeId ? "active" : ""}`}>
                <button className="session-open" onClick={() => onSelect(s.id)} disabled={locked} title={s.title}>
                  <span className="session-title">{s.title}</span>
                  <span className="session-meta">{formatTime(s.updated_at)}</span>
                </button>
                <button className="icon-btn" aria-label={`Delete ${s.title}`} onClick={() => confirmDelete(s.id, s.title)}>
                  <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
                    <path
                      d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.8"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  </svg>
                </button>
              </div>
            ))}
          </div>
        ))}
      </nav>

      <div className="sidebar-footer">
        <span className={`dot ${connectError ? "bad" : info ? (info.llm.is_offline ? "warn" : "ok") : ""}`} />
        <span className="footer-text">
          {connectError
            ? "Backend unreachable"
            : info
              ? info.llm.is_offline
                ? "Offline mode"
                : `${info.llm.provider} · ${info.llm.model}`
              : "Connecting…"}
        </span>
      </div>
    </aside>
  );
}
