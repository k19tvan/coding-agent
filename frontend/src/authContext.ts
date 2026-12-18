import { createContext, useContext } from "react";

export type AccountUser = { id: string; name: string; email: string };
export type Account = { user: AccountUser; emptyWorkspace: boolean; starterPath?: string | null; signOut: () => Promise<void> };

export const AccountContext = createContext<Account | null>(null);
export const useAccount = () => useContext(AccountContext);

// The session cookie stays HttpOnly. Invalidate pending requests, including
// downloads and live streams, before this tab can render another identity.
const hosted = import.meta.env.VITE_BROWSER_WORKSPACES === "1";
let activeId: string | null = null;
let requests: AbortController | null = null;
export const currentAccountId = () => activeId;

export function setCurrentAccountId(id: string | null) {
  requests?.abort();
  requests = id ? new AbortController() : null;
  activeId = id;
  if (!hosted) return;
  // Older versions kept account-specific paths in persistent browser storage.
  // Retain only this account's current-tab state across an ordinary reload.
  for (const name of ["localStorage", "sessionStorage"] as const) {
    try {
      const storage = window[name];
      for (const key of Object.keys(storage)) {
        if (!/^(?:opencubex\.(?:recentRepos|cmdHistory|selectedRepo)|nhom20\.pendingRun)(?:$|:)/.test(key)) continue;
        const belongsToAccount = id && key.endsWith(":" + id);
        if (name === "sessionStorage" && belongsToAccount) continue;
        const previous = storage.getItem(key);
        storage.removeItem(key);
        if (belongsToAccount && previous && !window.sessionStorage.getItem(key)) {
          // Preserve a run that was active during rollout for this account only.
          window.sessionStorage.setItem(key, previous);
        }
      }
    } catch { /* Browser storage may be disabled. */ }
  }
}

export function workspaceRequestSignal(signal?: AbortSignal | null): AbortSignal | undefined {
  if (!hosted) return signal ?? undefined;
  if (!requests) throw new DOMException("Workspace session ended", "AbortError");
  return signal ? AbortSignal.any([requests.signal, signal]) : requests.signal;
}

export const accountStorageKey = (key: string) => activeId ? key + ":" + activeId : key;
export function workspaceStorage() {
  if (!hosted) return window.localStorage;
  if (!activeId) throw new DOMException("Workspace session ended", "AbortError");
  return window.sessionStorage;
}

// Preserve a repository selection across workspace views without writing a
// private directory name to the hosted site's URL or browser history.
export function rememberRepo(repo: string) {
  if (!hosted) return;
  try {
    workspaceStorage().setItem(accountStorageKey("opencubex.selectedRepo"), repo);
  } catch { /* A repository can also be selected in the destination view. */ }
}
export function selectedRepo(fallback: string) {
  if (!hosted) return fallback;
  try {
    return workspaceStorage().getItem(accountStorageKey("opencubex.selectedRepo")) ?? "";
  } catch { return ""; }
}
