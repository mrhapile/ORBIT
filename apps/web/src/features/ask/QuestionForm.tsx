import { ArrowRight, Search } from "lucide-react";
import type { FormEvent } from "react";
import { ContextControls, type ContextProps } from "../workspace/ContextControls";

type Props = ContextProps & {
  question: string;
  busy: boolean;
  onQuestion: (value: string) => void;
  onAsk: (event: FormEvent<HTMLFormElement>) => void;
};

export function QuestionForm(props: Props) {
  const canAsk =
    props.dateValid &&
    !props.projectsLoading &&
    !props.projectsError &&
    Boolean(props.question.trim()) &&
    !props.busy;
  return (
    <form className="question-card" onSubmit={props.onAsk}>
      <ContextControls {...props} allowInference />
      <div className="question-input-wrap">
        <label htmlFor="question">Your question</label>
        <div className="question-input">
          <Search size={21} aria-hidden="true" />
          <textarea
            id="question"
            rows={3}
            maxLength={2000}
            required
            value={props.question}
            placeholder="What is the approved release window, and why did it change?"
            onChange={(event) => props.onQuestion(event.target.value)}
          />
        </div>
      </div>
      <div className="question-footer">
        <span className="question-hint">Answers use evidence available at the selected time.</span>
        <button className="button button-primary" type="submit" disabled={!canAsk}>
          {props.busy ? "Resolving…" : "Ask Continuum"} <ArrowRight size={18} aria-hidden="true" />
        </button>
      </div>
    </form>
  );
}
