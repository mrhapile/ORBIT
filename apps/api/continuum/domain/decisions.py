"""Deterministic extraction of the observed participant decision templates."""

import re
from dataclasses import dataclass

from continuum.domain.records import SourceRow

_INITIAL = re.compile(r"(?P<topic>.+?) approved as (?P<value>.+?) for the initial pilot\.")
_REVISION = re.compile(
    r"Final revision: (?P<topic>.+?) is (?P<value>.+?), replacing "
    r"(?P<previous>.+?); reason: (?P<reason>.+?)\."
)


@dataclass(frozen=True)
class DecisionVersion:
    doc_id: str
    project_id: str
    topic: str
    value: str
    previous_value: str | None
    rationale: str | None
    previous_doc_id: str | None
    effective_at: int


@dataclass(frozen=True)
class MeetingContext:
    rationale: str
    alternative: str


def extract_meeting_context(
    excerpt: str, project: str, version: DecisionVersion
) -> MeetingContext | None:
    """Recognize only the recorded confirmation template for this exact decision."""
    pattern = (
        rf"Review of {re.escape(project)}: (?P<reason>.+?)\. "
        rf"The manager confirmed {re.escape(version.value)} for {re.escape(version.topic)}; "
        rf"alternative (?P<alternative>.+?) remains unapproved\. See {re.escape(version.doc_id)}\."
    )
    match = re.fullmatch(pattern, excerpt)
    if match is None:
        return None
    return MeetingContext(match["reason"], match["alternative"])


def extract_version(row: SourceRow, effective_at: int) -> DecisionVersion:
    predecessor = row.optional_text("supersedes_doc")
    match = (_REVISION if predecessor else _INITIAL).fullmatch(row.text("body"))
    if match is None:
        raise row.error("body", "approved decision does not match supported source format")
    return DecisionVersion(
        doc_id=row.text("doc_id"),
        project_id=row.text("project_id"),
        topic=match["topic"].strip().casefold(),
        value=match["value"].strip(),
        previous_value=match["previous"].strip() if predecessor else None,
        rationale=match["reason"].strip() if predecessor else None,
        previous_doc_id=predecessor,
        effective_at=effective_at,
    )
