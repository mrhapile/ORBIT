import { useEffect, useRef, useState } from "react";
import { ListChecks, Mail, MessagesSquare, ShieldCheck } from "lucide-react";
import { GmailEvidenceSearch } from "./GmailEvidenceSearch";
import {
  disconnectConnector,
  connectorStatus,
  startConnector,
  errorMessage,
  isUnauthorized,
  type ConnectorStatus,
  type ConnectorProvider,
  type ViewerRole,
} from "../../api/client";

export function Connectors({
  role,
  onSessionExpired,
}: {
  role: ViewerRole;
  onSessionExpired: () => void;
}) {
  const [callback] = useState(() => {
    const query = new URLSearchParams(window.location.search);
    return { result: query.get("connector"), provider: query.get("provider") ?? "gmail" };
  });
  useEffect(() => {
    if (callback.result) window.history.replaceState(null, "", "/app#connectors");
  }, [callback]);
  if (role === "External")
    return (
      <section className="question-card">
        <p>Connections are available only to Staff and Manager accounts.</p>
      </section>
    );
  return (
    <div className="connector-list">
      {(["gmail", "slack", "jira"] as const).map((provider) => (
        <ConnectorPanel
          key={provider}
          provider={provider}
          callbackResult={callback.provider === provider ? callback.result : null}
          onSessionExpired={onSessionExpired}
        />
      ))}
    </div>
  );
}

function ConnectorPanel({
  provider,
  callbackResult,
  onSessionExpired,
}: {
  provider: ConnectorProvider;
  callbackResult: string | null;
  onSessionExpired: () => void;
}) {
  const {
    name,
    icon: Icon,
    description,
  } = {
    gmail: {
      name: "Gmail",
      icon: Mail,
      description:
        "Connect a test Gmail account through Google consent. Sync and search one test label without adding email to the approved decision ledger.",
    },
    slack: {
      name: "Slack",
      icon: MessagesSquare,
      description:
        "Authorize read-only access to public channels in your test Slack workspace. This phase verifies your workspace identity only; no messages are imported or used in answers yet.",
    },
    jira: {
      name: "Jira",
      icon: ListChecks,
      description:
        "Authorize read-only access to your configured Jira Cloud test site. This phase verifies your account and site only; no issues or comments are imported or used in answers yet.",
    },
  }[provider];
  const [status, setStatus] = useState<ConnectorStatus | null>(null);
  const [message, setMessage] = useState(
    callbackResult === "connected"
      ? `${name} returned from authorization. See connection status above.`
      : callbackResult === "failed"
        ? "Authorization was not completed. You can try again."
        : "",
  );
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const pending = useRef<AbortController | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    pending.current = controller;
    connectorStatus(provider, controller.signal)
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
  }, [provider, onSessionExpired, attempt]);

  async function act(connect: boolean) {
    if (busy) return;
    const controller = new AbortController();
    pending.current?.abort();
    pending.current = controller;
    setBusy(true);
    setMessage("");
    try {
      if (connect) {
        const url = await startConnector(provider, controller.signal);
        if (!controller.signal.aborted) window.location.assign(url);
      } else {
        await disconnectConnector(provider, controller.signal);
        if (!controller.signal.aborted) {
          setStatus((previous) => previous && { ...previous, account: null });
          setMessage(
            `Disconnected from this workspace session. Manage ${name} account grants separately.`,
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

  const wrongOrigin = Boolean(status?.origin && status.origin !== window.location.origin);
  return (
    <section className="question-card connector-panel" aria-label={`${name} connection`}>
      <div className="connector-heading">
        <Icon size={30} aria-hidden="true" />
        <div>
          <h2>{name}</h2>
          <p>Read-only authorization</p>
        </div>
      </div>
      <p>{description}</p>
      {status?.account ? (
        <p className="connector-account">
          <strong>Connected:</strong> {status.account}
        </p>
      ) : (
        <p>
          {status
            ? status.configured
              ? "Not connected"
              : `${name} OAuth is not configured on this server.`
            : "Checking configuration…"}
        </p>
      )}
      {wrongOrigin && (
        <p role="status">Open Continuum at {status?.origin} to establish this connection.</p>
      )}
      {status?.configured && (
        <button
          className="button button-primary"
          type="button"
          disabled={busy || (wrongOrigin && !status.account)}
          onClick={() => void act(!status.account)}
        >
          {busy ? "Please wait…" : status.account ? `Disconnect ${name}` : `Connect ${name}`}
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
      {provider === "gmail" && status?.account && (
        <GmailEvidenceSearch
          key={status.account}
          onSessionExpired={onSessionExpired}
          onConnectionExpired={() => {
            setStatus((previous) => previous && { ...previous, account: null });
            setMessage("Gmail authorization expired or changed. Reconnect and try again.");
          }}
        />
      )}
      <p className="connector-note">
        <ShieldCheck size={18} aria-hidden="true" /> Connection stays within this session and
        expires automatically. No background synchronization.
      </p>
    </section>
  );
}
