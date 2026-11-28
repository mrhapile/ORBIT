import { ArrowRight, CalendarDays, Clock3, FileText, History } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  errorMessage,
  getDecisions,
  getHistory,
  isUnauthorized,
  type HistoryView,
} from "../../api/client";
import { ErrorNotice, Loading } from "../../ui/Feedback";
import { displayIst, istInputFromIso } from "../../ui/time";
import { decisionTopics, titleCase, type ExplorerProps } from "../workspace/explorer";
import { useResource } from "../workspace/useResource";

type Props = ExplorerProps & {
  topic: string | null;
  onTopic: (topic: string | null) => void;
  onDate: (date: string) => void;
};

export function TimeMachine(props: Props) {
  const { project, asOf, topic, onTopic, onSessionExpired } = props;
  const load = useCallback(
    (signal: AbortSignal) => getDecisions(project.project_id, asOf, signal),
    [project.project_id, asOf],
  );
  const catalog = useResource(project.project_id + asOf, load, onSessionExpired);
  useEffect(() => {
    if (!topic && catalog.state.kind === "ready" && catalog.state.value.decisions[0]) {
      onTopic(catalog.state.value.decisions[0].topic);
    }
  }, [topic, catalog.state, onTopic]);
  // The released topic vocabulary is public; an earlier cutoff may not yet
  // have any approved versions for a user-selected topic.
  const available =
    catalog.state.kind === "ready" ? catalog.state.value.decisions.map((entry) => entry.topic) : [];
  const topics = [...new Set([...available, ...decisionTopics, ...(topic ? [topic] : [])])];

  return (
    <section className="explorer-section" aria-labelledby="timeline-title">
      <div className="explorer-toolbar timeline-toolbar">
        <div>
          <h2 id="timeline-title">Decision timeline</h2>
          <p className="muted">Explore versions recorded on or before your selected time.</p>
        </div>
        <div className="field topic-field">
          <label htmlFor="timeline-topic">Decision topic</label>
          <select
            id="timeline-topic"
            value={topic ?? ""}
            onChange={(event) => onTopic(event.target.value || null)}
          >
            <option value="">Select a topic</option>
            {topics.map((item) => (
              <option key={item} value={item}>
                {titleCase(item)}
              </option>
            ))}
          </select>
        </div>
      </div>
      {catalog.state.kind === "error" && (
        <ErrorNotice message={catalog.state.message} retry={catalog.retry} />
      )}
      {topic ? (
        <TimelineHistory key={topic} {...props} selectedTopic={topic} />
      ) : catalog.state.kind === "loading" ? (
        <div className="explorer-card">
          <Loading label="Loading decision topics…" />
        </div>
      ) : (
        <div className="explorer-empty">
          <History size={28} aria-hidden="true" />
          <h3>Select a decision topic</h3>
          <p>Choose a topic to explore the recorded decision history.</p>
        </div>
      )}
    </section>
  );
}

function TimelineHistory(props: Props & { selectedTopic: string }) {
  const { project, asOf, selectedTopic, onSessionExpired } = props;
  const load = useCallback(
    (signal: AbortSignal) => getHistory(project.project_id, selectedTopic, asOf, signal),
    [project.project_id, selectedTopic, asOf],
  );
  const history = useResource(project.project_id + asOf + selectedTopic, load, onSessionExpired);
  if (history.state.kind === "loading")
    return (
      <div className="explorer-card">
        <Loading label="Reconstructing decision history…" />
      </div>
    );
  if (history.state.kind === "error")
    return <ErrorNotice message={history.state.message} retry={history.retry} />;
  return <HistoryContent {...props} first={history.state.value} reload={history.retry} />;
}

