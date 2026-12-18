import * as api from "./api";
import { currentAccountId } from "./authContext";
import type { FileNode } from "./types";

const IGNORED_DIRS = new Set([
  ".git",
  "node_modules",
  ".venv",
  "venv",
  "__pycache__",
  ".pytest_cache",
  "dist",
  "build",
  ".next",
]);

const BINARY_EXTS = new Set([
  ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz",
  ".woff", ".woff2", ".ttf", ".eot", ".pyc", ".exe", ".dll", ".so", ".dylib",
]);

function getExt(name: string): string {
  const idx = name.lastIndexOf(".");
  return idx >= 0 ? name.slice(idx).toLowerCase() : "";
}

export function supportsBrowserDirectoryPicker(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof (window as unknown as { showDirectoryPicker?: unknown }).showDirectoryPicker === "function"
  );
}

export async function pickBrowserDirectory(): Promise<FileSystemDirectoryHandle> {
  const picker = (
    window as unknown as {
      showDirectoryPicker: (opts?: { mode?: "read" | "readwrite" }) => Promise<FileSystemDirectoryHandle>;
    }
  ).showDirectoryPicker;
  return picker({ mode: "readwrite" });
}

export async function resolveFileHandle(
  root: FileSystemDirectoryHandle,
  relPath: string,
  create = false,
): Promise<FileSystemFileHandle> {
  const parts = relPath
    .replace(/\\/g, "/")
    .split("/")
    .filter((p) => p && p !== ".");
  if (parts.length === 0 || parts.some((p) => p === "..")) {
    throw new Error(`Invalid path: ${relPath}`);
  }
  let dir = root;
  for (let i = 0; i < parts.length - 1; i++) {
    dir = await dir.getDirectoryHandle(parts[i], { create });
  }
  return dir.getFileHandle(parts[parts.length - 1], { create });
}

async function resolveDirHandle(
  root: FileSystemDirectoryHandle,
  relPath: string,
): Promise<FileSystemDirectoryHandle> {
  const parts = relPath
    .replace(/\\/g, "/")
    .split("/")
    .filter((p) => p && p !== ".");
  if (parts.some((p) => p === "..")) {
    throw new Error(`Invalid path: ${relPath}`);
  }
  let dir = root;
  for (const part of parts) {
    dir = await dir.getDirectoryHandle(part);
  }
  return dir;
}

export async function buildTree(
  dir: FileSystemDirectoryHandle,
  relDir = "",
  depth = 0,
): Promise<FileNode[]> {
  if (depth > 10) return [];
  const dirs: FileNode[] = [];
  const files: FileNode[] = [];
  const iter = (dir as unknown as { values: () => AsyncIterable<FileSystemHandle> }).values();
  for await (const entry of iter) {
    if (entry.name.startsWith(".") && entry.name !== ".gitignore" && entry.name !== ".env.example") {
      continue;
    }
    const rel = relDir ? `${relDir}/${entry.name}` : entry.name;
    if (entry.kind === "directory") {
      if (IGNORED_DIRS.has(entry.name)) continue;
      const children = await buildTree(entry as FileSystemDirectoryHandle, rel, depth + 1);
      dirs.push({ name: entry.name, path: rel, type: "directory", children });
    } else {
      if (BINARY_EXTS.has(getExt(entry.name))) continue;
      const file = await (entry as FileSystemFileHandle).getFile();
      files.push({ name: entry.name, path: rel, type: "file", size: file.size });
    }
  }
  dirs.sort((a, b) => a.name.localeCompare(b.name));
  files.sort((a, b) => a.name.localeCompare(b.name));
  return [...dirs, ...files];
}

