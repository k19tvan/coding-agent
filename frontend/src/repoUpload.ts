// UI hint only. The server checks the configured root and publication marker.
export function isUploadedRepo(repoPath: string): boolean {
  return !repoPath.startsWith("bridge://") && /\/[0-9a-f]{32}\/[^/]+\/?$/.test(repoPath.replace(/\\/g, "/"));
}

export interface FolderUpload {
  name: string;
  files: { path: string; content: Blob }[];
  bytes: number;
  skipped: number;
}

const EXCLUDED_DIRS = new Set([
  "node_modules", "venv", "env", "dist", "build", "target", "coverage", "vendor",
  "__pycache__", "htmlcov", "cache", "caches", "out", "site-packages", "bower_components", "__macosx",
]);
const DOTFILES = new Set([
  ".gitignore", ".gitattributes", ".editorconfig", ".dockerignore", ".prettierrc", ".eslintrc", ".flake8",
]);
const UNSAFE_NAME = /^(?:audit_log\.jsonl|(?:id_(?:rsa|dsa|ecdsa|ed25519)|secrets?|credentials?|client[_-]?secret|service[_-]?account|private[_-]?key)(?:[._-]|$))/i;
const EXCLUDED_EXT = /\.(?:pem|key|p12|pfx|cer|crt|keystore|jks|kdbx|p8|der|ppk|sqlite3?|db|log|py[ocd]|class|so|dylib|dll|exe|o|a|bin|wasm|png|jpe?g|gif|bmp|webp|ico|pdf|docx?|xlsx?|pptx?|mp[34]|avi|mov|wav|woff2?|ttf|zip|tar|gz|bz2|xz|rar|7z|jar|whl|safetensors|pt|pth|ckpt|onnx|npy|npz|iso|h5|pkl|pickle)$/i;
const SECRET = /-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|\b(?:sk[-_]|gh[pousr]_|github_pat_|xox[baprs]-|uit_RSE_)[\w-]{12,}|AKIA[A-Z0-9]{16}|Bearer\s+[\w.~\-]{16,}|(?:api[_-]?key|password|access[_-]?token|client[_-]?secret)["']?\s*[:=]\s*["'][^"'\s]{8,}["']/i;

function skipDir(name: string) {
  return name.startsWith(".") || EXCLUDED_DIRS.has(name.toLowerCase()) || /\.egg-info$/i.test(name);
}

function skipPath(path: string) {
  const parts = path.split("/");
  const file = parts.pop()!;
  return !file || /[\\:<>"|?*\x00-\x1f\x7f]/.test(path) || SECRET.test(path) || parts.some(part => !part || skipDir(part)) ||
    (file.startsWith(".") && !DOTFILES.has(file.toLowerCase())) ||
    UNSAFE_NAME.test(file) || EXCLUDED_EXT.test(file);
}

export function canEditLocalText(path: string, content: string) {
  return !skipPath(path) && !content.includes("\0") && !SECRET.test(content);
}

export function getDroppedFolder(data: DataTransfer): FileSystemDirectoryEntry | null {
  if (data.items.length !== 1) return null;
  const entry = data.items[0].webkitGetAsEntry?.();
  return entry?.isDirectory ? entry as FileSystemDirectoryEntry : null;
}

async function* walkDrop(dir: FileSystemDirectoryEntry, signal: AbortSignal, prefix = ""):
  AsyncGenerator<{ path: string; file: File } | null> {
  const reader = dir.createReader();
  // The browser may split a directory across multiple batches of entries.
  while (true) {
    signal.throwIfAborted();
    const entries = await new Promise<FileSystemEntry[]>((ok, fail) => reader.readEntries(ok, fail));
    if (!entries.length) return;
    for (const entry of entries) {
      signal.throwIfAborted();
      const path = prefix + entry.name;
      if (entry.isDirectory) {
        if (skipDir(entry.name)) yield null;
        else yield* walkDrop(entry as FileSystemDirectoryEntry, signal, path + "/");
      } else if (entry.isFile && !skipPath(path)) {
        const file = await new Promise<File>((ok, fail) => (entry as FileSystemFileEntry).file(ok, fail));
        yield { path, file };
      } else yield null;
    }
  }
}

function* walkPicker(files: File[], root: string) {
  for (const file of files) {
    if (!file.webkitRelativePath.startsWith(root + "/")) throw new Error("Hãy chọn một thư mục duy nhất.");
    yield { path: file.webkitRelativePath.slice(root.length + 1), file };
  }
}

export async function prepareFolder(
  source: File[] | FileSystemDirectoryEntry,
  signal: AbortSignal,
  report: (count: number) => void,
): Promise<FolderUpload> {
  const name = Array.isArray(source) ? source[0]?.webkitRelativePath.split("/")[0] : source.name;
  if (!name || name.startsWith(".") || SECRET.test(name)) throw new Error("Hãy chọn một thư mục dự án có chứa mã nguồn.");
  const entries = Array.isArray(source) ? walkPicker(source, name) : walkDrop(source, signal);
  const draft: FolderUpload = { name, files: [], bytes: 0, skipped: 0 };
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let checked = 0;
  for await (const entry of entries) {
    signal.throwIfAborted();
    if (++checked % 25 === 0) report(checked);
    if (!entry || skipPath(entry.path) || entry.file.size > 2_000_000) {
      draft.skipped++;
      continue;
    }
    const data = await entry.file.arrayBuffer();
    signal.throwIfAborted();
    let text: string;
    try {
      text = decoder.decode(data);
    } catch {
      draft.skipped++;
      continue;
    }
    if (text.includes("\0") || SECRET.test(text)) {
      draft.skipped++;
      continue;
    }
    draft.bytes += data.byteLength;
    if (draft.files.length >= 3000 || draft.bytes > 32_000_000) {
      throw new Error("Thư mục vượt giới hạn 3.000 tệp hoặc 32 MB. Hãy chọn thư mục con cần làm việc.");
    }
    // Upload only the bytes actually inspected, even if the local file changes later.
    draft.files.push({ path: entry.path, content: new Blob([data]) });
  }
  if (!draft.files.length) throw new Error("Không tìm thấy tệp văn bản UTF-8 phù hợp. Giới hạn mỗi tệp là 2 MB.");
  return draft;
}
