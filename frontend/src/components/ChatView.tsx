import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import type { ChatMessage, SessionDetail } from "../types";
import { TicketCard } from "./TicketCard";

const ROUTE_LABEL: Record<string, string> = {
  conversation_agent: "Chat",
  issue_agent: "Issue analysis",
};

interface Props {
  session: SessionDetail | null;
  repoPath: string;
  pendingText: string | null;
  error: string | null;
  showWorkspace: boolean;
  onRepoChange: (value: string) => void;
  onSend: (content: string) => Promise<boolean>;
  onToggleWorkspace: () => void;
  onOpenFile: (path: string) => void;
}

export function ChatView({
  session,
  repoPath,
  pendingText,
  error,
  showWorkspace,
  onRepoChange,
  onSend,
  onToggleWorkspace,
  onOpenFile,
}: Props) {
  const [draft, setDraft] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const busy = pendingText !== null;
  const messages = session?.messages ?? [];
  const isEmpty = messages.length === 0 && !busy;

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, busy, error]);

  useEffect(() => {
    textareaRef.current?.focus();
  }, [session?.id]);

  useLayoutEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [draft]);

  const submit = async () => {
    const content = draft.trim();
    if (!content || busy) return;
    setDraft("");
    const sent = await onSend(content);
    if (!sent) setDraft((current) => current || content);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submit();
    }
  };

  const composer = (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <textarea
        ref={textareaRef}
        value={draft}
        rows={1}
        placeholder="Message opencubex…"
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={handleKeyDown}
      />
      <div className="composer-bar">
        <label className="repo-input" title="Repository the issue agent analyzes">
          <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
            <path
              d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinejoin="round"
            />
          </svg>
          <input
            value={repoPath}
            placeholder="Repository path"
            aria-label="Repository path"
            onChange={(e) => onRepoChange(e.target.value)}
            spellCheck={false}
          />
        </label>
        <button type="submit" className="send" disabled={busy || !draft.trim()} aria-label="Send">
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path d="M12 19V5M5 12l7-7 7 7" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </div>
    </form>
  );

  if (isEmpty) {
    return (
      <main className="main main-empty">
        <header className="chat-header chat-header-empty">
          <div className="header-spacer" />
          <button
            type="button"
            className={`toggle-workspace-btn ${showWorkspace ? "active" : ""}`}
            onClick={onToggleWorkspace}
            title={showWorkspace ? "Hide Code Workspace" : "Show Code Workspace"}
            aria-label="Toggle Code Workspace"
          >
            <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
              <rect x="3" y="3" width="18" height="18" rx="3" fill="none" stroke="currentColor" strokeWidth="2" />
              <line x1="15" y1="3" x2="15" y2="21" stroke="currentColor" strokeWidth="2" />
            </svg>
            <span>{showWorkspace ? "Hide Explorer" : "Code Explorer"}</span>
          </button>
        </header>
        <div className="hero">
          <span className="hero-mark" aria-hidden="true" />
          <h1>
            What are we <span className="grad-text">working on</span>?
          </h1>
          {composer}
          <p className="hint">Enter to send · Shift + Enter for a new line</p>
          {error && (
            <div className="error-banner" role="alert">
              {error}
            </div>
          )}
        </div>
      </main>
    );
  }

  return (
    <main className="main">
      <header className="chat-header">
        <h1 title={session?.title}>{session?.title ?? "New chat"}</h1>
        <button
          type="button"
          className={`toggle-workspace-btn ${showWorkspace ? "active" : ""}`}
          onClick={onToggleWorkspace}
          title={showWorkspace ? "Hide Code Workspace" : "Show Code Workspace"}
          aria-label="Toggle Code Workspace"
        >
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
            <rect x="3" y="3" width="18" height="18" rx="3" fill="none" stroke="currentColor" strokeWidth="2" />
            <line x1="15" y1="3" x2="15" y2="21" stroke="currentColor" strokeWidth="2" />
          </svg>
          <span>{showWorkspace ? "Hide Explorer" : "Code Explorer"}</span>
        </button>
      </header>

      <div className="messages">
        <div className="thread">
          {messages.map((message) => (
            <MessageItem key={message.id} message={message} onOpenFile={onOpenFile} />
          ))}
          {busy && (
            <>
              <div className="msg user">
                <div className="bubble">{pendingText}</div>
              </div>
              <div className="msg assistant">
                <div className="avatar" aria-hidden="true" />
                <div className="typing" aria-label="Thinking">
                  <span />
                  <span />
                  <span />
                </div>
              </div>
            </>
          )}
          {error && (
            <div className="error-banner" role="alert">
              {error}
            </div>
          )}
          <div ref={endRef} />
        </div>
      </div>

      <div className="composer-dock">{composer}</div>
    </main>
  );
}

function MessageItem({
  message,
  onOpenFile,
}: {
  message: ChatMessage;
  onOpenFile: (path: string) => void;
}) {
  if (message.role === "user") {
    return (
      <div className="msg user">
        <div className="bubble">{message.content}</div>
      </div>
    );
  }
  return (
    <div className="msg assistant">
      <div className="avatar" aria-hidden="true" />
      <div className="assistant-body">
        {message.route && <span className="route-tag">{ROUTE_LABEL[message.route] ?? message.route}</span>}
        <p className="reply">{message.content}</p>
        {message.result && <TicketCard result={message.result} onOpenFile={onOpenFile} />}
      </div>
    </div>
  );
}
