import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import * as api from "../../api";
import { buildTree, resolveFileHandle } from "../../browserBridge";
import { readLocalText } from "../../browserEdit";
import { canEditLocalText, getDroppedFolder, isUploadedRepo } from "../../repoUpload";
import type { FileNode, LineRange, OpenFileTab } from "../../types";
import { CodeViewer } from "./CodeViewer";
import { DiffViewer } from "../DiffViewer";
import { FileExplorer } from "./FileExplorer";
import { OpenFolderModal } from "./OpenFolderModal";

const FileEditor = lazy(() => import("./FileEditor"));

export interface CodeWorkspaceProps {
  repoPath: string;
  revision: number;
  sessionId?: string | null;
  canEdit?: boolean;
  browserRoot?: FileSystemDirectoryHandle;
  onOpenBrowserFolder?: (newChat: boolean, signal: AbortSignal) => Promise<void>;
  activeFilePath: string | null;
  highlightRange?: LineRange | null;
  pendingDiff?: { title: string; diff: string } | null;
  isFullscreen?: boolean;
  hasActiveChat?: boolean;
  onSelectFile: (path: string | null) => void;
  onCloseDiff?: () => void;
  onToggleFullscreen?: () => void;
  onCloseWorkspace?: () => void;
  onRepoChange?: (newRepoPath: string, openInNewChat?: boolean, signal?: AbortSignal) => Promise<void> | void;
  onClearFolder?: () => void;
}

const normalizeRepoFilePath = (rawPath: string): string =>
  rawPath.trim().replace(/\\/g, "/").replace(/^(?:\.\/+|\/+)/, "");

