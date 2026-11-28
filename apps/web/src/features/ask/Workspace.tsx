import { ArrowRight, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  ask,
  errorMessage,
  getProjects,
  getSource,
  isUnauthorized,
  type Citation,
  type DecisionAnswer,
  type Project,
  type Session,
} from "../../api/client";
import { Brand } from "../../ui/Brand";
import { ErrorNotice, Loading } from "../../ui/Feedback";
import { currentIstInput, toApiInstant } from "../../ui/time";
import { EvidencePanel, type PreviewState } from "../evidence/EvidencePanel";
import { AnswerPanel, AskEmpty } from "./AnswerPanel";
import { QuestionForm } from "./QuestionForm";
import { Sidebar } from "./Sidebar";

type ProjectsState =
  { kind: "loading" } | { kind: "ready"; projects: Project[] } | { kind: "error"; message: string };

type AnswerState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "ready"; answer: DecisionAnswer; question: string }
  | { kind: "error"; message: string };

type Props = {
  session: Session;
  onSignOut: () => void;
  onSessionExpired: () => void;
};

export function Workspace({ session, onSignOut, onSessionExpired }: Props) {
  const [asOfInput, setAsOfInput] = useState(currentIstInput);
  const [projectId, setProjectId] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [projectState, setProjectState] = useState<ProjectsState>({ kind: "loading" });
  const [answerState, setAnswerState] = useState<AnswerState>({ kind: "idle" });
  const [preview, setPreview] = useState<PreviewState | null>(null);
  const [reloadProjects, setReloadProjects] = useState(0);
  const queryRequest = useRef<AbortController | null>(null);
  const sourceRequest = useRef<AbortController | null>(null);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const asOf = toApiInstant(asOfInput);

  const invalidateAnswer = useCallback(() => {
    queryRequest.current?.abort();
    queryRequest.current = null;
    sourceRequest.current?.abort();
    sourceRequest.current = null;
    trigger.current = null;
    setPreview(null);
    setAnswerState({ kind: "idle" });
  }, []);

  useEffect(() => {
    if (!asOf) return;
    const controller = new AbortController();
    setProjectState({ kind: "loading" });
    getProjects(asOf, controller.signal)
      .then((projects) => {
        if (controller.signal.aborted) return;
        setProjectState({ kind: "ready", projects });
        setProjectId((previous) =>
          previous === null
            ? (projects[0]?.project_id ?? "")
            : projects.some((project) => project.project_id === previous)
              ? previous
              : "",
        );
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (isUnauthorized(error)) onSessionExpired();
        else setProjectState({ kind: "error", message: errorMessage(error) });
      });
    return () => controller.abort();
  }, [asOf, reloadProjects, onSessionExpired]);

  useEffect(
    () => () => {
      queryRequest.current?.abort();
      sourceRequest.current?.abort();
    },
    [],
  );

  function changeDate(value: string) {
    if (value === asOfInput) return;
    invalidateAnswer();
    setProjectState({ kind: "loading" });
    setAsOfInput(value);
  }

  function changeProject(value: string) {
    if (value === projectId) return;
    invalidateAnswer();
    setProjectId(value);
  }

  function changeQuestion(value: string) {
    if (value === question) return;
    invalidateAnswer();
    setQuestion(value);
  }

  async function submit(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    if (!asOf || !question.trim() || projectState.kind !== "ready" || queryRequest.current) return;
    invalidateAnswer();
    const controller = new AbortController();
    queryRequest.current = controller;
    setAnswerState({ kind: "loading" });
    const submitted = question.trim();
    const authorizedProject = projectState.projects.find(
      (project) => project.project_id === projectId,
    );
    try {
      const answer = await ask(
        {
          question: submitted,
          as_of: asOf,
          ...(authorizedProject ? { project_id: authorizedProject.project_id } : {}),
        },
        controller.signal,
      );
      if (queryRequest.current === controller && !controller.signal.aborted) {
        setAnswerState({ kind: "ready", answer, question: submitted });
      }
    } catch (error) {
      if (queryRequest.current !== controller || controller.signal.aborted) return;
      if (isUnauthorized(error)) onSessionExpired();
      else setAnswerState({ kind: "error", message: errorMessage(error) });
    } finally {
      if (queryRequest.current === controller) queryRequest.current = null;
    }
  }

  async function openSource(citation: Citation, button?: HTMLButtonElement) {
    if (answerState.kind !== "ready" || !answerState.answer.project_id) return;
    const {
      project_id: answerProject,
      as_of: answerTime,
      snapshot_id: answerSnapshot,
    } = answerState.answer;
    sourceRequest.current?.abort();
    const controller = new AbortController();
    sourceRequest.current = controller;
    if (button) trigger.current = button;
    setPreview({ kind: "loading", citation });
    try {
      const source = await getSource(
        citation.source_id,
        answerProject,
        answerTime,
        controller.signal,
      );
      if (sourceRequest.current === controller && !controller.signal.aborted) {
        if (answerSnapshot && source.snapshot_id !== answerSnapshot) {
          setPreview({
            kind: "error",
            citation,
            message: "The recorded snapshot changed. Ask again to refresh the evidence.",
          });
        } else {
          setPreview({ kind: "ready", citation, source });
        }
      }
    } catch (error) {
      if (sourceRequest.current !== controller || controller.signal.aborted) return;
      if (isUnauthorized(error)) onSessionExpired();
      else setPreview({ kind: "error", citation, message: errorMessage(error) });
    } finally {
      if (sourceRequest.current === controller) sourceRequest.current = null;
    }
  }

  function closeSource() {
    sourceRequest.current?.abort();
    sourceRequest.current = null;
    setPreview(null);
    const previous = trigger.current;
    trigger.current = null;
    requestAnimationFrame(() => {
      if (previous?.isConnected) previous.focus();
    });
  }

  const projects = projectState.kind === "ready" ? projectState.projects : [];
  const selectedProject = projects.find((project) => project.project_id === projectId);

  return (
    <div className="app-shell">
      <Sidebar
        session={session}
        projects={projects}
        projectId={projectId}
        onSelect={changeProject}
        onSignOut={onSignOut}
      />
      <div className="workspace-shell">
        <header className="workspace-topbar">
          <div className="mobile-brand">
            <Brand />
          </div>
          <div className="breadcrumbs">
            <span>Workspace</span>
            <ArrowRight size={13} aria-hidden="true" />
            <strong>Ask Continuum</strong>
          </div>
          <div className="workspace-role">
            <ShieldCheck size={16} aria-hidden="true" /> {session.role} access
          </div>
          <button type="button" className="mobile-sign-out text-button" onClick={onSignOut}>
            Sign out
          </button>
        </header>
        <main className="workspace-main">
          <div className="workspace-content">
            <div className="page-heading">
              <div>
                <p className="page-context">
                  {selectedProject ? selectedProject.name : "Organizational memory"}
                </p>
                <h1>Ask Continuum</h1>
                <p>Find the approved decision, why it changed, and the evidence behind it.</p>
              </div>
            </div>
            <QuestionForm
              projects={projects}
              projectsLoading={!!asOf && projectState.kind === "loading"}
              projectsError={projectState.kind === "error" ? projectState.message : null}
              retryProjects={() => setReloadProjects((value) => value + 1)}
              projectId={projectId}
              asOf={asOfInput}
              dateValid={!!asOf}
              question={question}
              busy={answerState.kind === "loading"}
              onProject={changeProject}
              onDate={changeDate}
              onNow={() => changeDate(currentIstInput())}
              onQuestion={changeQuestion}
              onAsk={submit}
            />
            <div className="results-area" aria-label="Question result">
              {answerState.kind === "idle" && <AskEmpty onSuggestion={changeQuestion} />}
              {answerState.kind === "loading" && (
                <div className="answer-loading">
                  <Loading label="Resolving the approved decision…" />
                </div>
              )}
              {answerState.kind === "error" && (
                <ErrorNotice message={answerState.message} retry={() => void submit()} />
              )}
              {answerState.kind === "ready" && (
                <AnswerPanel
                  answer={answerState.answer}
                  question={answerState.question}
                  openCitation={openSource}
                  activeSource={preview?.citation.source_id}
                />
              )}
            </div>
          </div>
        </main>
      </div>
      {preview && (
        <EvidencePanel
          preview={preview}
          onClose={closeSource}
          onRetry={() => void openSource(preview.citation)}
        />
      )}
    </div>
  );
}
