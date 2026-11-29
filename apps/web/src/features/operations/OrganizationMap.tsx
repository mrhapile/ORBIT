import { useMemo, useState } from "react";
import { Minus, Plus } from "lucide-react";
import type { RecordItem } from "./api";

export function OrganizationMap({
  people,
  units,
  processes,
  assignments,
  onSelect,
}: {
  people: RecordItem[];
  units: RecordItem[];
  processes: RecordItem[];
  assignments: RecordItem[];
  onSelect: (record: RecordItem) => void;
}) {
  const [query, setQuery] = useState("");
  const [zoom, setZoom] = useState(1);
  const all = [...units, ...people, ...processes];
  const nodes = all
    .filter((record) => String(record.data.name).toLowerCase().includes(query.toLowerCase()))
    .slice(0, 40);
  const positions = useMemo(
    () =>
      new Map(
        nodes.map((node, index) => {
          const angle = (index * Math.PI * 2) / Math.max(nodes.length, 1) - Math.PI / 2;
          return [node.id, { x: 400 + 270 * Math.cos(angle), y: 270 + 195 * Math.sin(angle) }];
        }),
      ),
    [nodes],
  );
  const edges: { from: string; to: string; label: string }[] = [];
  for (const person of people) {
    const memberships = Array.isArray(person.data.unit_ids) ? person.data.unit_ids : [];
    const roles = Array.isArray(person.data.role_ids) ? person.data.role_ids : [];
    for (const unit of new Set([...memberships, ...roles]))
      edges.push({ from: person.id, to: String(unit), label: "membership" });
  }
  for (const unit of units)
    if (unit.data.parent_id)
      edges.push({ from: unit.id, to: String(unit.data.parent_id), label: "parent" });
  for (const assignment of assignments)
    edges.push({
      from: String(assignment.data.person_id),
      to: String(assignment.data.scope_id),
      label: String(assignment.data.relationship),
    });
  return (
    <section className="orbit-card">
      <div className="orbit-section-heading">
        <h2>Organization relationship explorer</h2>
        <div>
          <button
            aria-label="Zoom out organization map"
            onClick={() => setZoom((value) => Math.max(0.5, value - 0.2))}
          >
            <Minus size={14} />
          </button>
          <button
            aria-label="Zoom in organization map"
            onClick={() => setZoom((value) => Math.min(2, value + 0.2))}
          >
            <Plus size={14} />
          </button>
        </div>
      </div>
      <input
        aria-label="Filter organization map"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        placeholder="Find a person, unit or process…"
      />
      <svg
        viewBox="0 0 800 540"
        className="orbit-organization-map"
        role="img"
        aria-label="Configured organization relationships"
      >
        <defs>
          <marker id="orbit-arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto">
            <path d="M0,0 L0,6 L7,3z" fill="#afbea8" />
          </marker>
        </defs>
        <g transform={`translate(${400 - 400 * zoom},${270 - 270 * zoom}) scale(${zoom})`}>
          {edges.map((edge, index) => {
            const start = positions.get(edge.from);
            const end = positions.get(edge.to);
            return start && end ? (
              <line
                key={index}
                x1={start.x}
                y1={start.y}
                x2={end.x}
                y2={end.y}
                stroke="#d3ddcc"
                markerEnd="url(#orbit-arrow)"
              >
                <title>{edge.label}</title>
              </line>
            ) : null;
          })}
          {nodes.map((node) => {
            const point = positions.get(node.id)!;
            return (
              <g
                key={node.id}
                role="button"
                tabIndex={0}
                aria-label={`Inspect ${String(node.data.name)}`}
                onClick={() => onSelect(node)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    onSelect(node);
                  }
                }}
                style={{ cursor: "pointer" }}
              >
                <circle
                  cx={point.x}
                  cy={point.y}
                  r={node.kind === "people" ? 19 : 24}
                  fill={
                    node.kind === "people"
                      ? "#e8efdd"
                      : node.kind === "processes"
                        ? "#365e49"
                        : "#d4ddc7"
                  }
                  stroke="#98ab87"
                />
                <text x={point.x} y={point.y + 42} textAnchor="middle" fill="#55704a" fontSize="11">
                  {String(node.data.name).slice(0, 28)}
                </text>
                <title>
                  {String(node.data.name)} · {node.kind}
                </title>
              </g>
            );
          })}
        </g>
      </svg>
      <p className="orbit-muted">
        Showing {nodes.length} of {all.length} entities. Select a node for details. Relationships
        are explicit configured assignments, not inferred from communication frequency.
      </p>
    </section>
  );
}
