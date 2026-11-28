import { ArrowRight, FileText, LibraryBig, Search, Clock3 } from "lucide-react";
import { useCallback, useState } from "react";
import { getDecisions } from "../../api/client";
import { ErrorNotice, Loading } from "../../ui/Feedback";
import { displayIst } from "../../ui/time";
import { titleCase, type ExplorerProps } from "../workspace/explorer";
import { useResource } from "../workspace/useResource";

export function DecisionExplorer(props: ExplorerProps & { onTimeline: (topic: string) => void }) {
  const { project, asOf, onSessionExpired, openEvidence, onTimeline, clearPreview } = props;
  const [search, setSearch] = useState("");
  const load = useCallback(
    (signal: AbortSignal) => getDecisions(project.project_id, asOf, signal),
    [project.project_id, asOf],
  );
  const { state, retry } = useResource(project.project_id + asOf, load, onSessionExpired);
  if (state.kind === "loading")
    return (
      <section className="explorer-card">
        <Loading label="Loading decisions…" />
      </section>
    );
  if (state.kind === "error") return <ErrorNotice message={state.message} retry={retry} />;

  const catalog = state.value;
  const filtered = catalog.decisions.filter((decision) =>
    (decision.topic + " " + (decision.value ?? ""))
      .toLocaleLowerCase()
      .includes(search.trim().toLocaleLowerCase()),
  );
  const context = {
    projectId: catalog.project_id,
    asOf: catalog.as_of,
    snapshotId: catalog.snapshot_id,
  };

  return (
    <section className="explorer-section" aria-labelledby="decisions-title">
      <div className="explorer-toolbar">
        <div>
          <h2 id="decisions-title">
            Decisions <span className="count-pill">{catalog.decisions.length}</span>
          </h2>
          <p className="muted">Approved decision records available for {project.name}.</p>
        </div>
        <label className="explorer-search">
          <Search size={18} aria-hidden="true" />
          <input
            aria-label="Filter decisions"
            placeholder="Find a topic or value"
            value={search}
            onChange={(event) => {
              clearPreview();
              setSearch(event.target.value);
            }}
          />
        </label>
      </div>
      {filtered.length === 0 && (
        <div className="explorer-empty">
          <LibraryBig size={28} aria-hidden="true" />
          <h3>
            {catalog.decisions.length ? "No matching decisions" : "No approved decisions available"}
          </h3>
          <p>
            {catalog.decisions.length
              ? "Try another topic or clear the filter."
              : "Choose another date or project to explore recorded decisions."}
          </p>
        </div>
      )}
      <div className="decision-grid">
        {filtered.map((decision) => (
          <article className="explorer-card decision-item" key={decision.topic}>
            <div className="decision-item-top">
              <span className="decision-item-topic">{titleCase(decision.topic)}</span>
              <span
                className={
                  "status-pill " +
                  (decision.status === "ambiguous" ? "status-ambiguous" : "status-answered")
                }
              >
                {decision.status === "ambiguous" ? "Conflicting approvals" : "Approved value"}
              </span>
            </div>
            <h3 className="catalog-value">{decision.value ?? "Unresolved"}</h3>
            {decision.effective_at && (
              <p className="decision-date">
                <Clock3 size={15} aria-hidden="true" /> Effective{" "}
                {displayIst(decision.effective_at)}
              </p>
            )}
            <div className="decision-rationale">
              <h4>Recorded rationale</h4>
              <p>
                {decision.business_reason ??
                  (decision.status === "ambiguous"
                    ? "Multiple approved records remain unresolved at this time."
                    : "A reason is not available for this record.")}
              </p>
            </div>
            {decision.author_name && (
              <p className="muted decision-author">Recorded by {decision.author_name}</p>
            )}
            <div className="decision-actions">
              {decision.source_id && (
                <button
                  type="button"
                  className="button button-outline"
                  aria-label={`Open source ${decision.source_id}`}
                  onClick={(event) =>
                    openEvidence(
                      { source_id: decision.source_id!, source_type: "document" },
                      context,
                      event.currentTarget,
                    )
                  }
                >
                  <FileText size={16} aria-hidden="true" />
                  <span className="mono">{decision.source_id}</span>
                </button>
              )}
              <button
                type="button"
                className="button button-primary"
                onClick={() => onTimeline(decision.topic)}
              >
                Open Time Machine <ArrowRight size={17} aria-hidden="true" />
              </button>
            </div>
          </article>
        ))}
      </div>
      {catalog.decisions.length > 0 && (
        <p className="snapshot-note">
          Recorded snapshot <span className="mono">{catalog.snapshot_id.slice(0, 10)}</span>
        </p>
      )}
    </section>
  );
}
