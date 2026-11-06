import { useMemo, useState } from "react";
import type { OpenFileTab } from "../../types";
import { FileIcon } from "./FileExplorer";
import { tokenizeLine } from "./syntaxHighlighter";

interface Props {
  tabs: OpenFileTab[];
  activeTabPath: string | null;
  repoName: string;
  onSelectTab: (path: string) => void;
  onCloseTab: (path: string) => void;
  onOpenFilePrompt?: (path: string) => void;
}

export function CodeViewer({
  tabs,
  activeTabPath,
  repoName,
  onSelectTab,
  onCloseTab,
}: Props) {
  const [copied, setCopied] = useState(false);

  const activeTab = useMemo(
    () => tabs.find((t) => t.path === activeTabPath) ?? tabs[0] ?? null,
    [tabs, activeTabPath]
  );

  const lines = useMemo(() => {
    if (!activeTab?.content) return [];
    return activeTab.content.split("\n");
  }, [activeTab?.content]);

  const handleCopy = async () => {
    if (!activeTab?.content) return;
    try {
      await navigator.clipboard.writeText(activeTab.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Fallback or ignore
    }
  };

  const breadcrumbs = useMemo(() => {
    if (!activeTab) return [];
    const parts = activeTab.path.split("/");
    return [repoName || "workspace", ...parts];
  }, [activeTab, repoName]);

  const formatSize = (bytes?: number) => {
    if (bytes === undefined) return "";
    if (bytes < 1024) return `${bytes} B`;
    return `${(bytes / 1024).toFixed(1)} KB`;
  };

  if (!activeTab || tabs.length === 0) {
    return (
      <section className="code-viewer empty-viewer" aria-label="Code Editor">
        <div className="viewer-watermark">
          <div className="vscode-icon-badge" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="40" height="40" fill="none">
              <path
                d="M17.5 3L8 10.5 4 7 2 8.5v7L4 17l4-3.5L17.5 21 22 19V5l-4.5-2z"
                fill="url(#vsc-grad)"
              />
              <defs>
                <linearGradient id="vsc-grad" x1="2" y1="3" x2="22" y2="21" gradientUnits="userSpaceOnUse">
                  <stop stopColor="#4f46e5" />
                  <stop offset="1" stopColor="#7c3aed" />
                </linearGradient>
              </defs>
            </svg>
          </div>
          <h3>No File Open</h3>
          <p>Select a file from the explorer on the left to view and inspect its code.</p>
          <div className="quick-tip-card">
            <span>Tip:</span> You can also click affected files directly from issue triage cards to open them here!
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="code-viewer" aria-label="Code Editor">
      {/* Tabs Header */}
      <div className="editor-tabs-bar" role="tablist">
        <div className="tabs-scroll-area">
          {tabs.map((tab) => {
            const isActive = tab.path === activeTab.path;
            return (
              <div
                key={tab.path}
                className={`editor-tab ${isActive ? "active" : ""}`}
                role="tab"
                aria-selected={isActive}
                onClick={() => onSelectTab(tab.path)}
                title={tab.path}
              >
                <FileIcon fileName={tab.name} />
                <span className="tab-title">{tab.name}</span>
                {tab.loading && <span className="tab-spinner" aria-label="Loading" />}
                <button
                  type="button"
                  className="tab-close-btn"
                  onClick={(e) => {
                    e.stopPropagation();
                    onCloseTab(tab.path);
                  }}
                  aria-label={`Close ${tab.name}`}
                >
                  ×
                </button>
              </div>
            );
          })}
        </div>
      </div>

      {/* Breadcrumb Bar */}
      <div className="editor-breadcrumb-bar">
        <div className="breadcrumb-path">
          {breadcrumbs.map((segment, index) => (
            <span key={index} className="breadcrumb-segment">
              {index > 0 && <span className="breadcrumb-separator">›</span>}
              <span className={`segment-text ${index === breadcrumbs.length - 1 ? "current" : ""}`}>
                {segment}
              </span>
            </span>
          ))}
        </div>

        <div className="breadcrumb-actions">
          <button
            type="button"
            className="copy-code-btn"
            onClick={handleCopy}
            disabled={!activeTab.content || activeTab.loading}
            title="Copy file contents"
          >
            {copied ? (
              <>
                <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth="2.5">
                  <path d="M20 6L9 17l-5-5" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                <span>Copied!</span>
              </>
            ) : (
              <>
                <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth="2">
                  <rect x="9" y="9" width="13" height="13" rx="2" ry="2" />
                  <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
                </svg>
                <span>Copy</span>
              </>
            )}
          </button>
          <button
            type="button"
            className="copy-code-btn close-file-action-btn"
            onClick={() => onCloseTab(activeTab.path)}
            title="Close this file"
          >
            <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth="2.2">
              <line x1="18" y1="6" x2="6" y2="18" strokeLinecap="round" />
              <line x1="6" y1="6" x2="18" y2="18" strokeLinecap="round" />
            </svg>
            <span>Close</span>
          </button>
        </div>
      </div>

      {/* Editor Main Content Area */}
      <div className="editor-viewport">
        {activeTab.loading ? (
          <div className="editor-loading">
            <span className="spinner" /> Loading {activeTab.name}…
          </div>
        ) : activeTab.error ? (
          <div className="editor-error" role="alert">
            <h4>Could not load file</h4>
            <p>{activeTab.error}</p>
          </div>
        ) : (
          <div className="code-container">
            {/* Gutter with line numbers */}
            <div className="line-numbers" aria-hidden="true">
              {lines.map((_, i) => (
                <div key={i} className="line-num">
                  {i + 1}
                </div>
              ))}
            </div>

            {/* Code Lines */}
            <div className="code-content">
              <pre className="code-pre">
                <code>
                  {lines.map((line, lineIdx) => {
                    const tokens = tokenizeLine(line, activeTab.language);
                    return (
                      <div key={lineIdx} className="code-line">
                        {tokens.map((token, tokenIdx) => (
                          <span key={tokenIdx} className={`tok-${token.type}`}>
                            {token.text}
                          </span>
                        ))}
                        {line.length === 0 && <br />}
                      </div>
                    );
                  })}
                </code>
              </pre>
            </div>
          </div>
        )}
      </div>

      {/* VSCode-style Status Bar */}
      <div className="editor-status-bar">
        <div className="status-left">
          <span className="status-item">
            {lines.length} {lines.length === 1 ? "line" : "lines"}
          </span>
          {activeTab.size !== undefined && (
            <span className="status-item">{formatSize(activeTab.size)}</span>
          )}
        </div>
        <div className="status-right">
          <span className="status-item">Spaces: 4</span>
          <span className="status-item">UTF-8</span>
          <span className="status-item language-tag">{activeTab.language.toUpperCase()}</span>
        </div>
      </div>
    </section>
  );
}

