import {
  AlertCircle,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Clock3,
  FileText,
  MessageSquare,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { useEffect, useRef, type MouseEvent } from "react";
import type { Citation, DecisionAnswer } from "../../api/client";
import { displayIst } from "../../ui/time";

export type OpenCitation = (citation: Citation, trigger: HTMLButtonElement) => void;

const relationshipLabels: Record<string, string> = {
  approved_decision: "Approved record",
  previous_approved_decision: "Previous decision",
  confirmation: "Meeting confirmation",
  competing_approval: "Competing approval",
};

export function citationLabel(citation: Citation): string {
  return relationshipLabels[citation.relationship] ?? "Supporting evidence";
}

function CitationButton({
  citation,
  open,
  active,
}: {
  citation: Citation;
  open: OpenCitation;
  active?: boolean;
}) {
  function select(event: MouseEvent<HTMLButtonElement>) {
    open(citation, event.currentTarget);
  }
  return (
    <button
      type="button"
      className={"citation-chip" + (active ? " citation-chip-active" : "")}
      onClick={select}
      aria-label={`Open ${citation.source_id}, ${citationLabel(citation)}`}
    >
      {citation.source_type === "meeting" ? (
        <MessageSquare size={15} aria-hidden="true" />
      ) : (
        <FileText size={15} aria-hidden="true" />
      )}
      <span className="mono">{citation.source_id}</span>
      <span>{citationLabel(citation)}</span>
      <ArrowRight size={15} aria-hidden="true" />
    </button>
  );
}

const statusLabels: Record<DecisionAnswer["status"], string> = {
  answered: "Approved decision",
  partial: "Partial evidence",
  ambiguous: "Conflicting decisions",
  insufficient_evidence: "Insufficient evidence",
  needs_clarification: "Clarification needed",
  unavailable: "Unavailable",
};

export function AnswerPanel({
  answer,
  question,
  openCitation,
  activeSource,
}: {
  answer: DecisionAnswer;
  question: string;
  openCitation: OpenCitation;
  activeSource?: string;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const citations = answer.citations ?? [];
  const alternatives = answer.alternatives ?? [];
  const approved = answer.status === "answered" || answer.status === "partial";
  const reasonCitation = citations.find(
    (citation) => citation.source_id === answer.business_reason_source_id,
  );

  useEffect(() => {
    heading.current?.focus();
  }, [answer]);

  return (
    <article className="answer-card" aria-labelledby="answer-title">
      <div className="answer-top">
        <div className="answer-label">
          <span className="answer-icon">
            <Sparkles size={17} aria-hidden="true" />
          </span>{" "}
          Resolution
        </div>
        <span className={`status-pill status-${answer.status}`}>
          {answer.status === "answered" ? (
            <CheckCircle2 size={15} aria-hidden="true" />
          ) : (
            <AlertCircle size={15} aria-hidden="true" />
          )}
          {statusLabels[answer.status]}
        </span>
      </div>
      <p className="answered-question">{question}</p>
      <h2
        id="answer-title"
        ref={heading}
        tabIndex={-1}
        className={approved ? "decision-value" : "result-title"}
      >
        {approved && answer.value ? answer.value : statusLabels[answer.status]}
      </h2>
      <div className="answer-context">
        {answer.project && <span>{answer.project}</span>}
        {answer.topic && <span>{answer.topic}</span>}
        <span>
          <Clock3 size={15} aria-hidden="true" /> As of {displayIst(answer.as_of)}
        </span>
      </div>
      {approved ? (
        <>
          <div className="answer-section">
            <h3>{answer.previous_value ? "Why did it change?" : "Decision rationale"}</h3>
            <p>
              {answer.business_reason ??
                "The approved value is established, but the available evidence does not provide a reason."}
            </p>
            {reasonCitation && (
              <CitationButton
                citation={reasonCitation}
                open={openCitation}
                active={activeSource === reasonCitation.source_id}
              />
            )}
          </div>
          {answer.previous_value && (
            <div className="answer-section">
              <h3>Decision history</h3>
              <div className="decision-compare">
                <div className="previous-decision">
                  <span>PREVIOUS</span>
                  <strong>{answer.previous_value}</strong>
                </div>
                <ArrowRight size={20} className="compare-arrow" aria-hidden="true" />
                <div className="current-decision">
                  <span>APPROVED AT THIS TIME</span>
                  <strong>{answer.value}</strong>
                </div>
              </div>
            </div>
          )}
          <div className="answer-section">
            <h3>Why this answer is authoritative</h3>
            <p>{answer.selection_reason ?? answer.message}</p>
            <div className="decision-meta">
              {answer.author_name && (
                <span>
                  <ShieldCheck size={16} aria-hidden="true" /> Recorded by {answer.author_name}
                </span>
              )}
              {answer.effective_at && (
                <span>
                  <Clock3 size={16} aria-hidden="true" /> Effective{" "}
                  {displayIst(answer.effective_at)}
                </span>
              )}
            </div>
          </div>
          {alternatives.length > 0 && (
            <div className="answer-section">
              <h3>Unapproved alternatives</h3>
              {alternatives.map((alternative, index) => {
                const citation = citations.find((item) => item.source_id === alternative.source_id);
                return (
                  <div className="alternative-row" key={alternative.source_id + index}>
                    <span>{alternative.value}</span>
                    <span className="alternative-badge">Not approved</span>
                    {citation ? (
                      <button
                        type="button"
                        className="alternative-source mono"
                        aria-label={`Open ${citation.source_id} for unapproved alternative`}
                        onClick={(event) => openCitation(citation, event.currentTarget)}
                      >
                        {citation.source_id} <ArrowRight size={13} aria-hidden="true" />
                      </button>
                    ) : (
                      <span className="mono">{alternative.source_id}</span>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </>
      ) : (
        <p className="resolution-message">
          {answer.status === "unavailable"
            ? "The requested organizational knowledge is unavailable."
            : answer.message}
        </p>
      )}
      {citations.length > 0 && (
        <div className="answer-section evidence-section">
          <h3>
            <BookOpen size={18} aria-hidden="true" /> Evidence{" "}
            <span className="count-pill">{citations.length}</span>
          </h3>
          <div className="citation-list">
            {citations.map((citation) => (
              <CitationButton
                key={citation.source_id}
                citation={citation}
                open={openCitation}
                active={activeSource === citation.source_id}
              />
            ))}
          </div>
        </div>
      )}
      {answer.snapshot_id && (
        <div className="answer-footer">
          <span className="dot" /> Recorded snapshot{" "}
          <span className="mono">{answer.snapshot_id.slice(0, 10)}</span>
        </div>
      )}
    </article>
  );
}

const suggestions = [
  {
    title: "Release window",
    question: "What is the approved release window, and why did it change?",
  },
  {
    title: "Retention period",
    question: "What is the approved retention period, and why did it change?",
  },
  {
    title: "Review requirement",
    question: "What is the approved review requirement, and why did it change?",
  },
];

export function AskEmpty({ onSuggestion }: { onSuggestion: (question: string) => void }) {
  return (
    <section className="empty-state" aria-labelledby="empty-title">
      <div className="empty-icon">
        <BookOpen size={27} aria-hidden="true" />
      </div>
      <h2 id="empty-title">Start with a question</h2>
      <p>
        Explore approved decisions, their previous versions and the evidence behind each change.
      </p>
      <div className="suggestions">
        {suggestions.map((suggestion) => (
          <button
            type="button"
            key={suggestion.title}
            onClick={() => onSuggestion(suggestion.question)}
          >
            <span>{suggestion.title}</span>
            <ArrowRight size={16} aria-hidden="true" />
          </button>
        ))}
      </div>
    </section>
  );
}
