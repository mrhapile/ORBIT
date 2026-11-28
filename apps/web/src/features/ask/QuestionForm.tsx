import { ArrowRight, CalendarDays, FolderOpen, RotateCcw, Search } from "lucide-react";
import type { FormEvent } from "react";
import type { Project } from "../../api/client";
import { ErrorNotice, Loading } from "../../ui/Feedback";

type Props = {
  projects: Project[];
  projectsLoading: boolean;
  projectsError: string | null;
  retryProjects: () => void;
  projectId: string | null;
  asOf: string;
  dateValid: boolean;
  question: string;
  busy: boolean;
  onProject: (value: string) => void;
  onDate: (value: string) => void;
  onNow: () => void;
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
      <div className="context-controls">
        <div className="field project-field">
          <label htmlFor="project-select">
            <FolderOpen size={16} aria-hidden="true" /> Project
          </label>
          <select
            id="project-select"
            value={props.projectId ?? ""}
            disabled={props.projectsLoading || !!props.projectsError}
            onChange={(event) => props.onProject(event.target.value)}
          >
            <option value="">Infer from question</option>
            {props.projects.map((project) => (
              <option key={project.project_id} value={project.project_id}>
                {project.name}
              </option>
            ))}
          </select>
        </div>
        <div className="field date-field">
          <label htmlFor="as-of">
            <CalendarDays size={16} aria-hidden="true" /> As of{" "}
            <span className="timezone">IST</span>
          </label>
          <div className="date-row">
            <input
              id="as-of"
              type="datetime-local"
              step="1"
              required
              value={props.asOf}
              onChange={(event) => props.onDate(event.target.value)}
            />
            <button
              type="button"
              className="icon-button"
              onClick={props.onNow}
              title="Set current time"
              aria-label="Set current time"
            >
              <RotateCcw size={17} aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
      {props.projectsLoading && <Loading label="Loading accessible projects…" />}
      {props.projectsError && (
        <ErrorNotice message={props.projectsError} retry={props.retryProjects} />
      )}
      {!props.dateValid && (
        <p className="field-error" role="alert">
          Choose a valid date and time.
        </p>
      )}
      {!props.projectsLoading &&
        !props.projectsError &&
        props.projects.length === 0 &&
        props.dateValid && (
          <p className="field-hint">
            No projects are available for this account at the selected time.
          </p>
        )}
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
