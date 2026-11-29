import { useEffect, useRef, useState } from "react";
import { post, type RecordItem } from "./api";

type Answer = {
  answer: string;
  classification: string;
  facts?: unknown;
  metrics?: unknown;
  citations: string[];
  limitations?: string[];
};

const suggestions = [
  "What does our operational overview show?",
  "Which mandatory controls are missing?",
  "Where are the biggest bottlenecks?",
  "Which findings have been resolved?",
];

export function AnalystConversation({
  path,
  processId,
  inspectEvidence,
}: {
  path: string;
  processId: string;
  inspectEvidence: (citation: string) => Promise<RecordItem>;
}) {
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<{ question: string; answer: Answer }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  async function ask(query: string) {
    const controller = new AbortController();
    pending.current?.abort();
    pending.current = controller;
    setBusy(true);
    setError("");
    try {
      const answer = await post<Answer>(
        `${path}/analyst/ask`,
        { question: query, process_id: processId || null },
        controller.signal,
      );
      if (!controller.signal.aborted) {
        setTurns((history) => [...history, { question: query, answer }].slice(-12));
        setQuestion("");
      }
    } catch (error) {
      if (!controller.signal.aborted)
        setError(error instanceof Error ? error.message : "Request failed.");
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return (
    <section className="orbit-card">
      <h2>Ask an operational question</h2>
      <div aria-live="polite">
        {turns.map(({ question: asked, answer }, index) => (
          <article className="orbit-analyst-answer" key={index}>
            <h3>{asked}</h3>
            <p>
              <span className="orbit-badge">{answer.classification.replaceAll("_", " ")}</span>{" "}
              {answer.answer}
            </p>
            {(answer.facts != null || answer.metrics != null) && (
              <details>
                <summary>Supporting calculations and records</summary>
                <pre>{JSON.stringify(answer.facts ?? answer.metrics, null, 2)}</pre>
              </details>
            )}
            {answer.citations.length > 0 && (
              <ul className="orbit-analyst-citations" aria-label="Evidence citations">
                {answer.citations.map((citation, source) => (
                  <li key={citation}>
                    <button
                      onClick={() => {
                        void inspectEvidence(citation).catch((error: unknown) => {
                          setError(
                            error instanceof Error ? error.message : "Evidence unavailable.",
                          );
                        });
                      }}
                    >
                      Open supporting event {source + 1}
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {answer.limitations?.map((limitation) => (
              <p className="orbit-muted" key={limitation}>
                {limitation}
              </p>
            ))}
          </article>
        ))}
      </div>
      <form
        className="orbit-editor"
        onSubmit={(event) => {
          event.preventDefault();
          void ask(question.trim());
        }}
      >
        <label htmlFor="orbit-analyst-question">Your question</label>
        <input
          id="orbit-analyst-question"
          required
          minLength={3}
          maxLength={500}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="Which mandatory controls are missing?"
        />
        <button className="orbit-primary" disabled={busy || question.trim().length < 3}>
          {busy ? "Checking evidence…" : "Ask analyst"}
        </button>
      </form>
      {error && (
        <p className="orbit-error" role="alert">
          {error}
        </p>
      )}
      {turns.length === 0 &&
        suggestions.map((suggestion) => (
          <button key={suggestion} className="orbit-badge" onClick={() => setQuestion(suggestion)}>
            {suggestion}
          </button>
        ))}
    </section>
  );
}
