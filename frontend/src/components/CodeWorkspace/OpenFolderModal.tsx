import { useEffect, useRef, useState } from "react";
import * as api from "../../api";
import { accountStorageKey, useAccount, workspaceStorage } from "../../authContext";
import { getDroppedFolder, prepareFolder, type FolderUpload } from "../../repoUpload";

interface OpenFolderModalProps {
  isOpen: boolean;
  currentRepoPath: string;
  droppedFolder?: FileSystemDirectoryEntry | null;
  hasActiveChat?: boolean;
  onSelectRepo: (newPath: string, openInNewChat: boolean, signal: AbortSignal) => Promise<void> | void;
  onOpenBrowserFolder?: (openInNewChat: boolean, signal: AbortSignal) => Promise<void> | void;
  onCreateLocalBridge?: (signal: AbortSignal) => Promise<{ sessionId: string; token: string; command: string } | null>;
  onClose: () => void;
}

const RECENT_REPOS_STORAGE_KEY = "opencubex.recentRepos";

export function normalizeDisplayPath(repoPath: string): string {
  return repoPath.trim().replace(/\\/g, "/").replace(/\/+$/, "") || repoPath.trim();
}

export function getRecentRepos(): string[] {
  try {
    const raw = workspaceStorage().getItem(accountStorageKey(RECENT_REPOS_STORAGE_KEY));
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
    workspaceStorage().setItem(accountStorageKey(RECENT_REPOS_STORAGE_KEY), JSON.stringify(updated));
  } catch {
    // Ignore storage errors
  }
}

export function removeRecentRepo(repoPath: string) {
  const clean = normalizeDisplayPath(repoPath);
  try {
    const updated = getRecentRepos().filter((p) => p !== clean);
    workspaceStorage().setItem(accountStorageKey(RECENT_REPOS_STORAGE_KEY), JSON.stringify(updated));
  } catch {
    // Ignore storage errors
  }
}

