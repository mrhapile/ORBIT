"""Validate canonical records and derive version and evidence relationships."""

import re
from dataclasses import dataclass

from continuum.domain.decisions import DecisionVersion, extract_version
from continuum.domain.records import (
    ENTITY_SHEETS,
    EVIDENCE_SHEETS,
    SCHEMAS,
    VIEWER_ROLES,
    VISIBILITIES,
    IngestionError,
    SourceBatch,
    SourceRow,
)
from continuum.domain.temporal import timestamp, validate_date

DOC_REFERENCE = re.compile(r"\bD\d{3,}\b")


@dataclass(frozen=True, order=True)
class Edge:
    source_id: str
    relation: str
    target_id: str
    evidence_id: str
    derivation: str = "structured"


@dataclass(frozen=True)
class ValidatedBatch:
    source: SourceBatch
    entities: dict[str, SourceRow]
    timestamps: dict[str, int]
    versions: dict[str, DecisionVersion]
    edges: tuple[Edge, ...]
    policies: dict[str, frozenset[str]]


def validate_batch(batch: SourceBatch) -> ValidatedBatch:
    if set(batch.rows) != set(SCHEMAS):
        raise IngestionError("Connector returned an incompatible schema")
    entities: dict[str, SourceRow] = {}
    timestamps: dict[str, int] = {}
    versions: dict[str, DecisionVersion] = {}
    edges: set[Edge] = set()
    for sheet, fields in SCHEMAS.items():
        seen = set()
        for row in batch.rows[sheet]:
            if row.sheet != sheet or row.number < 2 or set(row.values) != set(fields):
                raise row.error("schema", "fields do not match canonical contract")
            identifier = row.text(fields[0])
            if identifier != identifier.strip():
                raise row.error(fields[0], "identifier has surrounding whitespace")
            if identifier in seen or (sheet in ENTITY_SHEETS and identifier in entities):
                raise row.error(fields[0], "duplicate identifier")
            seen.add(identifier)
            for field in fields:
                if field == "supersedes_doc":
                    row.optional_text(field)
                else:
                    row.text(field)
            if sheet in ENTITY_SHEETS:
                entities[identifier] = row

    def reference(row: SourceRow, field: str, sheet: str) -> SourceRow:
        identifier = row.text(field)
        target = entities.get(identifier)
        if target is None or target.sheet != sheet:
            raise row.error(field, f"unknown {sheet} reference")
        return target

    def same_project(row: SourceRow, field: str, target: SourceRow) -> None:
        if target.text("project_id") != row.text("project_id"):
            raise row.error(field, "cross-project reference")

    policies = {}
    for row in batch.rows["Access_Rules"]:
        role = row.text("viewer_role")
        raw = row.text("allowed_visibility")
        allowed = frozenset() if raw == "None" else frozenset(x.strip() for x in raw.split(";"))
        if role not in VIEWER_ROLES or not allowed <= VISIBILITIES:
            raise row.error("allowed_visibility", "unknown role or visibility")
        policies[role] = allowed
    if set(policies) != VIEWER_ROLES:
        raise IngestionError("Access_Rules: expected External, Staff and Manager")
    for row in batch.rows["Practice_Queries"]:
        reference(row, "project_id", "Projects")
        if row.text("viewer_role") not in policies:
            raise row.error("viewer_role", "unknown viewer role")
        timestamp(row, "as_of")

    for sheet in EVIDENCE_SHEETS:
        for row in batch.rows[sheet]:
            identifier = row.text(SCHEMAS[sheet][0])
            reference(row, "project_id", "Projects")
            if row.text("visibility") not in VISIBILITIES:
                raise row.error("visibility", "unknown visibility")
            edges.add(Edge(identifier, "BELONGS_TO_PROJECT", row.text("project_id"), identifier))
            person_field, relation = {
                "Documents": ("author_id", "AUTHORED_BY"),
                "Messages": ("author_id", "AUTHORED_BY"),
                "Tasks": ("owner_id", "OWNED_BY"),
                "Meetings": ("chair_id", "CHAIRED_BY"),
            }[sheet]
            reference(row, person_field, "People")
            edges.add(Edge(identifier, relation, row.text(person_field), identifier))
            if sheet == "Tasks":
                validate_date(row, "due_date")
                document = reference(row, "source_doc", "Documents")
                same_project(row, "source_doc", document)
                edges.add(Edge(identifier, "REFERENCES", row.text("source_doc"), identifier))
                if row.text("status") not in {"Open", "In progress", "Done"}:
                    raise row.error("status", "unknown task status")
                continue
            timestamps[identifier] = timestamp(row, "timestamp")
            if sheet == "Documents":
                state = row.text("status")
                if state not in {"Approved", "Draft", "Unapproved", "Reference"}:
                    raise row.error("status", "unknown document status")
                if state == "Approved":
                    versions[identifier] = extract_version(row, timestamps[identifier])
                if row.optional_text("supersedes_doc") is not None:
                    previous = reference(row, "supersedes_doc", "Documents")
                    same_project(row, "supersedes_doc", previous)
                    if state != "Approved" or previous.text("status") != "Approved":
                        raise row.error("supersedes_doc", "both versions must be approved")
                    edges.add(
                        Edge(identifier, "SUPERSEDES", row.text("supersedes_doc"), identifier)
                    )
            else:
                field = "body" if sheet == "Messages" else "transcript_excerpt"
                for target_id in set(DOC_REFERENCE.findall(row.text(field))):
                    target = entities.get(target_id)
                    if target is None or target.sheet != "Documents":
                        raise row.error(field, "unknown textual document reference")
                    same_project(row, field, target)
                    edges.add(
                        Edge(identifier, "REFERENCES", target_id, identifier, "text_reference")
                    )
                    version = versions.get(target_id)
                    confirmation = (
                        f"manager confirmed {version.value} for {version.topic};".casefold()
                        if version
                        else None
                    )
                    if (
                        sheet == "Meetings"
                        and confirmation
                        and confirmation in row.text(field).casefold()
                    ):
                        edges.add(
                            Edge(identifier, "CONFIRMS", target_id, identifier, "text_inferred")
                        )

    for version in versions.values():
        if version.previous_doc_id is None:
            continue
        previous_version = versions[version.previous_doc_id]
        row = entities[version.doc_id]
        if previous_version.effective_at >= version.effective_at:
            raise row.error("supersedes_doc", "predecessor must be strictly earlier")
        if (
            previous_version.topic != version.topic
            or previous_version.value != version.previous_value
        ):
            raise row.error("supersedes_doc", "predecessor topic or value mismatch")
    return ValidatedBatch(batch, entities, timestamps, versions, tuple(sorted(edges)), policies)
