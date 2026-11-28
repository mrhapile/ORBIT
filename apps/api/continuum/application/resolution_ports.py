"""Read-side interface consumed by the resolution use case."""

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from continuum.domain.decisions import DecisionVersion
from continuum.domain.resolution import VersionPointer


@dataclass(frozen=True)
class Project:
    project_id: str
    name: str


@dataclass(frozen=True)
class ApprovedEvidence:
    decision: DecisionVersion
    author_id: str
    author_name: str


@dataclass(frozen=True)
class MeetingEvidence:
    meeting_id: str
    timestamp: int
    excerpt: str


class ResolutionReader(Protocol):
    @property
    def snapshot_id(self) -> str: ...

    def allowed_visibility(self, role: str) -> frozenset[str]: ...

    def projects(self, role: str, as_of: int) -> tuple[Project, ...]: ...

    def versions(self, project_id: str, topic: str, as_of: int) -> tuple[VersionPointer, ...]: ...

    def approved_evidence(
        self, doc_id: str, project_id: str, topic: str, role: str, as_of: int
    ) -> ApprovedEvidence | None: ...

    def confirmations(
        self, doc_id: str, project_id: str, role: str, as_of: int
    ) -> tuple[MeetingEvidence, ...]: ...


class ResolutionRepository(Protocol):
    def read(self) -> AbstractContextManager[ResolutionReader]: ...
