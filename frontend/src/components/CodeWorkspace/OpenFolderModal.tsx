import { useEffect, useRef, useState } from "react";
import * as api from "../../api";

interface OpenFolderModalProps {
  isOpen: boolean;
  currentRepoPath: string;
  hasActiveChat?: boolean;
  onSelectRepo: (newPath: string, openInNewChat: boolean) => void;
  onOpenBrowserFolder?: (openInNewChat: boolean) => Promise<void> | void;
  onCreateLocalBridge?: () => Promise<{ sessionId: string; token: string; command: string } | null>;
  onClose: () => void;
}

const RECENT_REPOS_STORAGE_KEY = "opencubex.recentRepos";

export function normalizeDisplayPath(repoPath: string): string {
  return repoPath.trim().replace(/\\/g, "/").replace(/\/+$/, "") || repoPath.trim();
}

export function getRecentRepos(): string[] {
  try {
    const raw = window.localStorage.getItem(RECENT_REPOS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const seen = new Set<string>();
    const normalized: string[] = [];
    for (const item of parsed) {
      if (typeof item !== "string" || !item.trim()) continue;
      const norm = normalizeDisplayPath(item);
      if (!seen.has(norm)) {
        seen.add(norm);
        normalized.push(norm);
      }
    }
    return normalized;
  } catch {
    return [];
  }
}

export function saveRecentRepo(repoPath: string) {
  const clean = normalizeDisplayPath(repoPath);
  if (!clean) return;
  try {
    const existing = getRecentRepos().filter((p) => p !== clean);
    const updated = [clean, ...existing].slice(0, 8);
    window.localStorage.setItem(RECENT_REPOS_STORAGE_KEY, JSON.stringify(updated));
  } catch {
    // Ignore storage errors
  }
}

export function removeRecentRepo(repoPath: string) {
  const clean = normalizeDisplayPath(repoPath);
  try {
    const updated = getRecentRepos().filter((p) => p !== clean);
    window.localStorage.setItem(RECENT_REPOS_STORAGE_KEY, JSON.stringify(updated));
  } catch {
    // Ignore storage errors
  }
}

export function OpenFolderModal({
  isOpen,
  currentRepoPath,
  hasActiveChat = false,
  onSelectRepo,
  onOpenBrowserFolder,
  onCreateLocalBridge,
  onClose,
}: OpenFolderModalProps) {
  const [folderPath, setFolderPath] = useState(currentRepoPath);
  const [targetMode, setTargetMode] = useState<"current" | "new">(hasActiveChat ? "new" : "current");
  const [isBrowsing, setIsBrowsing] = useState(false);
  const [browseError, setBrowseError] = useState<string | null>(null);
  const [recentRepos, setRecentRepos] = useState<string[]>([]);
  const [isDropActive, setIsDropActive] = useState(false);
  const [bridgeCmd, setBridgeCmd] = useState<string | null>(null);
  const [bridgeCopied, setBridgeCopied] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (isOpen) {
      setFolderPath(currentRepoPath ? normalizeDisplayPath(currentRepoPath) : "");
      setTargetMode(hasActiveChat ? "new" : "current");
      setBrowseError(null);
      setRecentRepos(getRecentRepos());
      setTimeout(() => {
        inputRef.current?.focus();
        inputRef.current?.select();
      }, 50);
    }
  }, [isOpen, currentRepoPath, hasActiveChat]);

  if (!isOpen) return null;

  const commitSelection = (path: string) => {
    saveRecentRepo(path);
    onSelectRepo(path, hasActiveChat ? targetMode === "new" : false);
    onClose();
  };

  const handleBrowse = async () => {
    setIsBrowsing(true);
    setBrowseError(null);
    try {
      const res = await api.browseRepoFolder(folderPath || currentRepoPath);
      if (res.path) {
        setFolderPath(res.path);
        commitSelection(res.path);
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      // Fallback to browser's File System Access API if backend route isn't loaded yet
      const win = window as unknown as {
        showDirectoryPicker?: () => Promise<{ name: string }>;
      };
      if (msg.includes("404") || msg.includes("Endpoint not found")) {
        if (typeof win.showDirectoryPicker === "function") {
          try {
            const dirHandle = await win.showDirectoryPicker();
            if (dirHandle?.name) {
              try {
                const resolved = await api.resolveRepoFolder({ name: dirHandle.name });
                if (resolved.path) {
                  setFolderPath(resolved.path);
                  commitSelection(resolved.path);
                  return;
                }
              } catch {
                // Fall back to folder name in input
              }
              setFolderPath(dirHandle.name);
              setBrowseError(
                `Selected "${dirHandle.name}". Restart backend to auto-resolve full OS path, or enter the full path above.`,
              );
              return;
            }
          } catch (pickerErr) {
            if (pickerErr instanceof Error && pickerErr.name === "AbortError") {
              return;
            }
          }
        }
        setBrowseError(
          "Backend server chưa được khởi động lại nên chưa có /api/repo/browse. Hãy tắt và chạy lại backend trên cổng 8000.",
        );
      } else {
        setBrowseError(msg);
      }
    } finally {
      setIsBrowsing(false);
    }
  };

  const handleSelectRecent = (path: string) => {
    setFolderPath(path);
    commitSelection(path);
  };

  const handleRemoveRecent = (e: React.MouseEvent, path: string) => {
    e.stopPropagation();
    removeRecentRepo(path);
    setRecentRepos((prev) => prev.filter((p) => p !== path));
  };

  const handleConfirm = () => {
    const trimmed = folderPath.trim();
    if (!trimmed) return;
    commitSelection(trimmed);
  };

  const handleDrop = async (e: React.DragEvent) => {
    e.preventDefault();
    setIsDropActive(false);
    setBrowseError(null);

    const items = e.dataTransfer.items;
    let droppedName = "";

    if (items && items.length > 0) {
      const item = items[0];
      const entry = (item as unknown as { webkitGetAsEntry?: () => { isDirectory: boolean; name: string } | null }).webkitGetAsEntry?.();
      if (entry) {
        droppedName = entry.name;
      }
    }

    if (!droppedName && e.dataTransfer.files.length > 0) {
      droppedName = e.dataTransfer.files[0].name;
    }

    if (droppedName) {
      try {
        const res = await api.resolveRepoFolder({ name: droppedName });
        if (res.path) {
          setFolderPath(res.path);
          commitSelection(res.path);
          return;
        }
      } catch {
        // Fallback below
      }
      setBrowseError(
        `Trình duyệt ẩn đường dẫn đầy đủ của thư mục "${droppedName}" khi kéo thả. Hãy bấm "Browse Local Folder" ở trên hoặc dán đường dẫn đầy đủ vào ô Folder Path.`,
      );
    }
  };

  return (
    <div
      className="modal-overlay open-folder-modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="open-folder-title"
      onClick={onClose}
    >
      <div
        className="modal-card open-folder-modal-card"
        onClick={(e) => e.stopPropagation()}
        onDragOver={(e) => {
          e.preventDefault();
          setIsDropActive(true);
        }}
        onDragLeave={() => setIsDropActive(false)}
        onDrop={handleDrop}
      >
        <header className="modal-header">
          <div className="open-folder-header-title">
            <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
            </svg>
            <h3 id="open-folder-title">Open Folder / Workspace</h3>
          </div>
          <button
            type="button"
            className="modal-close"
            onClick={onClose}
            aria-label="Close"
          >
            ✕
          </button>
        </header>

        <div className="modal-body open-folder-modal-body">
          {/* Step 1: Browse or Drop Folder */}
          <div className="open-folder-browse-section">
            <button
              type="button"
              className="btn-browse-primary"
              onClick={handleBrowse}
              disabled={isBrowsing}
            >
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z" />
              </svg>
              <span>{isBrowsing ? "Opening Folder Picker…" : "Browse Folder"}</span>
            </button>
            {onOpenBrowserFolder && (
              <button
                type="button"
                className="btn-ghost"
                onClick={async () => {
                  setBrowseError(null);
                  try {
                    await onOpenBrowserFolder(hasActiveChat ? targetMode === "new" : false);
                    onClose();
                  } catch (err) {
                    if (err instanceof Error && err.name === "AbortError") return;
                    setBrowseError(err instanceof Error ? err.message : String(err));
                  }
                }}
                title="Mở thư mục trực tiếp qua trình duyệt (Hybrid Web Mode)"
              >
                Browser Folder (Hybrid)
              </button>
            )}
            {onCreateLocalBridge && (
              <button
                type="button"
                className="btn-ghost"
                onClick={async () => {
                  setBrowseError(null);
                  setBridgeCopied(false);
                  try {
                    const info = await onCreateLocalBridge();
                    if (info) setBridgeCmd(info.command);
                  } catch (err) {
                    setBrowseError(err instanceof Error ? err.message : String(err));
                  }
                }}
                title="Tạo lệnh Local Bridge 1 dòng để chạy pytest / BugFixAgent từ xa"
              >
                Local Bridge CLI
              </button>
            )}
          </div>

          {bridgeCmd && (
            <div className="hybrid-bridge-box">
              <div className="hybrid-bridge-head">
                <span>Chạy lệnh này trong thư mục dự án trên máy bạn (để chạy pytest / fix bug từ xa):</span>
                <button
                  type="button"
                  className="btn-ghost"
                  onClick={() => {
                    void navigator.clipboard?.writeText(bridgeCmd);
                    setBridgeCopied(true);
                  }}
                >
                  {bridgeCopied ? "Đã copy!" : "Copy lệnh"}
                </button>
              </div>
              <code className="hybrid-bridge-cmd">{bridgeCmd}</code>
            </div>
          )}

          <div
            className={`open-folder-dropzone ${isDropActive ? "drag-over" : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              e.stopPropagation();
              setIsDropActive(true);
            }}
            onDragLeave={(e) => {
              e.stopPropagation();
              setIsDropActive(false);
            }}
            onDrop={handleDrop}
          >
            <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
              <path d="M7 16a4 4 0 0 1-.88-7.903A5 5 0 1 1 15.9 6L16 6a5 5 0 0 1 1 9.9M15 13l-3-3m0 0l-3 3m3-3v12" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            <p>Drag and drop a project folder here</p>
          </div>

          {browseError && (
            <div className="modal-error-banner" role="alert">
              {browseError}
            </div>
          )}

          <span className="open-folder-or-divider">or enter path directly</span>

          {/* Direct Path Input */}
          <div className="open-folder-input-group">
            <label htmlFor="repo-path-input">Folder Path</label>
            <div className="input-with-clear">
              <input
                id="repo-path-input"
                ref={inputRef}
                type="text"
                className="input-text"
                placeholder="e.g. D:/Project/my-app or ./backend"
                value={folderPath}
                onChange={(e) => setFolderPath(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    handleConfirm();
                  } else if (e.key === "Escape") {
                    onClose();
                  }
                }}
                spellCheck={false}
              />
              {folderPath && (
                <button
                  type="button"
                  className="input-clear-btn"
                  onClick={() => setFolderPath("")}
                  title="Clear"
                  aria-label="Clear path"
                >
                  ✕
                </button>
              )}
            </div>
          </div>

          {/* Quick Presets */}
          <div className="open-folder-presets">
            <span className="presets-label">Quick Presets:</span>
            <button
              type="button"
              className="preset-chip"
              onClick={() => {
                setFolderPath(".");
                handleSelectRecent(".");
              }}
            >
              Current Root (.)
            </button>
            <button
              type="button"
              className="preset-chip"
              onClick={() => {
                const sample = "tests/fixtures/sample_repo";
                setFolderPath(sample);
                handleSelectRecent(sample);
              }}
            >
              Sample Repo
            </button>
          </div>

          {/* Recent Repositories */}
          {recentRepos.length > 0 && (
            <div className="open-folder-recents">
              <span className="recents-header">Recent Folders</span>
              <div className="recents-list">
                {recentRepos.map((path) => (
                  <div
                    key={path}
                    className="recent-item"
                    onClick={() => handleSelectRecent(path)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") handleSelectRecent(path);
                    }}
                  >
                    <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                      <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
                    </svg>
                    <span className="recent-path" title={path}>
                      {path}
                    </span>
                    <button
                      type="button"
                      className="recent-remove-btn"
                      title="Remove from recents"
                      aria-label="Remove from recents"
                      onClick={(e) => handleRemoveRecent(e, path)}
                    >
                      ✕
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Step 2: Action Mode (when an active chat exists) */}
          {hasActiveChat && (
            <div className="open-folder-mode-picker" role="radiogroup" aria-label="Folder action">
              <button
                type="button"
                role="radio"
                aria-checked={targetMode === "current"}
                className={`open-folder-mode-option ${targetMode === "current" ? "active" : ""}`}
                onClick={() => setTargetMode("current")}
              >
                <span className="mode-radio-dot" />
                <span className="mode-text">
                  <strong>Thay folder ở chat hiện tại</strong>
                  <small>Giữ đoạn chat đang mở và đổi workspace</small>
                </span>
              </button>
              <button
                type="button"
                role="radio"
                aria-checked={targetMode === "new"}
                className={`open-folder-mode-option ${targetMode === "new" ? "active" : ""}`}
                onClick={() => setTargetMode("new")}
              >
                <span className="mode-radio-dot" />
                <span className="mode-text">
                  <strong>Mở đoạn chat mới</strong>
                  <small>Tạo phiên chat độc lập với folder này</small>
                </span>
              </button>
            </div>
          )}
        </div>

        <footer className="modal-footer">
          <button type="button" className="btn-cancel" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn-confirm"
            onClick={handleConfirm}
            disabled={!folderPath.trim() || isBrowsing}
          >
            Open Folder
          </button>
        </footer>
      </div>
    </div>
  );
}
