import { useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties } from "react";
import type { LineRange, OpenFileTab } from "../../types";
import { FileIcon } from "./FileExplorer";
import { fileLanguage, highlightFile } from "./syntaxHighlighter";

export interface CodeViewerProps {
  tabs: OpenFileTab[];
  activeTabPath: string | null;
  repoName: string;
  highlightRange?: LineRange | null;
  onSelectTab: (path: string) => void;
  onCloseTab: (path: string) => void;
  onEditFile?: (file: OpenFileTab) => void;
  onOpenFilePrompt?: (path: string) => void;
  onOpenFolder?: () => void;
}

const normalizePath = (p: string): string =>
  p.trim().replace(/\\/g, "/").replace(/^(?:\.\/+|\/+)/, "");

export function CodeViewer({
  tabs,
  activeTabPath,
  repoName,
  highlightRange = null,
  onSelectTab,
  onCloseTab,
  onEditFile,
}: CodeViewerProps) {
  const [copied, setCopied] = useState(false);
  const viewportRef = useRef<HTMLDivElement>(null);

  const activeTab = useMemo(
    () => tabs.find((t) => t.path === activeTabPath) ?? tabs[0] ?? null,
    [tabs, activeTabPath]
  );

  const lines = useMemo(() => {
    if (activeTab?.content === undefined) return [];
    return activeTab.content.split("\n");
  }, [activeTab?.content]);

  const language = activeTab && fileLanguage(activeTab.path, activeTab.language);
  const content = activeTab?.content;
  const [highlight, setHighlight] = useState<{
    content: string;
    language: string;
    rows: Awaited<ReturnType<typeof highlightFile>>;
  } | null>(null);

  useEffect(() => {
    let current = true;
    if (language && content !== undefined) {
      highlightFile(content, language).then(
        (rows) => { if (current) setHighlight({ content, language, rows }); },
        () => { if (current) setHighlight(null); },
      );
    }
    return () => { current = false; };
  }, [content, language]);

  const coloredRows = highlight && highlight.content === content && highlight.language === language
    ? highlight.rows : undefined;

  const rangeState = useMemo(() => {
    if (
      !activeTab ||
      activeTab.loading ||
      activeTab.error ||
      activeTab.content === undefined ||
      !highlightRange ||
      normalizePath(highlightRange.path) !== normalizePath(activeTab.path)
    ) {
      return null;
    }

    const totalLines = lines.length;
    const rawStart = highlightRange.startLine;
    const rawEnd =
      highlightRange.endLine && highlightRange.endLine >= rawStart
        ? highlightRange.endLine
        : rawStart;

    if (rawStart < 1 || rawStart > totalLines) {
      return {
        outOfBounds: true,
        clamped: false,
        startLine: rawStart,
        endLine: rawEnd,
        effectiveStartLine: 0,
        effectiveEndLine: 0,
        warningMessage: `Range L${rawStart}-L${rawEnd} is outside this file (${totalLines} lines).`,
      };
    }

    if (rawEnd > totalLines) {
      const effectiveEndLine = totalLines;
      return {
        outOfBounds: false,
        clamped: true,
        startLine: rawStart,
        endLine: rawEnd,
        effectiveStartLine: rawStart,
        effectiveEndLine,
        warningMessage: `Highlighted L${rawStart}-L${effectiveEndLine} (requested up to L${rawEnd}, file has ${totalLines} lines).`,
      };
    }

    return {
      outOfBounds: false,
      clamped: false,
      startLine: rawStart,
      endLine: rawEnd,
      effectiveStartLine: rawStart,
      effectiveEndLine: rawEnd,
      warningMessage: null,
    };
  }, [activeTab, highlightRange, lines.length]);

  useEffect(() => {
    if (!rangeState || rangeState.outOfBounds) return;
    const container = viewportRef.current;
    if (!container) return;

    const targetEl = container.querySelector<HTMLElement>(
      `.code-line[data-line-number="${rangeState.effectiveStartLine}"], [data-line-number="${rangeState.effectiveStartLine}"]`
    );
    if (targetEl) {
      targetEl.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [
    rangeState,
    highlightRange?.nonce,
    activeTab?.path,
    activeTab?.loading,
    lines.length,
  ]);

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
      <section className="code-viewer empty-viewer" aria-label="Code Workspace Viewer">
        <div className="viewer-watermark">
          <div className="workspace-bee-badge" aria-hidden="true">
            <img src="/icon.png" alt="" width="44" height="44" />
          </div>
          <h3>Workspace Preview</h3>
          <p>Choose a file from the Explorer or click any citation in chat to inspect source lines.</p>
          <div className="vsc-shortcuts">
            <div className="vsc-shortcut-row">
              <span>Inspect cited lines</span>
              <kbd>Click citation</kbd>
            </div>
            <div className="vsc-shortcut-row">
              <span>Toggle fullscreen</span>
              <kbd>Esc to exit</kbd>
            </div>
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

      {/* Breadcrumb Bar / Code Viewer Header */}
      <div className="editor-breadcrumb-bar code-viewer-header">
        <div className="breadcrumb-path">
          {breadcrumbs.map((segment, index) => (
            <span key={index} className="breadcrumb-segment">
              {index > 0 && <span className="breadcrumb-separator">›</span>}
              <span className={`segment-text ${index === breadcrumbs.length - 1 ? "current" : ""}`}>
                {segment}
              </span>
            </span>
          ))}
          {rangeState && !rangeState.outOfBounds && (
            <span className="range-indicator-pill" title="Highlighted citation range">
              L{rangeState.effectiveStartLine}–L{rangeState.effectiveEndLine}
            </span>
          )}
        </div>

        <div className="breadcrumb-actions">
          <button
            type="button"
            className="copy-code-btn edit-file-btn"
            disabled={!onEditFile || !activeTab.edit_version || activeTab.loading || Boolean(activeTab.error)}
            title={!onEditFile ? "Mở thư mục trong một phiên chat để chỉnh sửa"
              : !activeTab.edit_version ? "Chỉ đọc. Chọn tệp UTF-8 được phép trong dự án đã mở hoặc tải lên."
              : "Edit file"}
            onClick={() => onEditFile?.(activeTab)}
          >
            <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" aria-hidden="true">
              <path d="m15 5 4 4M4 20l4-1L21 6l-4-4L4 15z" />
            </svg>
            <span>Edit</span>
          </button>
          <button
            type="button"
            className="copy-code-btn"
            onClick={handleCopy}
            disabled={!activeTab.content || activeTab.loading}
            aria-label="Copy file contents"
            title="Copy file contents"
          >
            {copied ? (
              <>
                <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true">
                  <path d="M20 6L9 17l-5-5" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                <span>Copied!</span>
              </>
            ) : (
              <>
                <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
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
            <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
              <line x1="18" y1="6" x2="6" y2="18" strokeLinecap="round" />
              <line x1="6" y1="6" x2="18" y2="18" strokeLinecap="round" />
            </svg>
            <span>Close</span>
          </button>
        </div>
      </div>

      {/* Range Warning / Notice Banner */}
      {rangeState?.warningMessage && (
        <div
          className={`viewer-range-banner ${rangeState.outOfBounds ? "warn" : "notice"}`}
          role="status"
        >
          {rangeState.warningMessage}
        </div>
      )}

      {/* Editor Main Content Area */}
      <div className="editor-viewport" ref={viewportRef}>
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
              {lines.map((_, i) => {
                const lineNum = i + 1;
                const isHighlighted =
                  rangeState !== null &&
                  !rangeState.outOfBounds &&
                  lineNum >= rangeState.effectiveStartLine &&
                  lineNum <= rangeState.effectiveEndLine;
                return (
                  <div
                    key={i}
                    className={`line-num ${isHighlighted ? "highlighted" : ""}`}
                    data-line-number={lineNum}
                    data-highlighted={isHighlighted ? "true" : undefined}
                  >
                    {lineNum}
                  </div>
                );
              })}
            </div>

            {/* Code Lines */}
            <div className="code-content">
              <pre className="code-pre">
                <code>
                  {lines.map((line, lineIdx) => {
                    const lineNum = lineIdx + 1;
                    const isHighlighted =
                      rangeState !== null &&
                      !rangeState.outOfBounds &&
                      lineNum >= rangeState.effectiveStartLine &&
                      lineNum <= rangeState.effectiveEndLine;
                    const tokens = coloredRows?.[lineIdx];
                    return (
                      <div
                        key={lineIdx}
                        className={`code-line ${isHighlighted ? "highlighted" : ""}`}
                        data-line-number={lineNum}
                        data-highlighted={isHighlighted ? "true" : undefined}
                      >
                        {tokens ? tokens.map((token, tokenIdx) => (
                          <span key={tokenIdx} className="syntax-token" style={{
                            "--token-light": token.variants.light.color,
                            "--token-dark": token.variants.dark.color,
                          } as CSSProperties}>
                            {token.content}
                          </span>
                        )) : line}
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
          <span className="status-item language-tag">{(language || activeTab.language).toUpperCase()}</span>
        </div>
      </div>
    </section>
  );
}
