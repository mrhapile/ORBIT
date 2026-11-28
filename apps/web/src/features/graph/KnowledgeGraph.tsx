import {
  ArrowRight,
  FileText,
  Folder,
  MessageSquare,
  Network,
  Minus,
  Plus,
  RotateCcw,
  Search,
  UserRound,
  Users,
} from "lucide-react";
import { useCallback, useState } from "react";
import { getGraph, type GraphNode, type GraphRelationship, type GraphView } from "../../api/client";
import { ErrorNotice, Loading } from "../../ui/Feedback";
import { titleCase, type ExplorerProps } from "../workspace/explorer";
import { useResource } from "../workspace/useResource";
import {
  edgeKey,
  edgePath,
  evidenceNode,
  filterGraph,
  graphFilters,
  GRAPH_WIDTH,
  layoutGraph,
  NODE_HEIGHT,
  NODE_WIDTH,
  relationshipLabel,
  type GraphFilter,
} from "./graphModel";

function NodeIcon({ kind }: { kind: string }) {
  const Icon =
    kind === "project"
      ? Folder
      : kind === "person"
        ? UserRound
        : kind === "message"
          ? MessageSquare
          : kind === "meeting"
            ? Users
            : FileText;
  return <Icon size={17} aria-hidden="true" />;
}

export function KnowledgeGraph(props: ExplorerProps) {
  const { project, asOf, onSessionExpired } = props;
  const load = useCallback(
    (signal: AbortSignal) => getGraph(project.project_id, asOf, signal),
    [project.project_id, asOf],
  );
  const graph = useResource(project.project_id + asOf, load, onSessionExpired);
  if (graph.state.kind === "loading")
    return (
      <div className="explorer-card">
        <Loading label="Loading knowledge graph…" />
      </div>
    );
  if (graph.state.kind === "error")
    return <ErrorNotice message={graph.state.message} retry={graph.retry} />;
  return <GraphContent {...props} graph={graph.state.value} />;
}

