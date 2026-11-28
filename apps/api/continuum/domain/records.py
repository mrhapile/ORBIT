"""Canonical source contract shared by connectors and ingestion."""

from collections.abc import Mapping
from dataclasses import dataclass

type Cell = str | int | None

SCHEMAS: dict[str, tuple[str, ...]] = {
    "People": ("person_id", "name", "team", "role"),
    "Projects": ("project_id", "project"),
    "Documents": (
        "doc_id",
        "project_id",
        "title",
        "status",
        "timestamp",
        "author_id",
        "visibility",
        "supersedes_doc",
        "body",
    ),
    "Messages": (
        "message_id",
        "project_id",
        "timestamp",
        "author_id",
        "channel",
        "visibility",
        "body",
    ),
    "Tasks": (
        "task_id",
        "project_id",
        "owner_id",
        "title",
        "status",
        "due_date",
        "source_doc",
        "visibility",
    ),
    "Meetings": (
        "meeting_id",
        "project_id",
        "timestamp",
        "chair_id",
        "visibility",
        "transcript_excerpt",
    ),
    "Practice_Queries": ("query_id", "project_id", "viewer_role", "question", "as_of"),
    "Access_Rules": ("viewer_role", "allowed_visibility"),
}
ENTITY_SHEETS = ("People", "Projects", "Documents", "Messages", "Tasks", "Meetings")
EVIDENCE_SHEETS = ENTITY_SHEETS[2:]
VISIBILITIES = frozenset({"Internal", "Restricted"})
VIEWER_ROLES = frozenset({"External", "Staff", "Manager"})


class IngestionError(ValueError):
    """A source failed validation; publication must stop."""


@dataclass(frozen=True)
class SourceRow:
    sheet: str
    number: int
    values: Mapping[str, Cell]

    def text(self, field: str) -> str:
        value = self.values.get(field)
        if not isinstance(value, str) or not value.strip():
            raise IngestionError(f"{self.sheet}!{self.number} [{field}]: required text")
        return value

    def optional_text(self, field: str) -> str | None:
        value = self.values.get(field)
        if value is None:
            return None
        return self.text(field)

    def error(self, field: str, reason: str) -> IngestionError:
        return IngestionError(f"{self.sheet}!{self.number} [{field}]: {reason}")


@dataclass(frozen=True)
class SourceBatch:
    connector: str
    sha256: str
    rows: Mapping[str, tuple[SourceRow, ...]]
