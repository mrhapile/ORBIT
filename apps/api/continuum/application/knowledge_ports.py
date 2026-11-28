"""Authorized read models for project, history, source and graph views."""

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from continuum.application.resolution_ports import ResolutionReader


@dataclass(frozen=True)
class DatedSource:
    source_id: str
    kind: str
    title: str
    state: str | None
    timestamp: int
    actor_id: str
    actor_name: str
    visibility: str
    excerpt: str
    previous_doc_id: str | None


@dataclass(frozen=True)
class GraphRelationship:
    source_id: str
    relation: str
    target_id: str
    evidence_id: str
    derivation: str


class KnowledgeReader(ResolutionReader, Protocol):
    def visible_topics(self, project_id: str, role: str, cutoff: int) -> tuple[str, ...]: ...

    def dated_sources(self, project_id: str, role: str, cutoff: int) -> tuple[DatedSource, ...]: ...

    def has_hidden_evidence(self, project_id: str, role: str, cutoff: int) -> bool: ...

    def relationships(self, evidence_ids: tuple[str, ...]) -> tuple[GraphRelationship, ...]: ...


class KnowledgeRepository(Protocol):
    def read(self) -> AbstractContextManager[KnowledgeReader]: ...
