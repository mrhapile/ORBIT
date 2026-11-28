import { ArrowRight, Search, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  ask,
  errorMessage,
  getProjects,
  getSource,
  isUnauthorized,
  type Citation,
  type DecisionAnswer,
  type EvidenceContext,
  type EvidenceReference,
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
import { DecisionExplorer } from "../decisions/DecisionExplorer";
import { TimeMachine } from "../timeline/TimeMachine";
import { KnowledgeGraph } from "../graph/KnowledgeGraph";
import { Conversation } from "../conversation/Conversation";
import { ContextControls } from "../workspace/ContextControls";
import { Navigation } from "../workspace/Navigation";
import { QuickSwitch } from "../workspace/QuickSwitch";
import { readWorkspaceView, workspaceViews, type WorkspaceView } from "../workspace/views";
import { Connectors } from "../connectors/Connectors";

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
  const [view, setView] = useState(readWorkspaceView);
  const [topic, setTopic] = useState<string | null>(null);
  const [quickOpen, setQuickOpen] = useState(false);
  const viewRef = useRef(view);
  const previewContext = useRef<EvidenceContext | null>(null);
  const queryRequest = useRef<AbortController | null>(null);
  const sourceRequest = useRef<AbortController | null>(null);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const asOf = toApiInstant(asOfInput);

  const clearPreview = useCallback(() => {
    sourceRequest.current?.abort();
    sourceRequest.current = null;
    trigger.current = null;
    previewContext.current = null;
    setPreview(null);
  }, []);

  useEffect(() => {
    function onShortcut(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        clearPreview();
        setQuickOpen(true);
      }
    }
    document.addEventListener("keydown", onShortcut);
    return () => document.removeEventListener("keydown", onShortcut);
  }, [clearPreview]);

  const invalidateAnswer = useCallback(() => {
    queryRequest.current?.abort();
    queryRequest.current = null;
    clearPreview();
    setAnswerState({ kind: "idle" });
  }, [clearPreview]);

  const navigate = useCallback(
    (next: WorkspaceView, updateHash = true) => {
      if (viewRef.current === next) return;
      viewRef.current = next;
      invalidateAnswer();
      setView(next);
      if (updateHash) window.location.hash = next;
    },
    [invalidateAnswer],
  );

  useEffect(() => {
    const onHash = () => navigate(readWorkspaceView(), false);
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [navigate]);

  const changeTopic = useCallback(
    (value: string | null) => {
      clearPreview();
      setTopic(value);
    },
    [clearPreview],
  );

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
    setTopic(null);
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

  async function openEvidence(
    citation: EvidenceReference,
    context: EvidenceContext,
    button?: HTMLButtonElement,
  ) {
    previewContext.current = context;
    sourceRequest.current?.abort();
    const controller = new AbortController();
    sourceRequest.current = controller;
    if (button) trigger.current = button;
    setPreview({ kind: "loading", citation });
    try {
      const source = await getSource(
        citation.source_id,
        context.projectId,
        context.asOf,
        controller.signal,
      );
      if (sourceRequest.current === controller && !controller.signal.aborted) {
        if (source.snapshot_id !== context.snapshotId) {
          setPreview({
            kind: "error",
            citation,
            message: "The recorded snapshot changed. Refresh the view to reload the evidence.",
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

  function openSource(citation: Citation, button: HTMLButtonElement) {
    if (answerState.kind !== "ready") return;
    const answer = answerState.answer;
    if (!answer.project_id || !answer.snapshot_id) return;
    void openEvidence(
      citation,
      { projectId: answer.project_id, asOf: answer.as_of, snapshotId: answer.snapshot_id },
      button,
    );
  }

  function closeSource() {
    sourceRequest.current?.abort();
    sourceRequest.current = null;
    previewContext.current = null;
    setPreview(null);
    const previous = trigger.current;
    trigger.current = null;
    requestAnimationFrame(() => {
      if (previous?.isConnected) previous.focus();
    });
  }

  const projects = projectState.kind === "ready" ? projectState.projects : [];
  const selectedProject = projects.find((project) => project.project_id === projectId);
  const metadata = workspaceViews.find((entry) => entry.id === view)!;
  const contextProps = {
    projects,
    projectsLoading: !!asOf && projectState.kind === "loading",
    projectsError: projectState.kind === "error" ? projectState.message : null,
    retryProjects: () => setReloadProjects((value) => value + 1),
    projectId,
    asOf: asOfInput,
    dateValid: !!asOf,
    onProject: changeProject,
    onDate: changeDate,
    onNow: () => changeDate(currentIstInput()),
  };

  return (
    <div className="app-shell">
      <Sidebar
        session={session}
        projects={projects}
        projectId={projectId}
        onSelect={changeProject}
        onSignOut={onSignOut}
        view={view}
        onNavigate={navigate}
      />
      <div className="workspace-shell">
        <header className="workspace-topbar">
          <div className="mobile-brand">
            <Brand />
          </div>
          <div className="breadcrumbs">
            <span>Workspace</span>
            <ArrowRight size={13} aria-hidden="true" />
            <strong>{metadata.label}</strong>
          </div>
          <div className="workspace-role">
            <ShieldCheck size={16} aria-hidden="true" /> {session.role} access
          </div>
          <button
            type="button"
            className="quick-switch-trigger"
            aria-label="Quick switch"
            onClick={() => {
              clearPreview();
              setQuickOpen(true);
            }}
          >
            <Search size={15} aria-hidden="true" />
            <span>Jump to</span>
            <kbd className="shortcut">⌘ K</kbd>
          </button>
          <button type="button" className="mobile-sign-out text-button" onClick={onSignOut}>
            Sign out
          </button>
        </header>
        <Navigation current={view} onNavigate={navigate} mobile />
        <main className="workspace-main">
          <div
            className={"workspace-content" + (view === "graph" ? " workspace-content-wide" : "")}
          >
            <div className="page-heading">
              <div>
                <p className="page-context">
                  {selectedProject ? selectedProject.name : "Organizational memory"}
                </p>
                <h1>{metadata.label}</h1>
                <p>{metadata.description}</p>
              </div>
            </div>
            {view === "connectors" ? (
              <Connectors role={session.role} onSessionExpired={onSessionExpired} />
            ) : view === "ask" ? (
              <>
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
              </>
            ) : (
              <>
                <section className="question-card explorer-context" aria-label="Workspace context">
                  <ContextControls {...contextProps} />
                </section>
                {selectedProject && asOf && projectState.kind === "ready" ? (
                  <div
                    key={`${view}:${selectedProject.project_id}:${asOf}`}
                    className="explorer-content"
                  >
                    {view === "chat" && (
                      <Conversation
                        project={selectedProject}
                        asOf={asOf}
                        onSessionExpired={onSessionExpired}
                        openEvidence={openEvidence}
                        clearPreview={clearPreview}
                      />
                    )}
                    {view === "decisions" && (
                      <DecisionExplorer
                        project={selectedProject}
                        asOf={asOf}
                        onSessionExpired={onSessionExpired}
                        openEvidence={openEvidence}
                        clearPreview={clearPreview}
                        onTimeline={(selected) => {
                          changeTopic(selected);
                          navigate("timeline");
                        }}
                      />
                    )}
                    {view === "timeline" && (
                      <TimeMachine
                        project={selectedProject}
                        asOf={asOf}
                        onSessionExpired={onSessionExpired}
                        openEvidence={openEvidence}
                        clearPreview={clearPreview}
                        topic={topic}
                        onTopic={changeTopic}
                        onDate={changeDate}
                      />
                    )}
                    {view === "graph" && (
                      <KnowledgeGraph
                        project={selectedProject}
                        asOf={asOf}
                        onSessionExpired={onSessionExpired}
                        openEvidence={openEvidence}
                        clearPreview={clearPreview}
                      />
                    )}
                  </div>
                ) : (
                  !contextProps.projectsLoading &&
                  !contextProps.projectsError &&
                  asOf && (
                    <div className="explorer-empty">
                      <h2>Select a project</h2>
                      <p>Explore the projects available to your account at this time.</p>
                    </div>
                  )
                )}
              </>
            )}
          </div>
        </main>
      </div>
      {preview && (
        <EvidencePanel
          preview={preview}
          onClose={closeSource}
          onRetry={() => {
            if (previewContext.current) void openEvidence(preview.citation, previewContext.current);
          }}
        />
      )}
      {quickOpen && (
        <QuickSwitch
          projects={projects}
          onNavigate={navigate}
          onProject={changeProject}
          onClose={() => setQuickOpen(false)}
        />
      )}
    </div>
  );
}
