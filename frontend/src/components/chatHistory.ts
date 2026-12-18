import type { SessionSummary } from "../types";

interface ChatFolder {
  path: string;
  // Only the grouping key is normalized. Reopen the exact server path, including drive roots.
  repoPath: string;
  name: string;
  hint: string;
  items: SessionSummary[];
}

export function workspacePath(path?: string | null): string {
  if (!path) return "";
  return path.replace(/\\/g, "/").replace(/\/+$/, "") || "/";
}

// The session list arrives newest first. Map preserves that order at both levels.
export function groupChatHistory(sessions: SessionSummary[]): ChatFolder[] {
  const folders = new Map<string, ChatFolder>();
  const names = new Map<string, number>();
  for (const session of sessions) {
    const path = workspacePath(session.repo_path);
    let folder = folders.get(path);
    if (!folder) {
      const name = path ? path.split("/").pop() || path : "No workspace";
      folder = { path, repoPath: session.repo_path ?? "", name, hint: "", items: [] };
      folders.set(path, folder);
      names.set(name, (names.get(name) ?? 0) + 1);
    }
    folder.items.push(session);
  }

  for (const folder of folders.values()) {
    if (folder.path && (names.get(folder.name) ?? 0) > 1) {
      // Disambiguate equal names without displaying the entire server path.
      const parent = folder.path.split("/").at(-2);
      folder.hint = folder.path.startsWith("bridge://") ? "Browser"
        : parent?.match(/^[0-9a-f]{32}$/) ? parent.slice(0, 6) : parent || "/";
    }
  }
  return Array.from(folders.values());
}
