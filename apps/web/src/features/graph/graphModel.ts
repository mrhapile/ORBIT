import type { GraphNode, GraphRelationship, GraphView } from "../../api/client";

export type GraphFilter = "decision" | "all" | "document" | "meeting" | "message";

export const graphFilters: { id: GraphFilter; label: string }[] = [
  { id: "decision", label: "Decision evidence" },
  { id: "all", label: "All evidence" },
  { id: "document", label: "Documents" },
  { id: "meeting", label: "Meetings" },
  { id: "message", label: "Messages" },
];

export function evidenceNode(node: GraphNode): boolean {
  return ["document", "message", "meeting"].includes(node.kind);
}

export function filterGraph(graph: GraphView, filter: GraphFilter, search: string) {
  const query = search.trim().toLocaleLowerCase();
  const matching = new Set(
    graph.nodes
      .filter((node) => (node.id + " " + node.label).toLocaleLowerCase().includes(query))
      .map((node) => node.id),
  );
  const evidence = graph.nodes.filter((node) => {
    if (!evidenceNode(node)) return false;
    if (
      filter !== "all" &&
      (filter === "decision" ? !["document", "meeting"].includes(node.kind) : node.kind !== filter)
    )
      return false;
    return (
      !query ||
      matching.has(graph.project_id) ||
      matching.has(node.id) ||
      graph.edges.some(
        (edge) =>
          (edge.source_id === node.id && matching.has(edge.target_id)) ||
          (edge.target_id === node.id && matching.has(edge.source_id)),
      )
    );
  });
  const evidenceIds = new Set(evidence.map((node) => node.id));
  const people = graph.nodes.filter(
    (node) =>
      node.kind === "person" &&
      graph.edges.some((edge) => edge.target_id === node.id && evidenceIds.has(edge.source_id)),
  );
  const projects = graph.nodes.filter((node) => node.id === graph.project_id);
  const nodes = [...projects, ...evidence, ...people];
  const ids = new Set(nodes.map((node) => node.id));
  const edges = graph.edges.filter(
    (edge) =>
      ids.has(edge.source_id) && ids.has(edge.target_id) && evidenceIds.has(edge.evidence_id),
  );
  return { nodes, edges };
}

const labels: Record<string, string> = {
  BELONGS_TO_PROJECT: "Belongs to project",
  AUTHORED_BY: "Authored by",
  OWNED_BY: "Owned by",
  CHAIRED_BY: "Chaired by",
  SUPERSEDES: "Supersedes",
  REFERENCES: "References",
  CONFIRMS: "Confirms",
};

export function relationshipLabel(relation: string): string {
  return labels[relation] ?? relation.toLowerCase().replaceAll("_", " ");
}

export function edgeKey(edge: GraphRelationship): string {
  return [edge.source_id, edge.relation, edge.target_id, edge.evidence_id, edge.derivation].join(
    "|",
  );
}

export type PositionedNode = GraphNode & { x: number; y: number };

export const NODE_WIDTH = 180;
export const NODE_HEIGHT = 58;
export const GRAPH_WIDTH = 850;

export function layoutGraph(nodes: GraphNode[]) {
  const evidence = nodes.filter(evidenceNode).sort((a, b) => a.id.localeCompare(b.id));
  const people = nodes
    .filter((node) => node.kind === "person")
    .sort((a, b) => a.id.localeCompare(b.id));
  const project = nodes.find((node) => node.kind === "project");
  const rows = Math.max(evidence.length, people.length, 1);
  const height = Math.max(350, rows * 76 + 52);
  const position = (items: GraphNode[], x: number) =>
    items.map((item, index) => ({
      ...item,
      x,
      y: 32 + index * 76 + (rows - items.length) * 38,
    }));
  const positioned: PositionedNode[] = [
    ...(project ? [{ ...project, x: 22, y: height > 900 ? 32 : (height - NODE_HEIGHT) / 2 }] : []),
    ...position(evidence, 325),
    ...position(people, 648),
  ];
  return { nodes: positioned, height };
}

export function edgePath(source: PositionedNode, target: PositionedNode): string {
  const sy = source.y + NODE_HEIGHT / 2;
  const ty = target.y + NODE_HEIGHT / 2;
  if (source.x === target.x) {
    const x = source.x + NODE_WIDTH;
    return `M ${x} ${sy} C ${x + 58} ${sy}, ${x + 58} ${ty}, ${x} ${ty}`;
  }
  const leftToRight = source.x < target.x;
  const sx = source.x + (leftToRight ? NODE_WIDTH : 0);
  const tx = target.x + (leftToRight ? 0 : NODE_WIDTH);
  const mid = (sx + tx) / 2;
  return `M ${sx} ${sy} C ${mid} ${sy}, ${mid} ${ty}, ${tx} ${ty}`;
}
