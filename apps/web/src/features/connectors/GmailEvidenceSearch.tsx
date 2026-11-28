import { useEffect, useRef, useState, type FormEvent } from "react";
import { Search } from "lucide-react";
import {
  ApiError,
  errorMessage,
  isUnauthorized,
  searchGmail,
  type GmailSearchResult,
} from "../../api/client";

export function GmailEvidenceSearch({
  onSessionExpired,
  onConnectionExpired,
}: {
  onSessionExpired: () => void;
  onConnectionExpired: () => void;
}) {
  const [label, setLabel] = useState("Continuum Demo");
  const [query, setQuery] = useState("");
  const [asOf, setAsOf] = useState("");
  const [result, setResult] = useState<GmailSearchResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [consent, setConsent] = useState(false);
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  useEffect(() => {
    const clear = () => {
      pending.current?.abort();
      setResult(null);
      setBusy(false);
      setConsent(false);
    };
    window.addEventListener("pagehide", clear);
    return () => window.removeEventListener("pagehide", clear);
  }, []);
  useEffect(() => {
    if (!result) return;
    const timer = window.setTimeout(() => setResult(null), 120_000);
    return () => window.clearTimeout(timer);
  }, [result]);

  async function run(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !label.trim() || !query.trim() || !consent) return;
    setResult(null);
    setError("");
    const controller = new AbortController();
    pending.current?.abort();
    pending.current = controller;
    setBusy(true);
    try {
      const cutoff = asOf ? new Date(asOf) : new Date();
      if (!Number.isFinite(cutoff.getTime())) throw new Error("Invalid date");
      const response = await searchGmail(
        {
          label: label.trim(),
          query: query.trim(),
          as_of: cutoff.toISOString(),
          confirm_read: true,
        },
        controller.signal,
      );
      if (!controller.signal.aborted) setResult(response);
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (isUnauthorized(failure)) onSessionExpired();
      else if (failure instanceof ApiError && failure.status === 409) onConnectionExpired();
      else
        setError(
          failure instanceof ApiError && failure.status === 404
            ? "Create the exact label in Gmail and apply it to your test messages, then retry."
            : errorMessage(failure),
        );
    } finally {
      if (!controller.signal.aborted) {
        setBusy(false);
        setConsent(false);
      }
    }
  }

  return (
    <div className="connected-evidence-search">
      <div>
        <p className="page-context">LIVE EVIDENCE PILOT</p>
        <h3>Search labelled email</h3>
        <p>
          Sync and search up to 20 messages from one user-created label. Results are email excerpts,
          not approved decisions.
        </p>
      </div>
      <form onSubmit={run} className="connected-search-form">
        <label>
          Gmail label{" "}
          <input
            value={label}
            maxLength={120}
            required
            disabled={busy}
            onChange={(event) => {
              setLabel(event.target.value);
              setResult(null);
              setConsent(false);
            }}
          />
        </label>
        <label>
          Search question{" "}
          <input
            value={query}
            maxLength={200}
            minLength={2}
            required
            disabled={busy}
            placeholder="Why was the release postponed?"
            onChange={(event) => {
              setQuery(event.target.value);
              setResult(null);
              setConsent(false);
            }}
          />
        </label>
        <label>
          Received by (optional, local time){" "}
          <input
            type="datetime-local"
            value={asOf}
            disabled={busy}
            onChange={(event) => {
              setAsOf(event.target.value);
              setResult(null);
              setConsent(false);
            }}
          />
        </label>
        <label className="connected-consent">
          <input
            type="checkbox"
            checked={consent}
            disabled={busy}
            onChange={(event) => setConsent(event.target.checked)}
          />{" "}
          I authorize a fresh read of this test label for this search.
        </label>
        <button
          type="submit"
          className="button button-primary"
          disabled={busy || !consent || !label.trim() || query.trim().length < 2}
        >
          <Search size={17} aria-hidden="true" />
          {busy ? "Syncing and searching…" : "Sync & search"}
        </button>
      </form>
      {busy && <p role="status">Reading selected Gmail messages. This can take a few seconds.</p>}
      {error && <p role="alert">{error}</p>}
      {result && (
        <div className="connected-results" aria-label="Gmail evidence results">
          <p role="status">
            {result.scanned} messages checked · {result.skipped} skipped · {result.hits.length}{" "}
            matching excerpts{result.limited ? " · limited sample" : ""}
          </p>
          <p className="connected-note">
            Received by {new Date(result.as_of).toLocaleString()}. Label membership is current, not
            historical.
          </p>
          {!result.hits.length && (
            <p>
              No matching evidence in this sample. Try more specific keywords or a later cutoff.
            </p>
          )}
          {result.hits.map((hit) => (
            <article key={hit.source_id} className="connected-hit">
              <p className="connected-note">
                Gmail · {new Date(hit.occurred_at).toLocaleString()} · Unapproved evidence
              </p>
              <h4>{hit.title}</h4>
              <blockquote>
                {hit.excerpt}
                {hit.truncated ? " …" : ""}
              </blockquote>
              <p className="connected-note">
                Message ID: <code>{hit.source_id}</code>
              </p>
            </article>
          ))}
          <button className="text-button" type="button" onClick={() => setResult(null)}>
            Clear results
          </button>
        </div>
      )}
      <p className="connected-note">
        No attachment retrieval, disk storage, background processing, or Gemini transfer. Each
        search reads the selected label again. Results clear after two minutes.
      </p>
      <p className="connected-note">
        Continuum uses authorized Gmail information for the requested user-facing search, in
        accordance with the{" "}
        <a
          href="https://developers.google.com/workspace/workspace-api-user-data-developer-policy"
          target="_blank"
          rel="noreferrer"
        >
          Google Workspace User Data Policy
        </a>
        , including Limited Use requirements.
      </p>
    </div>
  );
}