function GraphContent({ graph, openEvidence, clearPreview }: ExplorerProps & { graph: GraphView }) {
  const [filter, setFilter] = useState<GraphFilter>("decision");
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState(graph.project_id);
  const [edgeLimit, setEdgeLimit] = useState(24);
  const [zoom, setZoom] = useState(1);
  const filtered = filterGraph(graph, filter, search);
  const layout = layoutGraph(filtered.nodes);
  const positions = new Map(layout.nodes.map((node) => [node.id, node]));
  const nodes = new Map(filtered.nodes.map((node) => [node.id, node]));
  const selected = nodes.get(selectedId) ?? nodes.get(graph.project_id);
  const connected = filtered.edges.filter(
    (edge) => edge.source_id === selected?.id || edge.target_id === selected?.id,
  );
  const context = { projectId: graph.project_id, asOf: graph.as_of, snapshotId: graph.snapshot_id };

  function selectNode(id: string) {
    if (selectedId !== id) clearPreview();
    setSelectedId(id);
  }

  function resetSelection() {
    clearPreview();
    setSelectedId(graph.project_id);
    setEdgeLimit(24);
  }

  function openNode(node: GraphNode, trigger: HTMLButtonElement) {
    if (evidenceNode(node))
      openEvidence({ source_id: node.id, source_type: node.kind }, context, trigger);
  }

  function evidenceButton(edge: GraphRelationship) {
    const evidence = nodes.get(edge.evidence_id);
    return evidence && evidenceNode(evidence) ? (
      <button
        type="button"
        className="graph-source-button mono"
        aria-label={`Open evidence ${evidence.id} for ${relationshipLabel(edge.relation)}`}
        onClick={(event) => openNode(evidence, event.currentTarget)}
      >
        {evidence.id}
        <ArrowRight size={13} aria-hidden="true" />
      </button>
    ) : null;
  }

  return (
    <section className="explorer-section graph-section" aria-labelledby="map-title">
      <div className="explorer-toolbar">
        <div>
          <h2 id="map-title">Relationship map</h2>
          <p className="muted">
            Select a node to inspect its connected evidence. Graph links do not imply approval.
          </p>
        </div>
        <div className="graph-counts">
          <span>{filtered.nodes.length} nodes</span>
          <span>{filtered.edges.length} links</span>
        </div>
      </div>
      <div className="explorer-card graph-card">
        <div className="graph-controls">
          <div className="field">
            <label htmlFor="graph-filter">Show</label>
            <select
              id="graph-filter"
              value={filter}
              onChange={(event) => {
                resetSelection();
                const next = graphFilters.find((item) => item.id === event.target.value);
                if (next) setFilter(next.id);
              }}
            >
              {graphFilters.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>
          <label className="explorer-search">
            <Search size={18} aria-hidden="true" />
            <input
              aria-label="Search graph nodes"
              placeholder="Search nodes or IDs"
              value={search}
              onChange={(event) => {
                resetSelection();
                setSearch(event.target.value);
              }}
            />
          </label>
        </div>
        <div className="graph-legend">
          {["project", "document", "meeting", "message", "person"].map((kind) => (
            <span key={kind} className={"graph-legend-item graph-" + kind}>
              <NodeIcon kind={kind} /> {titleCase(kind)}
            </span>
          ))}
          <div className="graph-zoom" aria-label="Graph zoom controls">
            <button
              className="icon-button"
              type="button"
              aria-label="Zoom out"
              disabled={zoom <= 0.6}
              onClick={() => setZoom((value) => Math.max(0.6, Math.round((value - 0.2) * 10) / 10))}
            >
              <Minus size={16} />
            </button>
            <span className="mono" aria-live="polite">
              {Math.round(zoom * 100)}%
            </span>
            <button
              className="icon-button"
              type="button"
              aria-label="Zoom in"
              disabled={zoom >= 1.6}
              onClick={() => setZoom((value) => Math.min(1.6, Math.round((value + 0.2) * 10) / 10))}
            >
              <Plus size={16} />
            </button>
            <button
              className="icon-button"
              type="button"
              aria-label="Reset graph zoom"
              onClick={() => setZoom(1)}
            >
              <RotateCcw size={14} />
            </button>
          </div>
        </div>
        {graph.truncated && (
          <p className="field-hint">
            This map is limited by the available graph page. Only returned evidence is displayed.
          </p>
        )}
        {filtered.nodes.length === 1 && (
          <p className="field-hint">No matching evidence for the current filter.</p>
        )}
        <div
          className="graph-scroll"
          role="region"
          aria-label="Interactive knowledge graph"
          tabIndex={0}
        >
          <div className="graph-canvas" style={{ width: GRAPH_WIDTH, height: layout.height, zoom }}>
            <svg
              className="graph-lines"
              viewBox={`0 0 ${GRAPH_WIDTH} ${layout.height}`}
              aria-hidden="true"
            >
              <defs>
                <marker
                  id="graph-arrow"
                  markerWidth="7"
                  markerHeight="7"
                  refX="5"
                  refY="3"
                  orient="auto"
                >
                  <path d="M0 0 L6 3 L0 6" fill="#789d91" />
                </marker>
              </defs>
              {filtered.edges.map((edge) => {
                const source = positions.get(edge.source_id);
                const target = positions.get(edge.target_id);
                if (!source || !target) return null;
                const highlighted =
                  selected?.id === edge.source_id || selected?.id === edge.target_id;
                return (
                  <path
                    key={edgeKey(edge)}
                    d={edgePath(source, target)}
                    className={"graph-edge" + (highlighted ? " graph-edge-highlight" : "")}
                    markerEnd="url(#graph-arrow)"
                    fill="none"
                  >
                    <title>{relationshipLabel(edge.relation)}</title>
                  </path>
                );
              })}
            </svg>
            {layout.nodes.map((node) => (
              <button
                key={node.id}
                type="button"
                className={
                  "graph-node graph-" +
                  node.kind +
                  (selected?.id === node.id ? " graph-node-selected" : "")
                }
                style={{ left: node.x, top: node.y, width: NODE_WIDTH, height: NODE_HEIGHT }}
                aria-pressed={selected?.id === node.id}
                aria-label={`Select ${node.id} ${node.label}`}
                onClick={() => selectNode(node.id)}
              >
                <span className="graph-node-icon">
                  <NodeIcon kind={node.kind} />
                </span>
                <span className="graph-node-text">
                  <strong title={node.label}>{node.label}</strong>
                  <span className="mono">{node.id}</span>
                </span>
              </button>
            ))}
          </div>
        </div>
        <p className="graph-caption">
          Showing {filtered.nodes.length} of {graph.nodes.length} accessible nodes and{" "}
          {filtered.edges.length} of {graph.edges.length} links. Undated task records are omitted
          from this historical view.
        </p>
      </div>
      {selected && (
        <article className="explorer-card graph-inspector" aria-labelledby="node-inspector-title">
          <div className="graph-inspector-title">
            <span className={"graph-inspector-icon graph-" + selected.kind}>
              <NodeIcon kind={selected.kind} />
            </span>
            <div>
              <p className="page-context">Selected node · {titleCase(selected.kind)}</p>
              <h3 id="node-inspector-title">{selected.label}</h3>
              <span className="mono muted">{selected.id}</span>
            </div>
            {evidenceNode(selected) && (
              <button
                className="button button-primary"
                type="button"
                aria-label={`Open source ${selected.id}`}
                onClick={(event) => openNode(selected, event.currentTarget)}
              >
                Open source <ArrowRight size={16} aria-hidden="true" />
              </button>
            )}
          </div>
          <h4>
            Connected relationships <span className="count-pill">{connected.length}</span>
          </h4>
          {connected.length === 0 ? (
            <p className="muted">No links are visible under the current filter.</p>
          ) : (
            <ul className="graph-relations graph-inspector-relations">
              {connected.slice(0, 6).map((edge) => (
                <li key={edgeKey(edge)}>
                  <span className="mono">{edge.source_id}</span>
                  <span>{relationshipLabel(edge.relation)}</span>
                  <span className="mono">{edge.target_id}</span>
                  {evidenceButton(edge)}
                </li>
              ))}
            </ul>
          )}
          {connected.length > 6 && (
            <p className="muted">More links are available in the relationship list below.</p>
          )}
        </article>
      )}
      <details className="explorer-card graph-relationship-list" open>
        <summary>
          Accessible relationship list <span className="count-pill">{filtered.edges.length}</span>
        </summary>
        <p className="muted">Every relationship is backed by an accessible source record.</p>
        {filtered.edges.length === 0 && <p className="muted">No relationships match this view.</p>}
        <ul className="graph-relations">
          {filtered.edges.slice(0, edgeLimit).map((edge) => (
            <li key={edgeKey(edge)}>
              <span>
                <strong>{nodes.get(edge.source_id)?.label}</strong>
                <small className="mono">{edge.source_id}</small>
              </span>
              <span className="graph-relation-label">
                {relationshipLabel(edge.relation)}
                <ArrowRight size={14} aria-hidden="true" />
              </span>
              <span>
                <strong>{nodes.get(edge.target_id)?.label}</strong>
                <small className="mono">{edge.target_id}</small>
              </span>
              {evidenceButton(edge)}
            </li>
          ))}
        </ul>
        {edgeLimit < filtered.edges.length && (
          <button
            className="button button-outline"
            type="button"
            onClick={() => setEdgeLimit((count) => count + 24)}
          >
            Show more relationships
          </button>
        )}
      </details>
      <p className="snapshot-note">
        Recorded snapshot <span className="mono">{graph.snapshot_id.slice(0, 10)}</span>
      </p>
    </section>
  );
}
