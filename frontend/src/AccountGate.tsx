import { useEffect, useState, type ReactNode } from "react";
import { AccountContext, setCurrentAccountId, type AccountUser } from "./authContext";
import { LoginPage } from "./components/LoginPage";

type Identity = { user: AccountUser | null; canImport?: boolean };
type Phase = "checking" | "login" | "opening" | "ready" | "failed";

let restore = new URLSearchParams(location.hash.slice(1)).get("restore");
if (restore) history.replaceState(null, "", location.pathname + location.search);
if (restore && !/^[a-f0-9]{64}$/.test(restore)) restore = null;

const defaults: RequestInit = { mode: "same-origin", credentials: "same-origin", cache: "no-store", redirect: "error" };

async function accountRequest(action: string, body?: object, accountId?: string): Promise<Identity> {
  const headers: Record<string, string> = { "X-Account-Request": "1" };
  if (restore && (action === "me" || action === "signup")) headers["X-Restore"] = restore;
  if (accountId) headers["X-Workspace-Account"] = accountId;
  if (body) headers["Content-Type"] = "application/json";
  const response = await fetch("/api/auth/" + action, {
    ...defaults, method: body ? "POST" : "GET", headers,
    body: body ? JSON.stringify(body) : undefined, signal: AbortSignal.timeout(15000),
  });
  if (action === "signout" && response.status === 204) return { user: null };
  if (action === "signout" && response.status === 401) {
    // This tab was already replaced. Do not invalidate the other account's tabs.
    leaveWorkspace();
    return { user: null };
  }
  const result = await response.json().catch(() => null);
  if (!response.ok) throw new Error(result?.code || (response.status === 429 ? "rate_limited" : "unavailable"));
  if (!result || !("user" in result) || (!result.user && action !== "me")) throw new Error("unavailable");
  return result;
}

// Tabs share the session cookie. Reload on account changes to discard the
// previous account's component state, active streams and in-memory caches.
const changes = typeof BroadcastChannel !== "undefined" ? new BroadcastChannel("opencubex-session") : null;

const updateKey = "opencubex.sessionChange";
let leaving = false;

function leaveWorkspace() {
  if (leaving) return;
  leaving = true;
  document.getElementById("root")!.hidden = true;
  setCurrentAccountId(null);
  location.replace("/");
}

function notifyOtherTabs() {
  if (changes) changes.postMessage("changed");
  else {
    try { localStorage.setItem(updateKey, String(Date.now())); } catch { /* Check on tab focus. */ }
  }
}

export function AccountGate({ children }: { children: ReactNode }) {
  const [phase, setPhase] = useState<Phase>("checking");
  const [user, setUser] = useState<AccountUser | null>(null);
  const [canImport, setCanImport] = useState(false);
  const [starterPath, setStarterPath] = useState<string | null>(null);
  const [emptyWorkspace, setEmptyWorkspace] = useState(false);
  const [logoutError, setLogoutError] = useState(false);

  async function open(identity: Identity) {
    if (leaving) return;
    setUser(identity.user);
    if (!identity.user) {
      setCurrentAccountId(null);
      setCanImport(!!identity.canImport);
      setPhase("login");
      return;
    }
    restore = null;
    setPhase("opening");
    try {
      const response = await fetch("/api/workspace", {
        ...defaults, method: "POST", signal: AbortSignal.timeout(60000),
        headers: { "X-Workspace-Init": "1", "X-Workspace-Account": identity.user.id },
      });
      if (leaving) return;
      if (response.status === 401) return leaveWorkspace();
      if (response.status !== 204) throw new Error("unavailable");
      setCurrentAccountId(identity.user.id);
      setStarterPath(response.headers.get("X-Workspace-Starter"));
      setEmptyWorkspace(response.headers.get("X-Workspace-Empty") === "1");
      setPhase("ready");
    } catch {
      setPhase("failed");
    }
  }

  useEffect(() => {
    void accountRequest("me").then(open).catch(() => setPhase("failed"));
  }, []);

  useEffect(() => {
    const root = document.getElementById("root")!;
    let revision = 0;
    const check = async () => {
      const current = ++revision;
      if (phase !== "ready" && phase !== "login") return;
      // A background tab can miss the sign-out notification. Keep the old
      // workspace hidden until its cookie has been revalidated.
      if (phase === "ready") root.hidden = true;
      if (document.hidden) return;
      try {
        const identity = await accountRequest("me");
        if (current !== revision || leaving) return;
        if (identity.user?.id !== user?.id) return leaveWorkspace();
        root.hidden = false;
      } catch {
        if (current === revision && phase === "ready") leaveWorkspace();
      }
    };
    const show = (event: PageTransitionEvent) => { if (event.persisted) leaveWorkspace(); };
    const hide = (event: PageTransitionEvent) => { if (event.persisted) root.hidden = true; };
    const storage = (event: StorageEvent) => { if (event.key === updateKey) leaveWorkspace(); };
    changes?.addEventListener("message", leaveWorkspace);
    window.addEventListener("storage", storage);
    window.addEventListener("opencubex:session-expired", leaveWorkspace);
    window.addEventListener("pageshow", show);
    window.addEventListener("pagehide", hide);
    window.addEventListener("online", check);
    document.addEventListener("visibilitychange", check);
    return () => {
      revision++;
      changes?.removeEventListener("message", leaveWorkspace);
      window.removeEventListener("storage", storage);
      window.removeEventListener("opencubex:session-expired", leaveWorkspace);
      window.removeEventListener("pageshow", show);
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("online", check);
      document.removeEventListener("visibilitychange", check);
    };
  }, [phase, user]);

  async function signOut() {
    await accountRequest("signout", {}, user?.id);
    if (leaving) return;
    notifyOtherTabs();
    leaveWorkspace();
  }

  if (phase === "login") {
    return <LoginPage canImport={canImport} submit={async (action, data) => {
      const identity = await accountRequest(action, data);
      notifyOtherTabs();
      await open(identity);
    }} />;
  }
  if (phase === "ready" && user) {
    return <AccountContext.Provider key={user.id} value={{ user, signOut, emptyWorkspace, starterPath }}>{children}</AccountContext.Provider>;
  }
  return (
    <main className="account-stage">
      <div className="account-wait" role={phase === "failed" ? "alert" : "status"}>
        <img src="/icon.png" alt="" width="42" height="42" />
        {phase === "failed" ? <>
          <p>{user ? "Bạn đã đăng nhập. Hiện chưa mở được workspace, vui lòng thử lại sau." : "Chưa kết nối được với máy chủ."}</p>
          <button type="button" onClick={() => location.reload()}>Thử lại</button>
          {user && <button type="button" onClick={() => void signOut().catch(() => setLogoutError(true))}>Sign out</button>}
          {logoutError && <p>Chưa đăng xuất được. Vui lòng thử lại.</p>}
        </> : <p>{phase === "checking" ? "Đang kiểm tra phiên đăng nhập…" : "Đang mở không gian làm việc…"}</p>}
      </div>
    </main>
  );
}