async function listFiles(
  root: FileSystemDirectoryHandle,
  params: Record<string, unknown>,
): Promise<{ files: string[]; total_count: number; truncated: boolean }> {
  const subdir = typeof params.subdirectory === "string" ? params.subdirectory.trim() : "";
  const extensions = Array.isArray(params.extensions)
    ? (params.extensions as string[]).map((e) => e.toLowerCase())
    : [];
  const maxResults = typeof params.max_results === "number" ? params.max_results : 100;
  const startDir = subdir ? await resolveDirHandle(root, subdir) : root;
  const files: string[] = [];

  async function walk(dir: FileSystemDirectoryHandle, prefix: string): Promise<boolean> {
    const iter = (dir as unknown as { values: () => AsyncIterable<FileSystemHandle> }).values();
    for await (const entry of iter) {
      if (entry.name.startsWith(".")) continue;
      const rel = prefix ? `${prefix}/${entry.name}` : entry.name;
      if (entry.kind === "directory") {
        if (IGNORED_DIRS.has(entry.name)) continue;
        if (await walk(entry as FileSystemDirectoryHandle, rel)) return true;
      } else {
        const ext = getExt(entry.name);
        if (BINARY_EXTS.has(ext)) continue;
        if (extensions.length > 0 && !extensions.includes(ext)) continue;
        files.push(subdir ? `${subdir.replace(/\/+$/, "")}/${rel}` : rel);
        if (files.length >= maxResults) return true;
      }
    }
    return false;
  }

  const truncated = await walk(startDir, "");
  return { files, total_count: files.length, truncated };
}

async function searchCode(
  root: FileSystemDirectoryHandle,
  params: Record<string, unknown>,
): Promise<{
  matches: Array<{ file_path: string; line_number: number; line_content: string }>;
  total_matches: number;
  truncated: boolean;
}> {
  const query = typeof params.query === "string" ? params.query : "";
  if (!query) return { matches: [], total_matches: 0, truncated: false };
  const isRegex = Boolean(params.is_regex);
  const caseSensitive = Boolean(params.case_sensitive);
  const extensions = Array.isArray(params.file_extensions)
    ? (params.file_extensions as string[]).map((e) => e.toLowerCase())
    : [];
  const maxResults = typeof params.max_results === "number" ? params.max_results : 30;
  const escaped = query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const re = new RegExp(isRegex ? query : escaped, caseSensitive ? "" : "i");

  const matches: Array<{ file_path: string; line_number: number; line_content: string }> = [];

  async function walk(dir: FileSystemDirectoryHandle, prefix: string): Promise<boolean> {
    const iter = (dir as unknown as { values: () => AsyncIterable<FileSystemHandle> }).values();
    for await (const entry of iter) {
      if (entry.name.startsWith(".")) continue;
      const rel = prefix ? `${prefix}/${entry.name}` : entry.name;
      if (entry.kind === "directory") {
        if (IGNORED_DIRS.has(entry.name)) continue;
        if (await walk(entry as FileSystemDirectoryHandle, rel)) return true;
      } else {
        const ext = getExt(entry.name);
        if (BINARY_EXTS.has(ext)) continue;
        if (extensions.length > 0 && !extensions.includes(ext)) continue;
        try {
          const file = await (entry as FileSystemFileHandle).getFile();
          if (file.size > 512_000) continue;
          const text = await file.text();
          const lines = text.split(/\r?\n/);
          for (let i = 0; i < lines.length; i++) {
            if (re.test(lines[i])) {
              matches.push({
                file_path: rel,
                line_number: i + 1,
                line_content: lines[i].slice(0, 240),
              });
              if (matches.length >= maxResults) return true;
            }
          }
        } catch {
          // ignore unreadable file
        }
      }
    }
    return false;
  }

  const truncated = await walk(root, "");
  return { matches, total_matches: matches.length, truncated };
}

