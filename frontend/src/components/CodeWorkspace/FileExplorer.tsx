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
          <span className="repo-root-name">{rootName || "Workspace"}</span>
        </div>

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
        {!loading && !error && filteredTree.length === 0 && (
          <div className="explorer-empty-message">
            {filter ? "No matching files" : "No files found"}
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

  if (ext === ".py") {
    return (
      <span className="file-badge py" title="Python">
        PY
      </span>
    );
  }
  if (ext === ".json") {
    return (
      <span className="file-badge json" title="JSON">
        {"{}"}
      </span>
    );
  }
  if (ext === ".md") {
    return (
      <span className="file-badge md" title="Markdown">
        MD
      </span>
    );
  }
  if (ext === ".ts" || ext === ".tsx") {
    return (
      <span className="file-badge ts" title="TypeScript">
        TS
      </span>
    );
  }
  if (ext === ".js" || ext === ".jsx") {
    return (
      <span className="file-badge js" title="JavaScript">
        JS
      </span>
    );
  }
  if (ext === ".css") {
    return (
      <span className="file-badge css" title="CSS">
        #
      </span>
    );
  }
  if (ext === ".html") {
    return (
      <span className="file-badge html" title="HTML">
        &lt;&gt;
      </span>
    );
  }

  return (
    <span className="file-badge generic" title="File">
      <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
        <polyline points="14 2 14 8 20 8" />
      </svg>
    </span>
  );
}

