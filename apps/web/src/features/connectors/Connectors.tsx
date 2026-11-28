import { useEffect, useRef, useState } from "react";
import { Mail, ShieldCheck } from "lucide-react";
import {
  disconnectGmail,
  gmailStatus,
  startGmail,
  errorMessage,
  isUnauthorized,
  type ConnectorStatus,
  type ViewerRole,
} from "../../api/client";

export function Connectors({
  role,
  onSessionExpired,
}: {
  role: ViewerRole;
  onSessionExpired: () => void;
}) {
  const [status, setStatus] = useState<ConnectorStatus | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const pending = useRef<AbortController | null>(null);
  useEffect(() => {
    const result = new URLSearchParams(window.location.search).get("connector");
    if (result) {
      setMessage(
        result === "connected"
          ? "Google returned from authorization. See connection status above."
          : "Authorization was not completed. You can try again.",
      );
      window.history.replaceState(null, "", "/app#connectors");
    }
    if (role === "External") return;
    const controller = new AbortController();
    pending.current = controller;
    gmailStatus(controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) setStatus(value);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (isUnauthorized(error)) onSessionExpired();
        else setMessage(errorMessage(error));
      });
    return () => {
      pending.current?.abort();
    };
  }, [role, onSessionExpired, attempt]);

  async function act(connect: boolean) {
    if (busy) return;
    const controller = new AbortController();
    pending.current?.abort();
    pending.current = controller;
    setBusy(true);
    setMessage("");
    try {
      if (connect) {
        const url = await startGmail(controller.signal);
        if (!controller.signal.aborted) window.location.assign(url);
      } else {
        await disconnectGmail(controller.signal);
        if (!controller.signal.aborted) {
          setStatus((previous) => previous && { ...previous, account: null });
          setMessage(
            "Disconnected from this workspace session. Manage Google account grants separately.",
          );
        }
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        if (isUnauthorized(error)) onSessionExpired();
        else setMessage(errorMessage(error));
      }
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  if (role === "External")
    return (
      <section className="question-card">
        <p>Connections are available only to Staff and Manager accounts.</p>
      </section>
    );
  return (
    <section className="question-card connector-panel" aria-label="Gmail connection">
      <div className="connector-heading">
        <Mail size={30} aria-hidden="true" />
        <div>
          <h2>Gmail</h2>
          <p>Read-only authorization</p>
        </div>
      </div>
      <p>
        Connect a test Gmail account through Google consent. This phase verifies the mailbox
        identity only; no messages are imported or used in answers yet.
      </p>
      {status?.account ? (
        <p className="connector-account">
          <strong>Connected:</strong> {status.account}
        </p>
      ) : (
        <p>
          {status
            ? status.configured
              ? "Not connected"
              : "Gmail OAuth is not configured on this server."
            : "Checking configuration…"}
        </p>
      )}
      {status?.configured && (
        <button
          className="button button-primary"
          type="button"
          disabled={busy}
          onClick={() => void act(!status.account)}
        >
          {busy ? "Please wait…" : status.account ? "Disconnect Gmail" : "Connect Gmail"}
        </button>
      )}
      {!status && message && (
        <button
          type="button"
          className="text-button"
          onClick={() => setAttempt((value) => value + 1)}
        >
          Retry
        </button>
      )}
      {message && <p role="status">{message}</p>}
      <p className="connector-note">
        <ShieldCheck size={18} aria-hidden="true" /> Connection stays within this session and
        expires automatically. No background synchronization.
      </p>
    </section>
  );
}