async function readFile(
  root: FileSystemDirectoryHandle,
  params: Record<string, unknown>,
): Promise<{
  path: string;
  file_path: string;
  content: string;
  line_count: number;
  start_line: number;
  end_line: number;
  size: number;
}> {
  const rel = String(params.file_path ?? params.path ?? "").trim();
  const fh = await resolveFileHandle(root, rel, false);
  const file = await fh.getFile();
  const text = await file.text();
  const lines = text.split(/\r?\n/);
  const start = typeof params.start_line === "number" ? Math.max(1, params.start_line) : 1;
  const end = typeof params.end_line === "number" ? Math.min(lines.length, params.end_line) : lines.length;
  const content =
    params.start_line !== undefined || params.end_line !== undefined
      ? lines.slice(start - 1, end).join("\n")
      : text;
  return {
    path: rel,
    file_path: rel,
    content,
    line_count: lines.length,
    start_line: start,
    end_line: end,
    size: file.size,
  };
}

async function writeFile(
  root: FileSystemDirectoryHandle,
  params: Record<string, unknown>,
): Promise<{ ok: boolean; path: string }> {
  const rel = String(params.file_path ?? params.path ?? "").trim();
  const fh = await resolveFileHandle(root, rel, true);
  const writable = await fh.createWritable();
  await writable.write(String(params.content ?? ""));
  await writable.close();
  return { ok: true, path: rel };
}

async function dispatchBrowserRpc(
  root: FileSystemDirectoryHandle,
  method: string,
  params: Record<string, unknown>,
): Promise<unknown> {
  switch (method) {
    case "file_tree":
      return {
        repo_path: `bridge://${root.name}`,
        root_name: root.name,
        tree: await buildTree(root),
      };
    case "file_read":
    case "read_file":
      return readFile(root, params);
    case "list_files":
      return listFiles(root, params);
    case "search_code":
      return searchCode(root, params);
    case "write_file":
      return writeFile(root, params);
    default:
      throw new Error(
        `Lệnh '${method}' cần Local Bridge CLI (chạy lệnh 1 dòng trong máy) vì trình duyệt không chạy terminal trực tiếp.`,
      );
  }
}

export function startBrowserBridge(
  sessionId: string,
  dirHandle: FileSystemDirectoryHandle,
  onStatus?: (connected: boolean) => void,
): () => void {
  const accountId = currentAccountId();
  const controller = new AbortController();
  let active = true;

  const loop = async () => {
    try {
      const { token } = await api.createBridgeToken(sessionId);
      onStatus?.(true);
      while (active && !controller.signal.aborted) {
        try {
          const qs = new URLSearchParams({
            token,
            client_type: "browser",
            root_name: dirHandle.name,
          });
          const res = await api.workspaceFetch(
            `/api/sessions/${encodeURIComponent(sessionId)}/bridge/poll?${qs.toString()}`,
            { signal: controller.signal },
          );
          if (!res.ok) {
            await new Promise((r) => setTimeout(r, 1500));
            continue;
          }
          const data = (await res.json()) as {
            call?: { call_id: string; method: string; params?: Record<string, unknown> } | null;
          };
          const call = data.call;
          if (!active || currentAccountId() !== accountId) break;
          if (!call) continue;

          try {
            const result = await dispatchBrowserRpc(dirHandle, call.method, call.params ?? {});
            await api.workspaceFetch(`/api/sessions/${encodeURIComponent(sessionId)}/bridge/result`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                token,
                call_id: call.call_id,
                ok: true,
                result,
              }),
              signal: controller.signal,
            });
          } catch (err) {
            await api.workspaceFetch(`/api/sessions/${encodeURIComponent(sessionId)}/bridge/result`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                token,
                call_id: call.call_id,
                ok: false,
                error: err instanceof Error ? err.message : String(err),
              }),
              signal: controller.signal,
            });
          }
        } catch (err) {
          if (controller.signal.aborted) break;
          await new Promise((r) => setTimeout(r, 1500));
        }
      }
    } catch {
      onStatus?.(false);
    }
  };

  void loop();

  return () => {
    active = false;
    controller.abort();
    onStatus?.(false);
    if (currentAccountId() === accountId) void api.disconnectBridge(sessionId).catch(() => {});
  };
}
