import { ArrowLeft, ArrowRight, BookOpen, Clock3, ShieldCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { errorMessage, isUnauthorized } from "../../api/client";
import { Brand } from "../../ui/Brand";
import { MemoryIllustration } from "../../ui/MemoryIllustration";
import { ErrorNotice } from "../../ui/Feedback";

type Props = {
  onSignIn: (username: string, password: string) => Promise<void>;
  notice?: string;
};

export function LoginForm({ onSignIn, notice }: Props) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError(null);
    setBusy(true);
    try {
      await onSignIn(username.trim(), password);
    } catch (failure) {
      if (failure instanceof DOMException && failure.name === "AbortError") return;
      setError(isUnauthorized(failure) ? "Incorrect username or password." : errorMessage(failure));
    } finally {
      setPassword("");
      setBusy(false);
    }
  }

  return (
    <main className="login-layout">
      <section className="login-story">
        <a className="brand-home" href="/" aria-label="Continuum home">
          <Brand inverse />
        </a>
        <div className="login-story-content">
          <div className="story-kicker">
            <span /> ORGANIZATIONAL MEMORY
          </div>
          <p className="story-headline">
            The story behind
            <br /> every decision.
          </p>
          <p className="story-description">
            Understand what your organization decided, when it changed, and the evidence that
            supports it.
          </p>
          <div className="story-features">
            <div>
              <BookOpen size={20} aria-hidden="true" />
              <span>Evidence-backed answers</span>
            </div>
            <div>
              <Clock3 size={20} aria-hidden="true" />
              <span>Historical decision context</span>
            </div>
            <div>
              <ShieldCheck size={20} aria-hidden="true" />
              <span>Access-aware knowledge</span>
            </div>
          </div>
          <MemoryIllustration />
        </div>
        <p className="story-footer">Continuum · INNOVEDAM 2026</p>
      </section>
      <section className="login-main" aria-labelledby="sign-in-title">
        <div className="login-mobile-brand">
          <a className="brand-home" href="/" aria-label="Continuum home">
            <Brand />
          </a>
        </div>
        <div className="login-card">
          <a className="login-back" href="/">
            <ArrowLeft size={14} aria-hidden="true" />
            <span>Back to overview</span>
          </a>
          <div className="login-eyebrow">EMPLOYEE WORKSPACE</div>
          <h1 id="sign-in-title">Sign in</h1>
          <aside className="orbit-login-banner">
            <div className="orbit-login-banner-content">
              <span className="orbit-login-banner-tag">Legacy Decision Intelligence</span>
              <span className="orbit-login-banner-title">ORBIT Organizational Workspace</span>
            </div>
            <a className="orbit-login-btn" href="/operations">
              <img src="/orbit-mark-light.png" alt="" width="16" height="13" />
              <span>Sign in</span>
              <ArrowRight size={13} />
            </a>
          </aside>
          {notice && (
            <p className="info-notice" role="status">
              {notice}
            </p>
          )}
          <form onSubmit={submit} className="login-form">
            <label htmlFor="username">Username</label>
            <input
              id="username"
              name="username"
              autoComplete="username"
              required
              maxLength={32}
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              disabled={busy}
              placeholder="Enter your username"
            />
            <label htmlFor="password">Password</label>
            <input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              maxLength={128}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              disabled={busy}
              placeholder="Enter your password"
            />
            {error && <ErrorNotice message={error} />}
            <button className="button button-primary login-submit" type="submit" disabled={busy}>
              {busy ? "Signing in…" : "Sign in"} <ArrowRight size={19} aria-hidden="true" />
            </button>
          </form>
          <p className="login-footnote">
            <ShieldCheck size={16} aria-hidden="true" /> Your access is determined by your account.
          </p>
        </div>
      </section>
    </main>
  );
}
