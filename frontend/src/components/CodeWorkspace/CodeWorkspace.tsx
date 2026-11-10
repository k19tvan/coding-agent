import { useCallback, useEffect, useRef, useState } from "react";
import * as api from "../../api";
import type { FileNode, LineRange, OpenFileTab } from "../../types";
import { CodeViewer } from "./CodeViewer";
import { FileExplorer } from "./FileExplorer";

export interface CodeWorkspaceProps {
  repoPath: string;
  activeFilePath: string | null;
  highlightRange?: LineRange | null;
  onSelectFile: (path: string | null) => void;
  onCloseWorkspace?: () => void;
}

const normalizeRepoFilePath = (rawPath: string): string =>
  rawPath.trim().replace(/\\/g, "/").replace(/^(?:\.\/+|\/+)/, "");

export function CodeWorkspace({
  repoPath,
  activeFilePath,
  highlightRange = null,
  onSelectFile,
  onCloseWorkspace,
}: CodeWorkspaceProps) {
  const [tree, setTree] = useState<FileNode[]>([]);
  const [rootName, setRootName] = useState("");
  const [treeLoading, setTreeLoading] = useState(false);
  const [treeError, setTreeError] = useState<string | null>(null);

  const [tabs, setTabs] = useState<OpenFileTab[]>([]);
  const [activeTabPath, setActiveTabPath] = useState<string | null>(null);
  const [showExplorerSidebar, setShowExplorerSidebar] = useState(true);

  const tabsRef = useRef<OpenFileTab[]>(tabs);
  tabsRef.current = tabs;

  const prevRepoPathRef = useRef<string>(repoPath.trim());

  // Reset open tabs and selection when repoPath changes
  useEffect(() => {
    const normalizedRepo = repoPath.trim();
    if (prevRepoPathRef.current !== normalizedRepo) {
      prevRepoPathRef.current = normalizedRepo;
      setTabs([]);
      setActiveTabPath(null);
      onSelectFile(null);
    }
  }, [repoPath, onSelectFile]);

  // Load tree
  const loadTree = useCallback(async () => {
    setTreeLoading(true);
    setTreeError(null);
    try {
      const res = await api.getRepoTree(repoPath);
      setTree(res.tree);
      setRootName(res.root_name);
    } catch (e) {
      setTreeError(e instanceof Error ? e.message : String(e));
    } finally {
      setTreeLoading(false);
    }
  }, [repoPath]);

  useEffect(() => {
    void loadTree();
  }, [loadTree]);

  // Open file helper
  const openFile = useCallback(
    async (rawPath: string) => {
      const path = normalizeRepoFilePath(rawPath);
      if (!path) return;

      onSelectFile(path);
      setActiveTabPath(path);

      // Check if already loaded
      const existing = tabsRef.current.find((t) => t.path === path);
      if (existing && existing.content !== undefined && !existing.error) {
        return;
      }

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
        const res = await api.getRepoFile(path, repoPath);
        setTabs((prev) =>
          prev.map((t) =>
            t.path === path
              ? {
                  ...t,
                  content: res.content,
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
    [repoPath, onSelectFile]
  );

  // React to activeFilePath or highlightRange?.nonce updates
  useEffect(() => {
    const target = activeFilePath ? normalizeRepoFilePath(activeFilePath) : null;
    if (target) {
      void openFile(target);
    }
  }, [activeFilePath, highlightRange?.nonce, openFile]);

  const handleCloseTab = (path: string) => {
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

  return (
    <div className="code-workspace" aria-label="Code Workspace">
      <div className="workspace-top-bar">
        <div className="workspace-top-left">
          <button
            type="button"
            className={`top-icon-btn ${showExplorerSidebar ? "active" : ""}`}
            onClick={() => setShowExplorerSidebar((v) => !v)}
            title={showExplorerSidebar ? "Hide File Explorer" : "Show File Explorer"}
            aria-label="Toggle File Explorer"
          >
            <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
              <rect x="3" y="3" width="18" height="18" rx="3" fill="none" stroke="currentColor" strokeWidth="2" />
              <line x1="9" y1="3" x2="9" y2="21" stroke="currentColor" strokeWidth="2" />
            </svg>
          </button>
          <span className="workspace-heading">Code Workspace</span>
        </div>

        <div className="workspace-top-right">
          {onCloseWorkspace && (
            <button
              type="button"
              className="top-icon-btn close-workspace-btn"
              onClick={onCloseWorkspace}
              title="Close Workspace"
              aria-label="Close Workspace"
            >
              <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
                <line x1="18" y1="6" x2="6" y2="18" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
                <line x1="6" y1="6" x2="18" y2="18" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
              </svg>
            </button>
          )}
        </div>
      </div>

      <div className={`workspace-split ${showExplorerSidebar ? "has-explorer" : "no-explorer"}`}>
        {showExplorerSidebar && (
          <FileExplorer
            rootName={rootName}
            repoPath={repoPath}
            tree={tree}
            activeFilePath={activeTabPath}
            loading={treeLoading}
            error={treeError}
            onSelectFile={openFile}
            onRefresh={loadTree}
          />
        )}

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
        />
      </div>
    </div>
  );
}
