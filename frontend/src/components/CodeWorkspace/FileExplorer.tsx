import { useMemo, useState } from "react";
import type { FileNode } from "../../types";

interface Props {
  rootName: string;
  repoPath: string;
  tree: FileNode[];
  activeFilePath: string | null;
  loading: boolean;
  error: string | null;
  onSelectFile: (path: string) => void;
  onRefresh: () => void;
  onOpenFolder?: () => void;
  onClearFolder?: () => void;
}

export function FileExplorer({
  rootName,
  repoPath,
  tree,
  activeFilePath,
  loading,
  error,
  onSelectFile,
  onRefresh,
  onOpenFolder,
  onClearFolder,
}: Props) {
  const [filter, setFilter] = useState("");
  const [expandedPaths, setExpandedPaths] = useState<Set<string>>(() => {
    // By default expand top-level folders
    const initial = new Set<string>();
    for (const node of tree) {
      if (node.type === "directory") {
        initial.add(node.path);
      }
    }
    return initial;
  });

  const toggleFolder = (path: string) => {
    setExpandedPaths((prev) => {
      const next = new Set(prev);
      if (next.has(path)) {
        next.delete(path);
      } else {
        next.add(path);
      }
      return next;
    });
  };

  const collapseAll = () => {
    setExpandedPaths(new Set());
  };

  const expandAll = () => {
    const all = new Set<string>();
    const collect = (nodes: FileNode[]) => {
      for (const n of nodes) {
        if (n.type === "directory") {
          all.add(n.path);
          if (n.children) collect(n.children);
        }
      }
    };
    collect(tree);
    setExpandedPaths(all);
  };

  // Filter tree recursively
  const filteredTree = useMemo(() => {
    if (!filter.trim()) return tree;
    const q = filter.trim().toLowerCase();

    function filterNodes(nodes: FileNode[]): FileNode[] {
      const result: FileNode[] = [];
      for (const node of nodes) {
        if (node.type === "directory") {
          const children = filterNodes(node.children ?? []);
          if (children.length > 0 || node.name.toLowerCase().includes(q)) {
            result.push({ ...node, children });
          }
        } else if (node.name.toLowerCase().includes(q) || node.path.toLowerCase().includes(q)) {
          result.push(node);
        }
      }
      return result;
    }

    return filterNodes(tree);
  }, [tree, filter]);

  return (
    <aside className="file-explorer" aria-label="File Explorer">
      <div className="explorer-header">
        <div className="explorer-title-row">
          <span className="explorer-section-title">EXPLORER</span>
          <div className="explorer-actions">
            {onOpenFolder && (
              <button
                type="button"
                className="action-btn"
                title="Open folder / workspace…"
                aria-label="Open folder"
                onClick={onOpenFolder}
              >
                <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
                </svg>
              </button>
            )}
            <button
              type="button"
              className="action-btn"
              title="Refresh files"
              aria-label="Refresh files"
              onClick={onRefresh}
            >
              <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
                <path
                  d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </button>
            <button
              type="button"
              className="action-btn"
              title="Collapse all folders"
              aria-label="Collapse all folders"
              onClick={collapseAll}
            >
              <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
                <path
                  d="M4 8l4-4 4 4M12 4v12M20 16l-4 4-4-4M16 20V8"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </button>
            <button
              type="button"
              className="action-btn"
              title="Expand all folders"
              aria-label="Expand all folders"
              onClick={expandAll}
            >
              <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
                <path
                  d="M8 4l4 4 4-4M12 8v12M16 20l-4-4-4 4"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </button>
          </div>
        </div>

        {repoPath.trim() && (
          <div className="explorer-repo-banner" title={repoPath}>
            <svg viewBox="0 0 24 24" width="14" height="14" className="repo-icon" aria-hidden="true">
              <path
                d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinejoin="round"
              />
            </svg>
            <span className="repo-root-name">{rootName || repoPath}</span>
            {onClearFolder && (
              <button
                type="button"
                className="explorer-clear-folder-btn"
                onClick={onClearFolder}
                title="Close opened folder"
                aria-label="Close opened folder"
              >
                ×
              </button>
            )}
          </div>
        )}

        <div className="explorer-filter-box">
          <svg viewBox="0 0 24 24" width="12" height="12" className="filter-icon" aria-hidden="true">
            <circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" strokeWidth="2" />
            <path d="M16 16l4.5 4.5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          </svg>
          <input
            type="text"
            className="filter-input"
            placeholder="Filter files…"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            spellCheck={false}
          />
          {filter && (
            <button
              type="button"
              className="clear-filter-btn"
              onClick={() => setFilter("")}
              aria-label="Clear filter"
            >
              ×
            </button>
          )}
        </div>
      </div>

      <div className="explorer-tree-body">
        {loading && (
          <div className="explorer-status-message">
            <span className="spinner" /> Loading repository…
          </div>
        )}
        {error && !loading && (
          <div className="explorer-error-message" role="alert">
            <p>Failed to load files</p>
            <small>{error}</small>
          </div>
        )}
        {!loading && !error && filteredTree.length === 0 && repoPath.trim() && (
          <div className="explorer-empty-message">
            <p>{filter ? "No matching files" : "No files found"}</p>
          </div>
        )}
        {!loading && !error && filteredTree.length > 0 && (
          <div className="tree-list" role="tree">
            {filteredTree.map((node) => (
              <TreeNodeItem
                key={node.path}
                node={node}
                level={0}
                expandedPaths={expandedPaths}
                activeFilePath={activeFilePath}
                onToggleFolder={toggleFolder}
                onSelectFile={onSelectFile}
              />
            ))}
          </div>
        )}
      </div>
    </aside>
  );
}

