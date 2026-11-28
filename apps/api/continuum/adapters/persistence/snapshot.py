"""Build and publish a validated snapshot; readers always use read-only connections."""

import json
import os
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from continuum.application.ingestion import ValidatedBatch
from continuum.domain.records import ENTITY_SHEETS, SCHEMAS, IngestionError

SCHEMA_VERSION = 1
RUNTIME_TABLES = (
    "people",
    "projects",
    "documents",
    "messages",
    "tasks",
    "meetings",
    "entities",
    "decision_versions",
    "edges",
    "viewer_roles",
    "access_policy",
)


@dataclass(frozen=True)
class SnapshotInfo:
    sha256: str
    counts: dict[str, int]
    versions: int
    edges: int


def readonly(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    connection.execute("PRAGMA query_only = ON")
    return connection


def inspect_snapshot(path: Path) -> SnapshotInfo:
    with closing(readonly(path)) as connection:
        if connection.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise IngestionError("Snapshot schema version is unsupported")
        if connection.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise IngestionError("Snapshot integrity check failed")
        if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise IngestionError("Snapshot contains dangling references")
        row = connection.execute(
            "SELECT source_sha256, counts_json, schema_version, version_count, "
            "edge_count, policy_count FROM snapshot WHERE singleton = 1"
        ).fetchone()
        if row is None or row[2] != SCHEMA_VERSION:
            raise IngestionError("Snapshot manifest is missing or invalid")
        digest, counts_json, _, version_count, edge_count, policy_count = row
        counts = json.loads(counts_json)
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)
            or not isinstance(counts, dict)
            or set(counts) != set(SCHEMAS)
            or any(type(value) is not int or value < 0 for value in counts.values())
        ):
            raise IngestionError("Snapshot manifest is malformed")
        actual = {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in RUNTIME_TABLES
        }
        if any(actual[sheet.lower()] != counts[sheet] for sheet in ENTITY_SHEETS):
            raise IngestionError("Snapshot row counts do not match its manifest")
        if (
            actual["entities"] != sum(counts[sheet] for sheet in ENTITY_SHEETS)
            or actual["viewer_roles"] != counts["Access_Rules"]
        ):
            raise IngestionError("Snapshot entity or policy counts are inconsistent")
        approved = connection.execute(
            "SELECT COUNT(*) FROM documents WHERE status = 'Approved'"
        ).fetchone()[0]
        if actual["decision_versions"] != approved:
            raise IngestionError("Snapshot decision ledger is incomplete")
        if (actual["decision_versions"], actual["edges"], actual["access_policy"]) != (
            version_count,
            edge_count,
            policy_count,
        ):
            raise IngestionError("Snapshot derived row counts do not match its manifest")
        return SnapshotInfo(digest, counts, actual["decision_versions"], actual["edges"])


def publish_snapshot(batch: ValidatedBatch, destination: Path, migration: Path) -> SnapshotInfo:
    """Publish only after committing, closing and verifying a staging database."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".staging", dir=destination.parent
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        with closing(sqlite3.connect(temporary)) as connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(migration.read_text(encoding="utf-8"))
            with connection:
                _insert(connection, batch)
                if connection.execute("PRAGMA foreign_key_check").fetchone():
                    raise IngestionError("Staging snapshot contains dangling references")
        info = inspect_snapshot(temporary)
        with temporary.open("rb") as stream:
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
        return info
    finally:
        temporary.unlink(missing_ok=True)


def _insert(connection: sqlite3.Connection, batch: ValidatedBatch) -> None:
    counts = {sheet: len(rows) for sheet, rows in batch.source.rows.items()}
    connection.execute(
        "INSERT INTO snapshot VALUES (1, ?, ?, ?, ?, ?, ?, ?)",
        (
            batch.source.sha256,
            batch.source.connector,
            SCHEMA_VERSION,
            json.dumps(counts, sort_keys=True),
            len(batch.versions),
            len(batch.edges),
            sum(len(labels) for labels in batch.policies.values()),
        ),
    )
    connection.executemany(
        "INSERT INTO entities VALUES (?, ?, ?)",
        [(identifier, row.sheet, row.number) for identifier, row in sorted(batch.entities.items())],
    )
    for sheet in ENTITY_SHEETS:
        columns = SCHEMAS[sheet]
        if "timestamp" in columns:
            columns = (*columns, "timestamp_utc")
        placeholders = ", ".join("?" for _ in columns)
        statement = f"INSERT INTO {sheet.lower()} ({', '.join(columns)}) VALUES ({placeholders})"
        rows = sorted(batch.source.rows[sheet], key=lambda row: row.text(columns[0]))
        connection.executemany(
            statement,
            [
                tuple(
                    batch.timestamps[row.text(columns[0])]
                    if field == "timestamp_utc"
                    else row.values[field]
                    for field in columns
                )
                for row in rows
            ],
        )
    connection.executemany(
        "INSERT INTO viewer_roles VALUES (?)", [(role,) for role in sorted(batch.policies)]
    )
    connection.executemany(
        "INSERT INTO access_policy VALUES (?, ?)",
        [
            (role, label)
            for role, labels in sorted(batch.policies.items())
            for label in sorted(labels)
        ],
    )
    connection.executemany(
        "INSERT INTO decision_versions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                version.doc_id,
                version.project_id,
                version.topic,
                version.value,
                version.previous_value,
                version.rationale,
                version.previous_doc_id,
                version.effective_at,
            )
            for version in sorted(batch.versions.values(), key=lambda version: version.doc_id)
        ],
    )
    connection.executemany(
        "INSERT INTO edges VALUES (?, ?, ?, ?, ?)",
        [
            (edge.source_id, edge.relation, edge.target_id, edge.evidence_id, edge.derivation)
            for edge in batch.edges
        ],
    )
