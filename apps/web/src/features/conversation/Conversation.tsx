import { Send, Sparkles, FileText, RotateCcw } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  chat,
  chatCapabilities,
  errorMessage,
  isUnauthorized,
  type ConversationAnswer,
  type ConversationContext,
} from "../../api/client";
import { ErrorNotice, Loading } from "../../ui/Feedback";
import type { ExplorerProps } from "../workspace/explorer";

type Turn = { question: string; result: ConversationAnswer };

export function Conversation({
  project,
  asOf,
  onSessionExpired,
  openEvidence,
  clearPreview,
}: ExplorerProps) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [geminiAvailable, setGeminiAvailable] = useState(false);
  const [allowGemini, setAllowGemini] = useState(false);
  const pending = useRef<AbortController | null>(null);
  const context = useRef<ConversationContext | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  useEffect(() => {
    const controller = new AbortController();
    chatCapabilities(controller.signal)
      .then((available) => {
        if (!controller.signal.aborted) setGeminiAvailable(available);
      })
      .catch((failure) => {
        if (!controller.signal.aborted && isUnauthorized(failure)) onSessionExpired();
      });
    return () => controller.abort();
  }, [onSessionExpired]);

  function reset() {
    pending.current?.abort();
    pending.current = null;
    context.current = null;
    clearPreview();
    setTurns([]);
    setQuestion("");
    setError(null);
    setBusy(false);
    setAllowGemini(false);
  }

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!question.trim() || pending.current) return;
    clearPreview();
    setError(null);
    setBusy(true);
    const controller = new AbortController();
    pending.current = controller;
    const submitted = question.trim();
    try {
      const result = await chat(
        {
          question: submitted,
          project_id: project.project_id,
          as_of: asOf,
          context: context.current,
          allow_cloud_model: geminiAvailable && allowGemini,
        },
        controller.signal,
      );
      if (controller.signal.aborted || pending.current !== controller) return;
      context.current = result.context ?? null;
      setTurns((previous) => [...previous, { question: submitted, result }].slice(-20));
      setQuestion("");
      setAllowGemini(false);
    } catch (failure) {
      if (!controller.signal.aborted) {
        if (isUnauthorized(failure)) onSessionExpired();
        else setError(errorMessage(failure));
      }
    } finally {
      if (pending.current === controller) {
        pending.current = null;
        setBusy(false);
      }
    }
  }

  return (
    <section className="explorer-section" aria-label="Conversation">
      <div className="explorer-toolbar">
        <div>
          <h2>Thread</h2>
          <p className="muted">Follow up without repeating the project or decision topic.</p>
        </div>
        <button className="button button-outline" type="button" onClick={reset}>
          <RotateCcw size={16} /> New conversation
        </button>
      </div>
      <div className="chat-thread" aria-live="polite">
        {turns.length === 0 && (
          <div className="explorer-empty">
            <Sparkles size={28} />
            <h3>Ask about {project.name}</h3>
            <p>Start with a decision, then ask what changed or why.</p>
          </div>
        )}
        {turns.map(({ question: asked, result }, index) => (
          <div className="chat-turn" key={index}>
            <p className="chat-question">{asked}</p>
            <article className="explorer-card chat-reply">
              <p className="page-context">
                {result.mode === "gemini_model"
                  ? "Gemini assisted · verified evidence"
                  : result.mode === "local_model"
                    ? "Local model assisted · verified evidence"
                    : result.mode === "fallback"
                      ? "Verified fallback"
                      : "Verified context"}
              </p>
              <p>{result.reply}</p>
              <div className="decision-actions">
                {result.answer.citations?.map((citation) => (
                  <button
                    key={citation.source_id}
                    className="button button-outline"
                    type="button"
                    aria-label={`Open source ${citation.source_id}`}
                    onClick={(event) => {
                      if (result.answer.project_id && result.answer.snapshot_id)
                        openEvidence(
                          citation,
                          {
                            projectId: result.answer.project_id,
                            asOf: result.answer.as_of,
                            snapshotId: result.answer.snapshot_id,
                          },
                          event.currentTarget,
                        );
                    }}
                  >
                    <FileText size={15} />
                    {citation.source_id}
                  </button>
                ))}
              </div>
            </article>
          </div>
        ))}
        {busy && <Loading label="Finding verified context…" />}
      </div>
      {error && <ErrorNotice message={error} retry={() => void submit()} />}
      <form className="explorer-card chat-compose" onSubmit={submit}>
        <label htmlFor="chat-question">Your message</label>
        <textarea
          id="chat-question"
          rows={3}
          maxLength={2000}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              void submit();
            }
          }}
          placeholder="When are we shipping?"
          disabled={busy}
        />
        {geminiAvailable && (
          <label className="chat-cloud-consent">
            <input
              type="checkbox"
              checked={allowGemini}
              onChange={(event) => setAllowGemini(event.target.checked)}
              disabled={busy}
            />
            <span>
              Use Gemini for this question if needed. The question text is sent to Google; never
              enter confidential information.
            </span>
          </label>
        )}
        <div className="chat-composer-footer">
          <span className="chat-composer-hint">Enter to send · Shift+Enter for a new line</span>
          <button
            className="button button-primary"
            type="submit"
            disabled={busy || !question.trim()}
          >
            Send <Send size={16} />
          </button>
        </div>
      </form>
    </section>
  );
}