interface TreeNodeProps {
  node: FileNode;
  level: number;
  expandedPaths: Set<string>;
  activeFilePath: string | null;
  onToggleFolder: (path: string) => void;
  onSelectFile: (path: string) => void;
}

function TreeNodeItem({
  node,
  level,
  expandedPaths,
  activeFilePath,
  onToggleFolder,
  onSelectFile,
}: TreeNodeProps) {
  const isDir = node.type === "directory";
  const isExpanded = expandedPaths.has(node.path);
  const isActive = activeFilePath === node.path;

  if (isDir) {
    return (
      <div className="tree-item-group" role="treeitem" aria-expanded={isExpanded}>
        <div
          className="tree-row tree-folder"
          style={{ paddingLeft: `${8 + level * 14}px` }}
          onClick={() => onToggleFolder(node.path)}
          title={node.path}
        >
          <span className={`chevron ${isExpanded ? "open" : ""}`} aria-hidden="true">
            <svg viewBox="0 0 24 24" width="12" height="12">
              <path
                d="M9 6l6 6-6 6"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.5"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </span>
          <span className="folder-icon" aria-hidden="true">
            {isExpanded ? (
              <svg viewBox="0 0 24 24" width="15" height="15" fill="#f59e0b">
                <path d="M2 6a2 2 0 012-2h4l2 2h10a2 2 0 012 2v2H2V6z" />
                <path d="M2 10h20l-2 9H4l-2-9z" fill="#fbbf24" opacity="0.95" />
              </svg>
            ) : (
              <svg viewBox="0 0 24 24" width="15" height="15" fill="#f59e0b">
                <path d="M2 6a2 2 0 012-2h4l2 2h10a2 2 0 012 2v10a2 2 0 01-2 2H4a2 2 0 01-2-2V6z" />
              </svg>
            )}
          </span>
          <span className="node-label folder-label">{node.name}</span>
        </div>
        {isExpanded && node.children && (
          <div className="tree-children">
            {node.children.map((child) => (
              <TreeNodeItem
                key={child.path}
                node={child}
                level={level + 1}
                expandedPaths={expandedPaths}
                activeFilePath={activeFilePath}
                onToggleFolder={onToggleFolder}
                onSelectFile={onSelectFile}
              />
            ))}
          </div>
        )}
      </div>
    );
  }

  return (
    <div
      className={`tree-row tree-file ${isActive ? "active" : ""}`}
      style={{ paddingLeft: `${8 + level * 14 + 14}px` }}
      onClick={() => onSelectFile(node.path)}
      title={node.path}
      role="treeitem"
      aria-selected={isActive}
    >
      <FileIcon fileName={node.name} />
      <span className="node-label file-label">{node.name}</span>
    </div>
  );
}

