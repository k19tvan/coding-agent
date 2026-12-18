// The handle belongs to the folder picked in this tab. No agent RPC or server
// path is involved in a user's local Save action.
const MAX_BYTES = 512 * 1024;
export class FileChangedError extends Error {}

async function version(bytes: ArrayBuffer) {
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
}

export async function readLocalText(handle: FileSystemFileHandle, permitted: (text: string) => boolean) {
  const file = await handle.getFile();
  const bytes = await file.arrayBuffer();
  let text: string;
  let editable = file.size <= MAX_BYTES && typeof handle.createWritable === "function";
  try {
    text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes);
  } catch {
    editable = false;
    text = new TextDecoder().decode(bytes);
  }
  const crlf = text.includes("\r\n");
  const content = text.replaceAll("\r\n", "\n");
  editable = editable && !content.includes("\r") && !(crlf && /(^|[^\r])\n/.test(text)) && permitted(content);
  return {
    content, crlf, size: bytes.byteLength, lines: content.split("\n").length,
    language: "text", edit_version: editable ? await version(bytes) : null,
  };
}

export async function saveLocalText(
  handle: FileSystemFileHandle, expected: string, content: string,
  permitted: (text: string) => boolean, signal?: AbortSignal,
) {
  async function check() {
    signal?.throwIfAborted();
    const before = await readLocalText(handle, permitted);
    if (!expected || before.edit_version !== expected) {
      throw new FileChangedError("Tệp trên máy đã thay đổi. Hãy sao chép bản nháp trước khi tải lại.");
    }
    return before;
  }
  const before = await check();
  const bom = before.content.startsWith("\uFEFF") ? "\uFEFF" : "";
  const data = new TextEncoder().encode(bom + (before.crlf ? content.replaceAll("\n", "\r\n") : content));
  if (data.byteLength > MAX_BYTES || content.includes("\r") || !permitted(content)) {
    throw new Error("Chỉ lưu tệp văn bản UTF-8 tối đa 512 KiB, không chứa khóa bí mật.");
  }
  const edit_version = await version(data.buffer);
  signal?.throwIfAborted();
  // The DOM types lack mode on older TypeScript releases.
  const options = { keepExistingData: false, mode: "exclusive" };
  const stream = await handle.createWritable(options);
  try {
    await stream.write(data);
    await check();
    signal?.throwIfAborted();
    await stream.close();
  } catch (error) {
    await stream.abort().catch(() => {});
    throw error;
  }
  return { size: data.byteLength, edit_version };
}
