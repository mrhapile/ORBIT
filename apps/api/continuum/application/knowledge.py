"""Authorized read surfaces for employee decision exploration."""

from dataclasses import dataclass
from datetime import UTC, datetime

from continuum.application.knowledge_ports import (
    DatedSource,
    GraphRelationship,
    KnowledgeRepository,
)
from continuum.application.resolution_ports import Project
from continuum.domain.evidence import references_visible
from continuum.domain.query import QueryInputError, exact_topic, parse_as_of
from continuum.domain.resolution import ResolutionStatus, select_version
from continuum.domain.temporal import IST

MAX_GRAPH_NODES = 200
MAX_GRAPH_EDGES = 500
MAX_EXCERPT_LENGTH = 2000


class ResourceUnavailable(Exception):
    """Uniform direct-resource failure for missing or unauthorized evidence."""


def _time(seconds: int) -> str:
    return datetime.fromtimestamp(seconds, UTC).astimezone(IST).isoformat()


@dataclass(frozen=True)
class ProjectView:
    as_of: str
    projects: tuple[Project, ...]


@dataclass(frozen=True)
class DecisionSummary:
    topic: str
    status: ResolutionStatus
    value: str | None
    source_id: str | None
    effective_at: str | None
    business_reason: str | None
    author_name: str | None


@dataclass(frozen=True)
class DecisionCatalog:
    project_id: str
    as_of: str
    decisions: tuple[DecisionSummary, ...]
    snapshot_id: str


@dataclass(frozen=True)
class HistoryVersion:
    source_id: str
    value: str
    effective_at: str
    state: str
    business_reason: str | None
    previous_source_id: str | None


@dataclass(frozen=True)
class HistoryView:
    project_id: str
    topic: str
    as_of: str
    status: ResolutionStatus
    versions: tuple[HistoryVersion, ...]
    total: int
    offset: int
    limit: int
    snapshot_id: str


@dataclass(frozen=True)
class SourceView:
    source_id: str
    project_id: str
    kind: str
    title: str
    state: str | None
    timestamp: str
    actor_id: str
    actor_name: str
    visibility: str
    excerpt: str | None
    excerpt_truncated: bool
    as_of: str
    snapshot_id: str


@dataclass(frozen=True)
class GraphNode:
    id: str
    kind: str
    label: str


@dataclass(frozen=True)
class GraphView:
    project_id: str
    as_of: str
    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphRelationship, ...]
    truncated: bool
    snapshot_id: str


def _project(projects: tuple[Project, ...], project_id: str) -> Project:
    for project in projects:
        if project.project_id == project_id:
            return project
    raise ResourceUnavailable()


def _source_title(source: DatedSource, source_ids: frozenset[str], mixed: bool) -> str:
    return (
        source.kind.title()
        if mixed or not references_visible(source.title, source_ids)
        else source.title
    )


def _reference_ids(project_id: str, sources: tuple[DatedSource, ...]) -> frozenset[str]:
    return frozenset(
        {
            project_id.upper(),
            *(source.source_id.upper() for source in sources),
            *(source.actor_id.upper() for source in sources),
        }
    )