export function FileIcon({ fileName }: { fileName: string }) {
  const ext = fileName.includes(".") ? fileName.slice(fileName.lastIndexOf(".")).toLowerCase() : "";

  const iconProps = {
    viewBox: "0 0 24 24",
    width: 15,
    height: 15,
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.9,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true,
  };

  if (ext === ".py") {
    return (
      <span className="file-svg-icon lang-py" title="Python">
        <svg {...iconProps}>
          <path d="M12 3c-2.8 0-4 1.2-4 3v2h4v1H6c-1.8 0-3 1.3-3 4s1.2 4 3 4h2v-2c0-1.7 1.3-3 3-3h4c1.5 0 2.5-1 2.5-2.5V6c0-1.8-1.2-3-3.5-3H12z" />
          <path d="M12 21c2.8 0 4-1.2 4-3v-2h-4v-1h6c1.8 0 3-1.3 3-4s-1.2-4-3-4h-2v2c0 1.7-1.3 3-3 3H9c-1.5 0-2.5 1-2.5 2.5V18c0 1.8 1.2 3 3.5 3H12z" opacity="0.65" />
        </svg>
      </span>
    );
  }
  if (ext === ".cs") {
    return (
      <span className="file-svg-icon lang-cs" title="C#">
        <svg {...iconProps}>
          <path d="M10 8a4 4 0 1 0 0 8" />
          <path d="M15 8v8M19 8v8M13.5 10.5h7M13.5 13.5h7" />
        </svg>
      </span>
    );
  }
  if (ext === ".ps1" || ext === ".sh" || ext === ".bash") {
    return (
      <span className="file-svg-icon lang-shell" title="Script">
        <svg {...iconProps}>
          <polyline points="4 17 10 11 4 5" />
          <line x1="12" y1="19" x2="20" y2="19" />
        </svg>
      </span>
    );
  }
  if (ext === ".xml" || ext === ".config" || ext === ".csproj" || ext === ".html" || ext === ".htm") {
    return (
      <span className="file-svg-icon lang-markup" title="Markup / Config">
        <svg {...iconProps}>
          <polyline points="8 7 3 12 8 17" />
          <polyline points="16 7 21 12 16 17" />
          <line x1="13.5" y1="5" x2="10.5" y2="19" />
        </svg>
      </span>
    );
  }
  if (ext === ".json" || ext === ".toml" || ext === ".yaml" || ext === ".yml") {
    return (
      <span className="file-svg-icon lang-data" title="Config / Data">
        <svg {...iconProps}>
          <path d="M8 4H7a2 2 0 0 0-2 2v4a2 2 0 0 1-2 2 2 2 0 0 1 2 2v4a2 2 0 0 0 2 2h1" />
          <path d="M16 4h1a2 2 0 0 1 2 2v4a2 2 0 0 0 2 2 2 2 0 0 0-2 2v4a2 2 0 0 1-2 2h-1" />
        </svg>
      </span>
    );
  }
  if (ext === ".md") {
    return (
      <span className="file-svg-icon lang-md" title="Markdown">
        <svg {...iconProps}>
          <path d="M4 17V7l4 4 4-4v10" />
          <path d="M18 7v10m0 0l-3-3m3 3l3-3" />
        </svg>
      </span>
    );
  }
  if (ext === ".ts" || ext === ".tsx" || ext === ".js" || ext === ".jsx") {
    return (
      <span className={`file-svg-icon ${ext.startsWith(".ts") ? "lang-ts" : "lang-js"}`} title="Script">
        <svg {...iconProps}>
          <polyline points="16 18 22 12 16 6" />
          <polyline points="8 6 2 12 8 18" />
        </svg>
      </span>
    );
  }
  if (ext === ".css" || ext === ".scss") {
    return (
      <span className="file-svg-icon lang-css" title="Stylesheet">
        <svg {...iconProps}>
          <line x1="5" y1="9" x2="19" y2="9" />
          <line x1="5" y1="15" x2="19" y2="15" />
          <line x1="10" y1="4" x2="8" y2="20" />
          <line x1="16" y1="4" x2="14" y2="20" />
        </svg>
      </span>
    );
  }

  return (
    <span className="file-svg-icon lang-generic" title="File">
      <svg {...iconProps}>
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
        <polyline points="14 2 14 8 20 8" />
      </svg>
    </span>
  );
}