export function CodeWorkspace({
  repoPath,
  revision,
  sessionId = null,
  canEdit = false,
  browserRoot,
  onOpenBrowserFolder,
  activeFilePath,
  highlightRange = null,
  pendingDiff = null,
  isFullscreen = false,
  hasActiveChat = false,
  onSelectFile,
  onCloseDiff,
  onToggleFullscreen,
  onCloseWorkspace,
  onRepoChange,
  onClearFolder,
}: CodeWorkspaceProps) {
  const [tree, setTree] = useState<FileNode[]>([]);
  const [rootName, setRootName] = useState("");
  const [treeLoading, setTreeLoading] = useState(false);
  const [download, setDownload] = useState<"ready" | "saving" | "failed">("ready");
  const [treeError, setTreeError] = useState<string | null>(null);

  const [editing, setEditing] = useState<OpenFileTab | null>(null);
  const [tabs, setTabs] = useState<OpenFileTab[]>([]);
  const [activeTabPath, setActiveTabPath] = useState<string | null>(null);
  const [showExplorerSidebar, setShowExplorerSidebar] = useState(true);
  const [explorerWidth, setExplorerWidth] = useState(224);
  const [isFolderModalOpen, setIsFolderModalOpen] = useState(false);
  const [droppedFolder, setDroppedFolder] = useState<FileSystemDirectoryEntry | null>(null);
  const [isDraggingFolder, setIsDraggingFolder] = useState(false);

  const tabsRef = useRef<OpenFileTab[]>(tabs);
  tabsRef.current = tabs;

  const treeRequest = useRef(0);
  const fileRequests = useRef(new Map<string, symbol>());

  // Load tree (when repoPath is empty, keep explorer empty instead of falling back to sample_repo)
  const loadTree = useCallback(async () => {
    const request = ++treeRequest.current;
    const trimmed = repoPath.trim();
    if (!trimmed) {
      setTree([]);
      setRootName("");
      setTreeError(null);
      setTreeLoading(false);
      return;
    }
    setTreeLoading(true);
    setTreeError(null);
    try {
      // The first bridge poll may arrive later than the workspace renders.
      const res = browserRoot
        ? { root_name: browserRoot.name, tree: await buildTree(browserRoot) }
        : await api.getRepoTree(trimmed, sessionId ?? undefined);
      if (request !== treeRequest.current) return;
      setTree(res.tree);
      setRootName(res.root_name);
    } catch (e) {
      if (request !== treeRequest.current) return;
      setTreeError(e instanceof Error ? e.message : String(e));
    } finally {
      if (request === treeRequest.current) setTreeLoading(false);
    }
  }, [repoPath, sessionId, browserRoot]);

  const readFile = useCallback(
    async (path: string) => {
      const request = Symbol(path);
      fileRequests.current.set(path, request);
      const fileName = path.split("/").pop() || path;
      const initialTab: OpenFileTab = {
        path,
        name: fileName,
        language: "text",
        loading: true,
      };

      setTabs((prev) => {
        const found = prev.find((t) => t.path === path);
        if (found) {
          return prev.map((t) => (t.path === path ? { ...t, loading: true, error: null } : t));
        }
        return [...prev, initialTab];
      });

      try {
        const res = browserRoot
          ? await readLocalText(await resolveFileHandle(browserRoot, path), text => canEditLocalText(path, text))
          : await api.getRepoFile(path, repoPath, sessionId ?? undefined);
        if (fileRequests.current.get(path) !== request) return;
        setTabs((prev) =>
          prev.map((t) =>
            t.path === path
              ? {
                  ...t,
                  content: res.content,
                  edit_version: res.edit_version,
                  size: res.size,
                  lines: res.lines,
                  language: res.language,
                  loading: false,
                  error: null,
                }
              : t
          )
        );
      } catch (e) {
        if (fileRequests.current.get(path) !== request) return;
        setTabs((prev) =>
          prev.map((t) =>
            t.path === path
              ? {
                  ...t,
                  loading: false,
                  error: e instanceof Error ? e.message : String(e),
                }
              : t
          )
        );
      }
    },
    [repoPath, sessionId, browserRoot]
  );

  const refreshWorkspace = useCallback(() => {
    void loadTree();
    for (const tab of tabsRef.current) void readFile(tab.path);
  }, [loadTree, readFile]);

  useEffect(() => {
    refreshWorkspace();
  }, [refreshWorkspace, revision]);

  const openFile = useCallback((rawPath: string) => {
    const path = normalizeRepoFilePath(rawPath);
    if (!path) return;
    onSelectFile(path);
    setActiveTabPath(path);
    if (!fileRequests.current.has(path) || tabsRef.current.find(tab => tab.path === path)?.error) {
      void readFile(path);
    }
  }, [onSelectFile, readFile]);

  // React to activeFilePath or highlightRange?.nonce updates
  useEffect(() => {
    const target = activeFilePath ? normalizeRepoFilePath(activeFilePath) : null;
    if (target) {
      void openFile(target);
    }
  }, [activeFilePath, highlightRange?.nonce, openFile]);

  const handleCloseTab = (path: string) => {
    fileRequests.current.delete(path);
    const tabIndex = tabs.findIndex((t) => t.path === path);
    const nextTabs = tabs.filter((t) => t.path !== path);
    setTabs(nextTabs);

    if (activeTabPath === path || nextTabs.length === 0) {
      if (nextTabs.length === 0) {
        setActiveTabPath(null);
        onSelectFile(null);
      } else {
        const nextIndex = Math.min(Math.max(0, tabIndex), nextTabs.length - 1);
        const nextActive = nextTabs[nextIndex].path;
        setActiveTabPath(nextActive);
        onSelectFile(nextActive);
      }
    }
  };

  const activeHighlightRange =
    highlightRange &&
    activeTabPath &&
    normalizeRepoFilePath(highlightRange.path) === normalizeRepoFilePath(activeTabPath)
      ? highlightRange
      : null;

  const startExplorerResize = (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    const startX = e.clientX;
    const startWidth = explorerWidth;
    document.body.classList.add("is-resizing");

    const onMove = (ev: PointerEvent) => {
      const next = Math.min(380, Math.max(160, startWidth + (ev.clientX - startX)));
      setExplorerWidth(next);
    };

    const onUp = () => {
      document.body.classList.remove("is-resizing");
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  const handleDragOverWorkspace = (e: React.DragEvent) => {
    e.preventDefault();
    if (!isFolderModalOpen && !isDraggingFolder) {
      setIsDraggingFolder(true);
    }
  };

  const handleDragLeaveWorkspace = (e: React.DragEvent) => {
    if (e.currentTarget.contains(e.relatedTarget as Node)) return;
    setIsDraggingFolder(false);
  };

  const handleDropWorkspace = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDraggingFolder(false);
    if (isFolderModalOpen) return;
    setDroppedFolder(getDroppedFolder(e.dataTransfer));
    setIsFolderModalOpen(true);
  };

  const isUploaded = isUploadedRepo(repoPath);

  return (
    <div
      className={`code-workspace ${isFullscreen ? "fullscreen" : ""} ${isDraggingFolder ? "drag-over-active" : ""}`}
      aria-label="Code Workspace"
      onDragOver={handleDragOverWorkspace}
      onDragLeave={handleDragLeaveWorkspace}
      onDrop={handleDropWorkspace}
    >
      {isDraggingFolder && (
        <div className="workspace-drag-overlay" aria-hidden="true">
          <div className="drag-overlay-inner">
            <svg viewBox="0 0 24 24" width="40" height="40" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z" />
            </svg>
            <h3>Thả thư mục để xem trước</h3>
            <p>Kiểm tra danh sách tệp trước khi tải lên máy chủ.</p>
          </div>
        </div>
      )}

      <div className="workspace-top-bar">
        <div className="workspace-top-left">
          <button
            type="button"
            className={`top-icon-btn ${showExplorerSidebar ? "active" : ""}`}
            onClick={() => setShowExplorerSidebar((v) => !v)}
            title={showExplorerSidebar ? "Hide File Explorer" : "Show File Explorer"}
            aria-label="Toggle File Explorer"
          >
            <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
              <rect x="3" y="3" width="18" height="18" rx="2" fill="none" stroke="currentColor" strokeWidth="1.8" />
              <line x1="9" y1="3" x2="9" y2="21" stroke="currentColor" strokeWidth="1.8" />
            </svg>
          </button>
          <div className="workspace-heading">
            <span className="workspace-brand-pill">
              <span className="workspace-heading-dot" aria-hidden="true" />
              Code Workspace
            </span>
            {rootName && (
              <>
                <span className="workspace-title-sep" aria-hidden="true">/</span>
                <span className="workspace-repo-title" title={rootName}>
                  {rootName}
                </span>
              </>
            )}
          </div>
        </div>

        <div className="workspace-top-right">
          {isUploaded && (
            <button
              type="button"
              className="workspace-download"
              disabled={download === "saving"}
              onClick={() => {
                setDownload("saving");
                void api.downloadRepo(repoPath).then(() => setDownload("ready"), () => setDownload("failed"));
              }}
              title="Tải bản sao hiện tại dưới dạng ZIP"
              aria-label="Tải bản sao ZIP"
            >
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                <path d="M12 3v13m-5-5 5 5 5-5M4 15v5h16v-5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              ZIP
            </button>
          )}
          <button
            type="button"
            className="top-icon-btn open-folder-top-btn"
            onClick={() => setIsFolderModalOpen(true)}
            title="Open Folder (Browse local project / Drop folder)"
            aria-label="Open Folder"
          >
            <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
            </svg>
          </button>
          {onToggleFullscreen && (
            <button
              type="button"
              className={`top-icon-btn ${isFullscreen ? "active" : ""}`}
              onClick={onToggleFullscreen}
              title={isFullscreen ? "Exit Fullscreen (Esc)" : "Fullscreen"}
              aria-label={isFullscreen ? "Exit Fullscreen" : "Fullscreen"}
            >
              {isFullscreen ? (
                <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
                  <path
                    d="M8 3v3a2 2 0 0 1-2 2H3m18 0h-3a2 2 0 0 1-2-2V3m0 18v-3a2 2 0 0 1 2-2h3M3 16h3a2 2 0 0 1 2 2v3"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              ) : (
                <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
                  <path
                    d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              )}
            </button>
          )}
          {onCloseWorkspace && (
            <button
              type="button"
              className="top-icon-btn close-workspace-btn"
              onClick={onCloseWorkspace}
              title="Close Workspace"
              aria-label="Close Workspace"
            >
              <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
                <line x1="18" y1="6" x2="6" y2="18" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" />
                <line x1="6" y1="6" x2="18" y2="18" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" />
              </svg>
            </button>
          )}
        </div>
      </div>

      {download === "failed" && <p role="alert">Không thể tải bản sao ZIP. Vui lòng thử lại.</p>}
      <div className={`workspace-split ${showExplorerSidebar ? "has-explorer" : "no-explorer"}`}>
        {showExplorerSidebar && (
          <>
            <div className="explorer-pane" style={{ width: explorerWidth }}>
              <FileExplorer
                rootName={rootName}
                repoPath={repoPath}
                tree={tree}
                activeFilePath={activeTabPath}
                loading={treeLoading}
                error={treeError}
                onSelectFile={openFile}
                onRefresh={refreshWorkspace}
                onOpenFolder={() => setIsFolderModalOpen(true)}
                onClearFolder={onClearFolder}
              />
            </div>
            <div
              className="explorer-resizer"
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize File Explorer"
              onPointerDown={startExplorerResize}
              onDoubleClick={() => setExplorerWidth(224)}
            />
          </>
        )}

        {pendingDiff ? (
          <div className="workspace-diff-pane">
            <div className="workspace-diff-header">
              <span className="workspace-diff-title">{pendingDiff.title}</span>
              {onCloseDiff && (
                <button type="button" className="agy-action-btn" onClick={onCloseDiff}>
                  Quay lại Code Viewer
                </button>
              )}
            </div>
            <div className="workspace-diff-body">
              <DiffViewer diff={pendingDiff.diff} defaultMode="split" allowSplitToggle />
            </div>
          </div>
        ) : (
          <CodeViewer
            tabs={tabs}
            activeTabPath={activeTabPath}
            repoName={rootName}
            highlightRange={activeHighlightRange}
            onSelectTab={(path) => {
              setActiveTabPath(path);
              onSelectFile(path);
            }}
            onCloseTab={handleCloseTab}
            onEditFile={sessionId && canEdit ? setEditing : undefined}
            onOpenFolder={() => setIsFolderModalOpen(true)}
          />
        )}
      </div>

      {editing && sessionId && (
        <Suspense fallback={<span role="status">Loading editor…</span>}>
          <FileEditor
            file={editing}
            sessionId={sessionId}
            uploaded={isUploaded}
            browserRoot={browserRoot}
            onSaved={saved => {
              // A delayed refresh must not replace a successful save.
              fileRequests.current.set(saved.path, Symbol(saved.path));
              setTabs(current => current.map(tab => tab.path === saved.path ? saved : tab));
            }}
            onClose={reload => {
              setEditing(null);
              if (reload) void readFile(editing.path);
            }}
          />
        </Suspense>
      )}

      <OpenFolderModal
        isOpen={isFolderModalOpen}
        droppedFolder={droppedFolder}
        onOpenBrowserFolder={onOpenBrowserFolder}
        currentRepoPath={repoPath}
        hasActiveChat={hasActiveChat}
        onSelectRepo={(newPath, openInNewChat, signal) => onRepoChange?.(newPath, openInNewChat, signal)}
        onClose={() => {
          setIsFolderModalOpen(false);
          setDroppedFolder(null);
        }}
      />
    </div>
  );
}
