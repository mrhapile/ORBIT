import { OperationsApp } from "../features/operations/OperationsApp";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  errorMessage,
  getSession,
  isUnauthorized,
  signIn,
  signOut,
  type Session,
} from "../api/client";
import { LoginForm } from "../features/auth/LoginForm";
import { Workspace } from "../features/ask/Workspace";
import { Landing } from "../features/landing/Landing";
import { Brand } from "../ui/Brand";
import { ErrorNotice, Loading } from "../ui/Feedback";

type AuthState =
  | { kind: "checking" }
  | { kind: "anonymous"; notice?: string }
  | { kind: "authenticated"; session: Session }
  | { kind: "error"; message: string }
  | { kind: "signing-out" }
  | { kind: "sign-out-error"; message: string };

export function App() {
  if (window.location.pathname === "/operations") return <OperationsApp />;
  return window.location.pathname === "/" ? <Landing /> : <WorkspaceApp />;
}

function WorkspaceApp() {
  const [state, setState] = useState<AuthState>({ kind: "checking" });
  const pending = useRef<AbortController | null>(null);
  const channel = useRef<BroadcastChannel | null>(null);

  const nextRequest = useCallback(() => {
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    return controller;
  }, []);

  const refresh = useCallback(() => {
    const controller = nextRequest();
    setState({ kind: "checking" });
    getSession(controller.signal)
      .then((session) => {
        if (!controller.signal.aborted) setState({ kind: "authenticated", session });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setState(
          isUnauthorized(error)
            ? { kind: "anonymous" }
            : { kind: "error", message: errorMessage(error) },
        );
      });
  }, [nextRequest]);

  useEffect(() => {
    refresh();
    if (typeof BroadcastChannel !== "undefined") {
      const bus = new BroadcastChannel("continuum-session");
      channel.current = bus;
      bus.onmessage = () => refresh();
    }
    const onPageHide = () => document.body.classList.add("session-suspended");
    const onPageShow = (event: PageTransitionEvent) => {
      if (event.persisted) refresh();
      else document.body.classList.remove("session-suspended");
    };
    window.addEventListener("pagehide", onPageHide);
    window.addEventListener("pageshow", onPageShow);
    return () => {
      pending.current?.abort();
      channel.current?.close();
      channel.current = null;
      window.removeEventListener("pagehide", onPageHide);
      window.removeEventListener("pageshow", onPageShow);
      document.body.classList.remove("session-suspended");
    };
  }, [refresh]);

  useEffect(() => {
    if (state.kind !== "checking") document.body.classList.remove("session-suspended");
    if (state.kind === "anonymous") window.history.replaceState(null, "", "/login");
    if (state.kind === "authenticated" && window.location.pathname !== "/app")
      window.history.replaceState(null, "", "/app");
  }, [state.kind]);

  const handleSignIn = useCallback(
    async (username: string, password: string) => {
      const controller = nextRequest();
      const session = await signIn(username, password, controller.signal);
      if (!controller.signal.aborted) {
        setState({ kind: "authenticated", session });
        channel.current?.postMessage("changed");
      }
    },
    [nextRequest],
  );

  const handleSignOut = useCallback(async () => {
    // Remove all account-scoped UI before the network request completes.
    setState({ kind: "signing-out" });
    const controller = nextRequest();
    try {
      await signOut(controller.signal);
      if (!controller.signal.aborted) {
        setState({ kind: "anonymous" });
        channel.current?.postMessage("changed");
      }
    } catch (error) {
      if (!controller.signal.aborted)
        setState({ kind: "sign-out-error", message: errorMessage(error) });
    }
  }, [nextRequest]);

  const expireSession = useCallback(() => {
    pending.current?.abort();
    setState({ kind: "anonymous", notice: "Your session ended. Sign in again to continue." });
    channel.current?.postMessage("changed");
  }, []);

  if (state.kind === "authenticated") {
    return (
      <Workspace
        key={state.session.username}
        session={state.session}
        onSignOut={handleSignOut}
        onSessionExpired={expireSession}
      />
    );
  }
  if (state.kind === "anonymous")
    return <LoginForm onSignIn={handleSignIn} notice={state.notice} />;
  const error = state.kind === "error" || state.kind === "sign-out-error";
  return (
    <main className="session-screen">
      <Brand />
      <section className="session-card">
        {error ? (
          <ErrorNotice
            message={state.message}
            retry={state.kind === "sign-out-error" ? handleSignOut : refresh}
          />
        ) : (
          <Loading
            label={state.kind === "signing-out" ? "Signing out…" : "Opening your workspace…"}
          />
        )}
      </section>
    </main>
  );
}