class KnowledgeService:
    def __init__(self, repository: KnowledgeRepository):
        self.repository = repository

    def projects(self, role: str, as_of: str) -> ProjectView:
        instant = parse_as_of(as_of)
        with self.repository.read() as reader:
            return ProjectView(instant.normalized, reader.projects(role, instant.seconds))

    def decisions(self, project_id: str, role: str, as_of: str) -> DecisionCatalog:
        instant = parse_as_of(as_of)
        with self.repository.read() as reader:
            _project(reader.projects(role, instant.seconds), project_id)
            allowed = reader.allowed_visibility(role)
            summaries = []
            for topic in reader.visible_topics(project_id, role, instant.seconds):
                # The current question and history contract supports the reviewed
                # participant topics. Do not expose arbitrary unclassified text.
                if exact_topic(topic) != topic:
                    continue
                pointers = reader.versions(project_id, topic, instant.seconds)
                selection = select_version(pointers, project_id, topic, instant.seconds, allowed)
                if selection.status == ResolutionStatus.AMBIGUOUS:
                    summaries.append(
                        DecisionSummary(topic, selection.status, None, None, None, None, None)
                    )
                    continue
                if selection.active is None:
                    # Never advertise an obsolete visible value when the current
                    # approval chain cannot be safely resolved.
                    continue
                evidence = reader.approved_evidence(
                    selection.active.doc_id, project_id, topic, role, instant.seconds
                )
                if evidence is None:
                    continue
                version = evidence.decision
                predecessor_visible = version.previous_doc_id is None or any(
                    pointer.doc_id == version.previous_doc_id and pointer.visibility in allowed
                    for pointer in pointers
                )
                rationale = version.rationale if predecessor_visible else None
                summaries.append(
                    DecisionSummary(
                        topic,
                        ResolutionStatus.ANSWERED if rationale else ResolutionStatus.PARTIAL,
                        version.value,
                        version.doc_id,
                        _time(version.effective_at),
                        rationale,
                        evidence.author_name,
                    )
                )
            return DecisionCatalog(
                project_id, instant.normalized, tuple(summaries), reader.snapshot_id
            )

    def history(
        self, project_id: str, topic: str, role: str, as_of: str, offset: int, limit: int
    ) -> HistoryView:
        canonical = exact_topic(topic)
        if canonical is None or not 1 <= limit <= 50 or not 0 <= offset <= 10000:
            raise QueryInputError("Invalid history parameters")
        instant = parse_as_of(as_of)
        with self.repository.read() as reader:
            _project(reader.projects(role, instant.seconds), project_id)
            allowed = reader.allowed_visibility(role)
            pointers = reader.versions(project_id, canonical, instant.seconds)
            resolution = select_version(pointers, project_id, canonical, instant.seconds, allowed)
            if resolution.status is ResolutionStatus.UNAVAILABLE:
                raise ResourceUnavailable()
            visible = tuple(pointer for pointer in pointers if pointer.visibility in allowed)
            visible_ids = {pointer.doc_id for pointer in visible}
            competing = {pointer.doc_id for pointer in resolution.competing}
            entries = []
            for pointer in visible[offset : offset + limit]:
                evidence = reader.approved_evidence(
                    pointer.doc_id, project_id, canonical, role, instant.seconds
                )
                if evidence is None:
                    raise ResourceUnavailable()
                version = evidence.decision
                previous = version.previous_doc_id
                complete = previous is None or previous in visible_ids
                state = "historical"
                if resolution.active and pointer.doc_id == resolution.active.doc_id:
                    state = "active"
                elif pointer.doc_id in competing:
                    state = "competing"
                entries.append(
                    HistoryVersion(
                        version.doc_id,
                        version.value,
                        _time(version.effective_at),
                        state,
                        version.rationale if complete else None,
                        previous if complete else None,
                    )
                )
            return HistoryView(
                project_id,
                canonical,
                instant.normalized,
                resolution.status,
                tuple(entries),
                len(visible),
                offset,
                limit,
                reader.snapshot_id,
            )

    def source(self, project_id: str, source_id: str, role: str, as_of: str) -> SourceView:
        instant = parse_as_of(as_of)
        with self.repository.read() as reader:
            _project(reader.projects(role, instant.seconds), project_id)
            sources = reader.dated_sources(project_id, role, instant.seconds)
            selected = next((source for source in sources if source.source_id == source_id), None)
            if selected is None:
                raise ResourceUnavailable()
            identifiers = _reference_ids(project_id, sources)
            mixed = reader.has_hidden_evidence(project_id, role, instant.seconds)
            safe_excerpt = (
                not mixed
                and references_visible(selected.excerpt, identifiers)
                and (
                    selected.previous_doc_id is None
                    or selected.previous_doc_id.upper() in identifiers
                )
            )
            return SourceView(
                selected.source_id,
                project_id,
                selected.kind,
                _source_title(selected, identifiers, mixed),
                selected.state,
                _time(selected.timestamp),
                selected.actor_id,
                selected.actor_name,
                selected.visibility,
                selected.excerpt[:MAX_EXCERPT_LENGTH] if safe_excerpt else None,
                safe_excerpt and len(selected.excerpt) > MAX_EXCERPT_LENGTH,
                instant.normalized,
                reader.snapshot_id,
            )

    def graph(self, project_id: str, role: str, as_of: str) -> GraphView:
        instant = parse_as_of(as_of)
        with self.repository.read() as reader:
            project = _project(reader.projects(role, instant.seconds), project_id)
            sources = reader.dated_sources(project_id, role, instant.seconds)
            identifiers = _reference_ids(project_id, sources)
            mixed = reader.has_hidden_evidence(project_id, role, instant.seconds)
            nodes = {project.project_id: GraphNode(project.project_id, "project", project.name)}
            truncated = False
            for source in sources:
                count = 1 + int(source.actor_id not in nodes)
                if len(nodes) + count > MAX_GRAPH_NODES:
                    truncated = True
                    break
                nodes[source.source_id] = GraphNode(
                    source.source_id, source.kind, _source_title(source, identifiers, mixed)
                )
                nodes.setdefault(
                    source.actor_id, GraphNode(source.actor_id, "person", source.actor_name)
                )
            evidence_ids = tuple(
                source.source_id for source in sources if source.source_id in nodes
            )
            edges = tuple(
                edge
                for edge in reader.relationships(evidence_ids)
                if edge.source_id in nodes
                and edge.target_id in nodes
                and edge.evidence_id in evidence_ids
            )
            return GraphView(
                project_id,
                instant.normalized,
                tuple(nodes.values()),
                edges[:MAX_GRAPH_EDGES],
                truncated or len(edges) > MAX_GRAPH_EDGES,
                reader.snapshot_id,
            )
