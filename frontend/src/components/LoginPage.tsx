import { useState, type FormEvent } from "react";
import "@fontsource-variable/montserrat";
import "./LoginPage.css";

type Props = {
  canImport: boolean;
  submit: (action: "signin" | "signup", data: object) => Promise<void>;
};

const errors: Record<string, string> = {
  invalid_credentials: "Incorrect email or password. Try again.",
  duplicate_email: "This email is already registered. Please sign in.",
  invalid_name: "Enter a name between 1 and 80 characters.",
  invalid_email: "Enter a valid email address.",
  invalid_password: "Use 8 to 256 characters for your password.",
  workspace_claimed: "This workspace is unavailable. Refresh the page to continue.",
  rate_limited: "Too many attempts. Please try again later.",
};

const paths = {
  name: "M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4.5 20a7.5 6 0 0 1 15 0",
  email: "M4 5h16a1.5 1.5 0 0 1 1.5 1.5v11A1.5 1.5 0 0 1 20 19H4a1.5 1.5 0 0 1-1.5-1.5v-11A1.5 1.5 0 0 1 4 5ZM3 6l9 7 9-7",
  lock: "M6 10.5h12a1.5 1.5 0 0 1 1.5 1.5v7a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 19v-7A1.5 1.5 0 0 1 6 10.5ZM8 10V7a4 4 0 0 1 8 0v3M12 14.5v2",
  show: "M1.5 12Q12 -4 22.5 12Q12 28 1.5 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
  hide: "M3 3l18 18M9.5 5q7-1.5 13 7l-3 4M5 8l-3.5 4q6 9 15 6M10 10a3 3 0 0 0 4 4",
};

function Icon({ name }: { name: keyof typeof paths }) {
  return <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor"
    strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]} /></svg>;
}

function CubeLines() {
  return (
    <svg className="login-pattern" viewBox="0 0 420 540" preserveAspectRatio="xMidYMid slice"
      fill="none" stroke="currentColor" strokeWidth="1.2" aria-hidden="true">
      <defs>
        <g id="login-box">
          <path d="M0 -64 55 -32V32L0 64 -55 32V-32ZM-55 -32 0 0 55 -32M0 0V64" />
          <path fill="currentColor" opacity=".24" d="M0 0 55 -32V32L0 64Z" />
        </g>
      </defs>
      <use href="#login-box" x="360" y="49" />
      <use href="#login-box" x="305" y="-47" />
      <use href="#login-box" x="415" y="145" />
      <g transform="translate(248 107) scale(.32)"><use href="#login-box" /></g>
      <g transform="translate(420 540) rotate(180)">
        <use href="#login-box" x="365" y="21" />
        <use href="#login-box" x="310" y="-75" />
        <use href="#login-box" x="420" y="117" />
        <g transform="translate(268 75) scale(.46)"><use href="#login-box" /></g>
      </g>
    </svg>
  );
}

export function LoginPage({ canImport, submit }: Props) {
  const [signup, setSignup] = useState(false);
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [email, setEmail] = useState("");

  function switchForm() {
    setError("");
    setVisible(false);
    setSignup(!signup);
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      await submit(signup ? "signup" : "signin", {
        email: email.trim(), password: form.get("password"),
        ...(signup && { name: form.get("name"), importWorkspace: canImport && form.has("importWorkspace") }),
      });
    } catch (err) {
      setError((err instanceof Error && errors[err.message]) || "Could not connect. Please try again.");
      setBusy(false);
    }
  }

  return (
    <main className="account-stage" lang="en">
      <div className={"login-card" + (signup ? " registering" : "")}>
        <section className="login-form-panel">
          <form key={signup ? "signup" : "signin"} onSubmit={send} aria-labelledby="login-title" aria-busy={busy}>
            <div className="login-brand"><img src="/icon.png" width="28" height="28" alt="" />opencubex</div>
            <h1 id="login-title">{signup ? "Create Account" : "Sign In"}</h1>
            <p className="login-subtitle">{signup ? "Save your projects and chat history." : "Continue to your workspace."}</p>
            {signup && <label className="login-field">
              <Icon name="name" />
              <input type="text" name="name" autoComplete="name" placeholder="Name" aria-label="Name" required maxLength={80} />
            </label>}
            <label className="login-field">
              <Icon name="email" />
              <input type="email" name="email" autoComplete="username" placeholder="Email" aria-label="Email"
                required maxLength={254} value={email} onChange={event => setEmail(event.target.value)} />
            </label>
            <div className="login-field">
              <Icon name="lock" />
              <input type={visible ? "text" : "password"} name="password" required minLength={signup ? 8 : 1}
                maxLength={256} autoComplete={signup ? "new-password" : "current-password"}
                aria-label="Password" placeholder={signup ? "Password (8+ chars)" : "Password"} />
              <button className="login-reveal" type="button" aria-label={visible ? "Hide password" : "Show password"}
                onClick={() => setVisible(!visible)}><Icon name={visible ? "hide" : "show"} /></button>
            </div>
            {signup && canImport && <label className="login-import">
              <input type="checkbox" name="importWorkspace" defaultChecked />
              Keep this browser’s projects and chats
            </label>}
            {error && <p role="alert" className="login-error">{error}</p>}
            <button type="submit" className="login-action" disabled={busy}>
              {busy ? "Please wait…" : signup ? "Sign Up" : "Sign In"}
            </button>
          </form>
        </section>
        <aside className="login-switch">
          <CubeLines />
          <div key={signup ? "back" : "hello"}>
            <h2>{signup ? "Welcome Back!" : "Hello, Friend!"}</h2>
            <p>{signup ? "Sign in to pick up where you left off." : "Create an account to access your code and chats from any device."}</p>
            <button type="button" className="login-action" disabled={busy} onClick={switchForm}>
              {signup ? "Sign In" : "Sign Up"}
            </button>
          </div>
        </aside>
      </div>
    </main>
  );
}