function HistoryContent({
  first,
  reload,
  onDate,
  openEvidence,
  onSessionExpired,
  clearPreview,
}: Props & {
  first: HistoryView;
  reload: () => void;
}) {
  const [versions, setVersions] = useState(first.versions);
  const [slider, setSlider] = useState<number | null>(null);
  const [moreError, setMoreError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  const context = { projectId: first.project_id, asOf: first.as_of, snapshotId: first.snapshot_id };
  const active = versions.find((version) => version.state === "active");
  const chosenIndex = Math.min(slider ?? versions.length - 1, versions.length - 1);
  const chosen = versions[chosenIndex];
  const jump = (date: string) => {
    const input = istInputFromIso(date);
    if (input) onDate(input);
  };

  async function loadMore() {
    if (pending.current || versions.length >= first.total) return;
    const controller = new AbortController();
    pending.current = controller;
    setLoadingMore(true);
    setMoreError(null);
    try {
      const page = await getHistory(
        first.project_id,
        first.topic,
        first.as_of,
        controller.signal,
        versions.length,
      );
      if (controller.signal.aborted) return;
      const ids = new Set(versions.map((version) => version.source_id));
      if (
        page.snapshot_id !== first.snapshot_id ||
        page.total !== first.total ||
        page.status !== first.status ||
        !page.versions.length ||
        page.versions.some((version) => ids.has(version.source_id))
      ) {
        setMoreError("The recorded history changed. Reload the timeline to continue.");
        return;
      }
      setVersions((previous) => [...previous, ...page.versions]);
    } catch (error) {
      if (controller.signal.aborted) return;
      if (isUnauthorized(error)) onSessionExpired();
      else setMoreError(errorMessage(error));
    } finally {
      if (!controller.signal.aborted) setLoadingMore(false);
      if (pending.current === controller) pending.current = null;
    }
  }

  return (
    <>
      <article className="timeline-current explorer-card">
        <div className="timeline-current-icon">
          <Clock3 size={25} aria-hidden="true" />
        </div>
        <div>
          <p className="page-context">Approved at selected time</p>
          <h3 className="catalog-value">
            {active?.value ??
              (first.status === "ambiguous"
                ? "Conflicting approvals"
                : first.total
                  ? "Approval details on a later page"
                  : "No approved decision")}
          </h3>
          <p>
            {active?.business_reason ??
              (active
                ? "The recorded evidence does not establish a reason."
                : first.status === "ambiguous"
                  ? "Multiple approved records remain unresolved."
                  : "No applicable approved value is currently displayed.")}
          </p>
          <p className="decision-date">
            <CalendarDays size={15} aria-hidden="true" /> As of {displayIst(first.as_of)}
          </p>
        </div>
      </article>
      {chosen && (
        <div className="explorer-card revision-control">
          <div className="revision-control-top">
            <div>
              <h3>Jump to a recorded revision</h3>
              <p className="muted">Only versions visible at this cutoff are available.</p>
            </div>
            <span className="mono">
              {chosenIndex + 1} / {versions.length}
            </span>
          </div>
          <label htmlFor="revision-slider" className="sr-only">
            Recorded revision
          </label>
          <input
            id="revision-slider"
            type="range"
            min={0}
            max={Math.max(0, versions.length - 1)}
            value={chosenIndex}
            disabled={versions.length < 2}
            aria-valuetext={displayIst(chosen.effective_at)}
            onChange={(event) => {
              clearPreview();
              setSlider(Number(event.target.value));
            }}
          />
          <div className="revision-control-bottom">
            <div>
              <strong>{chosen.value}</strong>
              <span>{displayIst(chosen.effective_at)}</span>
            </div>
            <button
              type="button"
              className="button button-outline"
              onClick={() => jump(chosen.effective_at)}
              disabled={Date.parse(chosen.effective_at) === Date.parse(first.as_of)}
            >
              View at this time <ArrowRight size={16} aria-hidden="true" />
            </button>
          </div>
        </div>
      )}
      <div className="timeline-list-heading">
        <h3>Recorded versions</h3>
        <span className="muted">
          {versions.length} of {first.total}
        </span>
      </div>
      {versions.length === 0 && (
        <div className="explorer-empty">
          <History size={26} aria-hidden="true" />
          <h3>No approved versions at this time</h3>
          <p>Choose a later date or another decision topic.</p>
        </div>
      )}
      <ol className="timeline-list">
        {versions.map((version, index) => (
          <li key={version.source_id} className={"timeline-entry timeline-" + version.state}>
            <div className="timeline-marker" aria-hidden="true">
              <span />
            </div>
            <article className="explorer-card timeline-version">
              <div className="timeline-version-top">
                <span className="timeline-step mono">Revision {index + 1}</span>
                <span
                  className={
                    "status-pill " +
                    (version.state === "active"
                      ? "status-answered"
                      : version.state === "competing"
                        ? "status-ambiguous"
                        : "status-unavailable")
                  }
                >
                  {version.state === "active"
                    ? "Approved at this time"
                    : version.state === "competing"
                      ? "Competing approval"
                      : "Historical"}
                </span>
              </div>
              <h3>{version.value}</h3>
              <p className="decision-date">
                <Clock3 size={15} aria-hidden="true" /> {displayIst(version.effective_at)}
              </p>
              <p>{version.business_reason ?? "No recorded rationale is available."}</p>
              <div className="decision-actions">
                <button
                  type="button"
                  className="button button-outline"
                  aria-label={`Open source ${version.source_id}`}
                  onClick={(event) =>
                    openEvidence(
                      { source_id: version.source_id, source_type: "document" },
                      context,
                      event.currentTarget,
                    )
                  }
                >
                  <FileText size={16} aria-hidden="true" />
                  <span className="mono">{version.source_id}</span>
                </button>
                <button
                  type="button"
                  className="button button-outline"
                  aria-label={`Jump to ${version.source_id}`}
                  disabled={Date.parse(version.effective_at) === Date.parse(first.as_of)}
                  onClick={() => jump(version.effective_at)}
                >
                  <CalendarDays size={16} aria-hidden="true" /> View at this time
                </button>
              </div>
            </article>
          </li>
        ))}
      </ol>
      {moreError && <ErrorNotice message={moreError} retry={reload} />}
      {versions.length < first.total && (
        <button
          type="button"
          className="button button-outline"
          disabled={loadingMore}
          onClick={() => void loadMore()}
        >
          {loadingMore ? "Loading…" : "Load more versions"}
        </button>
      )}
      <p className="snapshot-note">
        Recorded snapshot <span className="mono">{first.snapshot_id.slice(0, 10)}</span>
      </p>
    </>
  );
}
