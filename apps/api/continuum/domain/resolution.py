"""Pure selection logic for an as-of decision ledger."""

from dataclasses import dataclass
from enum import StrEnum


class ResolutionStatus(StrEnum):
    ANSWERED = "answered"
    PARTIAL = "partial"
    AMBIGUOUS = "ambiguous"
    INSUFFICIENT = "insufficient_evidence"
    CLARIFY = "needs_clarification"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class VersionPointer:
    doc_id: str
    project_id: str
    topic: str
    effective_at: int
    previous_doc_id: str | None
    visibility: str


@dataclass(frozen=True)
class Selection:
    status: ResolutionStatus
    active: VersionPointer | None = None
    competing: tuple[VersionPointer, ...] = ()


def select_version(
    versions: tuple[VersionPointer, ...],
    project_id: str,
    topic: str,
    as_of: int,
    allowed: frozenset[str],
) -> Selection:
    """Compute the heads of the approved chain; hidden heads never expose stale answers."""
    scoped = tuple(
        version
        for version in versions
        if version.project_id == project_id
        and version.topic == topic
        and version.effective_at <= as_of
    )
    eligible = {version.doc_id: version for version in scoped}
    if not eligible:
        return Selection(ResolutionStatus.INSUFFICIENT)
    if len(scoped) != len(eligible):
        return Selection(ResolutionStatus.UNAVAILABLE)
    for version in eligible.values():
        if version.previous_doc_id is None:
            continue
        previous = eligible.get(version.previous_doc_id)
        if previous is None or previous.effective_at >= version.effective_at:
            return Selection(ResolutionStatus.UNAVAILABLE)
    replaced = {version.previous_doc_id for version in eligible.values()}
    heads = tuple(
        sorted(
            (version for version in eligible.values() if version.doc_id not in replaced),
            key=lambda version: (version.effective_at, version.doc_id),
        )
    )
    if not heads or any(head.visibility not in allowed for head in heads):
        return Selection(ResolutionStatus.UNAVAILABLE)
    if len(heads) > 1:
        return Selection(ResolutionStatus.AMBIGUOUS, competing=heads)
    return Selection(ResolutionStatus.ANSWERED, active=heads[0])