export function OpenFolderModal({
  isOpen,
  currentRepoPath,
  droppedFolder,
  hasActiveChat = false,
  onSelectRepo,
  onOpenBrowserFolder,
  onCreateLocalBridge,
  onClose,
}: OpenFolderModalProps) {
  const account = useAccount();
  const starterPath = account?.starterPath;
  const [folderPath, setFolderPath] = useState(currentRepoPath);
  const [targetMode, setTargetMode] = useState<"current" | "new">(hasActiveChat ? "new" : "current");
  const [isBrowsing, setIsBrowsing] = useState(false);
  const [browseError, setBrowseError] = useState<string | null>(null);
  const [recentRepos, setRecentRepos] = useState<string[]>([]);
  const [isDropActive, setIsDropActive] = useState(false);
  const [bridgeCmd, setBridgeCmd] = useState<string | null>(null);
  const [bridgeCopied, setBridgeCopied] = useState(false);
  const pickerRef = useRef<HTMLInputElement>(null);
  const [draft, setDraft] = useState<FolderUpload | null>(null);
  const [uploaded, setUploaded] = useState<api.UploadedRepo | null>(null);
  const [status, setStatus] = useState("");
  const [percent, setPercent] = useState<number | null>(null);
  const isLocalHost = !account && ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);

  useEffect(() => {
    if (isOpen) {
      setFolderPath(currentRepoPath ? normalizeDisplayPath(currentRepoPath) : "");
      setTargetMode(hasActiveChat ? "new" : "current");
      setBrowseError(null);
      setRecentRepos(getRecentRepos());
    }
  }, [isOpen, currentRepoPath, hasActiveChat]);

  const operation = useRef<AbortController | null>(null);
  useEffect(() => {
    setIsBrowsing(false);
    setBridgeCmd(null);
    setBridgeCopied(false);
    setUploaded(null);
    setIsDropActive(false);
    setDraft(null);
    setStatus("");
    setPercent(null);
    return () => {
      operation.current?.abort();
      operation.current = null;
    };
  }, [isOpen]);

  const close = () => {
    operation.current?.abort();
    operation.current = null;
    onClose();
  };

  const runSelection = async (action: (signal: AbortSignal) => Promise<void>) => {
    if (operation.current) return;
    const controller = new AbortController();
    operation.current = controller;
    setIsBrowsing(true);
    setBrowseError(null);
    try {
      await action(controller.signal);
    } catch (err) {
      if (!controller.signal.aborted) setBrowseError(err instanceof Error ? err.message : String(err));
    } finally {
      if (operation.current === controller) {
        operation.current = null;
        setIsBrowsing(false);
        setStatus("");
        setPercent(null);
      }
    }
  };

  const scan = (source: File[] | FileSystemDirectoryEntry) => runSelection(async signal => {
    setBridgeCmd(null);
    setDraft(null);
    setStatus("Đang kiểm tra tệp trên máy…");
    try {
      const plan = await prepareFolder(source, signal, n => setStatus(`Đã kiểm tra ${n} mục…`));
      if (!signal.aborted) setDraft(plan);
    } catch (error) {
      if (error instanceof DOMException) throw new Error("Không đọc được thư mục. Hãy chọn lại và cho phép trình duyệt đọc tệp.");
      throw error;
    }
  });

  useEffect(() => {
    if (isOpen && droppedFolder) void scan(droppedFolder);
  }, [isOpen, droppedFolder]);

  if (!isOpen) return null;

  const openCopy = async (result: api.UploadedRepo, signal: AbortSignal) => {
    // A fresh chat keeps the previous workspace and its pending approvals separate.
    setStatus("Đang mở cuộc trò chuyện…");
    await onSelectRepo(result.repo_path, true, signal);
    if (!signal.aborted) onClose();
  };

  const upload = () => runSelection(async signal => {
    if (!draft) return;
    setStatus("Đang tải thư mục…");
    setPercent(0);
    const result = await api.uploadRepo(draft, signal, n => {
      setPercent(n);
      setStatus(n === 100 ? "Đang tạo bản sao trên máy chủ…" : `Đang tải lên ${n}%`);
    });
    if (signal.aborted) return;
    saveRecentRepo(result.repo_path);
    setDraft(null);
    setUploaded(result);
    if (!result.skipped) await openCopy(result, signal);
  });

  const selectPath = async (path: string, signal: AbortSignal) => {
    if (signal.aborted) return;
    await onSelectRepo(path, hasActiveChat && targetMode === "new", signal);
    if (!signal.aborted) onClose();
  };
  const commitSelection = (path: string) => runSelection(signal => selectPath(path, signal));

  const handleBrowse = () => runSelection(async signal => {
    setBridgeCmd(null);
    if (isLocalHost) {
      let pickedPath: string | null = null;
      try {
        const res = await api.browseRepoFolder(folderPath || currentRepoPath);
        pickedPath = res.path ?? null;
      } catch (localErr) {
        if (!onOpenBrowserFolder && !onCreateLocalBridge) throw localErr;
      }
      if (signal.aborted) return;
      if (pickedPath) {
        setFolderPath(pickedPath);
        await selectPath(pickedPath, signal);
        return;
      }
    }

    if (signal.aborted) return;
    if (onOpenBrowserFolder) {
      try {
        await onOpenBrowserFolder(hasActiveChat ? targetMode === "new" : false, signal);
        if (!signal.aborted) onClose();
        return;
      } catch (pickerErr) {
        if (pickerErr instanceof Error && pickerErr.name === "AbortError") {
          return;
        }
        if (!onCreateLocalBridge) throw pickerErr;
      }
    }

    if (!signal.aborted && onCreateLocalBridge) {
      const info = await onCreateLocalBridge(signal);
      if (info && !signal.aborted) {
        setBridgeCmd(info.command);
        return;
      }
    }
  });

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

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDropActive(false);
    if (isBrowsing || uploaded) return;
    const dir = getDroppedFolder(e.dataTransfer);
    if (dir) void scan(dir);
    else setBrowseError("Hãy thả một thư mục hoặc bấm Chọn thư mục từ máy.");
  };

  return (
    <div
      className="modal-overlay open-folder-modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="open-folder-title"
      onKeyDown={e => { if (e.key === "Escape") close(); }}
      onClick={close}
    >
      <div
        className="modal-card open-folder-modal-card"
        onClick={(e) => e.stopPropagation()}
        onDragOver={(e) => {
          e.preventDefault();
          e.stopPropagation();
          if (!isBrowsing && !uploaded) setIsDropActive(true);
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
            onClick={close}
            aria-label="Close"
          >
            ✕
          </button>
        </header>

        <div className="modal-body open-folder-modal-body">
          {browseError && (
            <div className="modal-error-banner" role="alert">{browseError}</div>
          )}
          {status && (
            <div className="upload-status" role="status">
              <span>{status}</span>
              <progress aria-label="Tiến trình tải thư mục" max={100} value={percent ?? undefined} />
            </div>
          )}
          {uploaded ? (
            <section className="upload-preview" role="status">
              <strong>{uploaded.name}</strong>
              <p>Máy chủ đã lưu {uploaded.file_count} tệp.{uploaded.skipped > 0 && ` Bộ lọc trên máy chủ đã loại thêm ${uploaded.skipped} tệp.`}</p>
            </section>
          ) : draft ? (
            <section className="upload-preview" aria-label="Xác nhận tải thư mục">
              <strong>{draft.name}</strong>
              <p>{draft.files.length} tệp · {draft.bytes.toLocaleString("vi-VN")} byte</p>
              {draft.skipped > 0 && <p>Đã bỏ qua {draft.skipped} mục khi lọc tệp nhạy cảm, tệp quá lớn và dữ liệu ngoài mã nguồn.</p>}
              <details>
                <summary>Xem danh sách tệp sẽ gửi</summary>
                <pre>{draft.files.map(file => file.path).join("\n")}</pre>
              </details>
              <p className="upload-privacy">
                {account
                  ? "Bản sao và lịch sử trò chuyện được lưu theo tài khoản. Đăng nhập lại để tiếp tục làm việc. "
                  : "Bản sao lưu trên máy chủ dùng chung. Người có quyền truy cập có thể xem mã. "}
                Khi bạn hỏi về dự án, hệ thống gửi nội dung các tệp đọc được đến mô hình đã cấu hình.
                Hãy loại bỏ thông tin nhạy cảm trước khi tải lên. Mọi thay đổi chỉ áp dụng cho bản sao.
              </p>
              <p>Thư mục sẽ mở trong chat mới. Dùng nút ZIP trong Code Workspace để tải bản đã sửa.</p>
            </section>
          ) : !status && (
            <>
              {/* Quick Presets */}
              <div className="open-folder-presets">
                <span className="presets-label">Mở nhanh</span>
                {isLocalHost && <button
                  type="button"
                  className="preset-chip"
                  disabled={isBrowsing}
                  onClick={() => handleSelectRecent(".")}
                >
                  Current Root (.)
                </button>}
                {starterPath && (
                  <button
                    type="button"
                    className="preset-chip starter-folder"
                    disabled={isBrowsing}
                    onClick={() => handleSelectRecent(starterPath)}
                  >
                    demo-2 · Sim2Real
                  </button>
                )}
                <button
                  type="button"
                  className="preset-chip"
                  disabled={isBrowsing}
                  onClick={() => handleSelectRecent("tests/fixtures/sample_repo")}
                >
                  Sample Repo
                </button>
              </div>

              <div className={`open-folder-dropzone ${isDropActive ? "drag-over" : ""}`}>
                <input
                  type="file"
                  multiple
                  hidden
                  aria-label="Chọn thư mục tải lên"
                  ref={node => {
                    pickerRef.current = node;
                    if (node) node.webkitdirectory = true;
                  }}
                  onChange={e => {
                    const files = Array.from(e.currentTarget.files ?? []);
                    e.currentTarget.value = "";
                    if (files.length) void scan(files);
                  }}
                />
                <button
                  type="button"
                  className="btn-browse-primary"
                  autoFocus
                  onClick={() => pickerRef.current?.click()}
                  disabled={isBrowsing}
                >
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                    <path d="M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                  Chọn thư mục từ máy
                </button>
                <p>{isDropActive ? "Thả thư mục tại đây" : "Hoặc kéo thả thư mục để tải lên, chat và sửa mã."}</p>
                <small>Tối đa 3.000 tệp UTF-8, 2 MB/tệp và 32 MB tổng cộng. Bỏ qua .env, .git, thư viện cài sẵn và tệp nhị phân.</small>
              </div>

              {(isLocalHost || onOpenBrowserFolder || onCreateLocalBridge) && (
                <div className="open-folder-presets">
                  <button type="button" className="preset-chip" onClick={handleBrowse} disabled={isBrowsing}>
                    {isLocalHost ? "Browse Folder" : onOpenBrowserFolder ? "Browser Folder" : "Local Bridge"}
                  </button>
                  <span className="presets-label">{isLocalHost ? "Mở trực tiếp trên máy chạy ứng dụng" : "Kết nối với máy cá nhân qua bridge"}</span>
                </div>
              )}

              {bridgeCmd && (
                <div className="hybrid-bridge-box">
                  <div className="hybrid-bridge-head">
                    <span>Chạy lệnh này trong thư mục dự án trên máy bạn để kết nối Local Bridge.</span>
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

              {/* Direct Path Input */}
              <div className="open-folder-input-group">
                <label htmlFor="repo-path-input">Folder Path · Đường dẫn trên máy chủ</label>
                <div className="input-with-clear">
                  <input
                    id="repo-path-input"
                    type="text"
                    className="input-text"
                    placeholder={isLocalHost ? "D:/Project/my-app hoặc ./backend" : "/workspace/demo"}
                    value={folderPath}
                    onChange={(e) => setFolderPath(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        handleConfirm();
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
            </>
          )}
        </div>

        <footer className="modal-footer">
          <button type="button" className="btn-cancel" onClick={close}>
            {isBrowsing ? "Hủy thao tác" : "Hủy"}
          </button>
          {uploaded ? (
            <button type="button" className="btn-confirm" disabled={isBrowsing} onClick={() => runSelection(signal => openCopy(uploaded, signal))}>
              Mở chat mới
            </button>
          ) : draft ? (
            <>
              <button type="button" className="btn-cancel" disabled={isBrowsing} onClick={() => { setDraft(null); setBrowseError(null); }}>
                Chọn lại
              </button>
              <button type="button" className="btn-confirm" disabled={isBrowsing} onClick={upload}>
                Tải lên và mở chat
              </button>
            </>
          ) : !status && (
            <button type="button" className="btn-confirm" onClick={handleConfirm} disabled={!folderPath.trim() || isBrowsing}>
              Open Folder
            </button>
          )}
        </footer>
      </div>
    </div>
  );
}
