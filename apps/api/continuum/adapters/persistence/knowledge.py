"""Visibility- and cutoff-scoped evidence reads using the existing snapshot transaction."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from continuum.adapters.persistence.resolution import (
    SQLiteResolutionReader,
    SQLiteResolutionRepository,
)
from continuum.application.knowledge_ports import DatedSource, GraphRelationship


class SQLiteKnowledgeRepository:
    def __init__(self, snapshot: Path):
        self.resolution_repository = SQLiteResolutionRepository(snapshot)

    @contextmanager
    def read(self) -> Iterator["SQLiteKnowledgeReader"]:
        with self.resolution_repository.read() as reader:
            yield SQLiteKnowledgeReader(reader.connection, reader.snapshot_id)


class SQLiteKnowledgeReader(SQLiteResolutionReader):
    def visible_topics(self, project_id: str, role: str, cutoff: int) -> tuple[str, ...]:
        rows = self.connection.execute(
            """
            SELECT DISTINCT v.topic
              FROM decision_versions v JOIN documents d ON d.doc_id = v.doc_id
              JOIN access_policy a ON a.visibility = d.visibility
             WHERE v.project_id = ? AND a.viewer_role = ?
               AND v.effective_at <= ? AND d.timestamp_utc <= ?
               AND d.status = 'Approved'
             ORDER BY v.topic
            """,
            (project_id, role, cutoff, cutoff),
        )
        return tuple(row[0] for row in rows)

    def dated_sources(self, project_id: str, role: str, cutoff: int) -> tuple[DatedSource, ...]:
        # Tasks have due dates, not evidence availability timestamps. They are
        # intentionally omitted from all as-of evidence surfaces.
        rows = self.connection.execute(
            """
            WITH source_rows AS (
                SELECT doc_id AS source_id, project_id, 'document' AS kind,
                       title, status AS state, timestamp_utc, author_id AS actor_id,
                       visibility, body AS excerpt, supersedes_doc AS previous_doc_id
                  FROM documents
                 WHERE project_id = ? AND timestamp_utc <= ?
                UNION ALL
                SELECT message_id, project_id, 'message', channel, NULL, timestamp_utc,
                       author_id, visibility, body, NULL
                  FROM messages
                 WHERE project_id = ? AND timestamp_utc <= ?
                UNION ALL
                SELECT meeting_id, project_id, 'meeting', 'Meeting', NULL, timestamp_utc,
                       chair_id, visibility, transcript_excerpt, NULL
                  FROM meetings
                 WHERE project_id = ? AND timestamp_utc <= ?
            )
            SELECT s.source_id, s.kind, s.title, s.state, s.timestamp_utc,
                   s.actor_id, p.name, s.visibility, s.excerpt, s.previous_doc_id
              FROM source_rows s JOIN access_policy a ON a.visibility = s.visibility
              JOIN people p ON p.person_id = s.actor_id
             WHERE a.viewer_role = ?
             ORDER BY s.timestamp_utc, s.source_id
            """,
            (project_id, cutoff, project_id, cutoff, project_id, cutoff, role),
        )
        return tuple(DatedSource(*row) for row in rows)

    def has_hidden_evidence(self, project_id: str, role: str, cutoff: int) -> bool:
        row = self.connection.execute(
            """
            WITH labels AS (
                SELECT visibility FROM documents WHERE project_id = ? AND timestamp_utc <= ?
                UNION ALL
                SELECT visibility FROM messages WHERE project_id = ? AND timestamp_utc <= ?
                UNION ALL
                SELECT visibility FROM meetings WHERE project_id = ? AND timestamp_utc <= ?
                UNION ALL
                SELECT visibility FROM tasks WHERE project_id = ?
            )
            SELECT 1 FROM labels l
             WHERE NOT EXISTS (
                SELECT 1 FROM access_policy a
                 WHERE a.viewer_role = ? AND a.visibility = l.visibility
             )
            LIMIT 1
            """,
            (project_id, cutoff, project_id, cutoff, project_id, cutoff, project_id, role),
        ).fetchone()
        return row is not None

    def relationships(self, evidence_ids: tuple[str, ...]) -> tuple[GraphRelationship, ...]:
        result: list[GraphRelationship] = []
        # Bound the parameter count for larger future snapshots.
        for offset in range(0, len(evidence_ids), 500):
            identifiers = evidence_ids[offset : offset + 500]
            placeholders = ", ".join("?" for _ in identifiers)
            rows = self.connection.execute(
                f"SELECT source_id, relation, target_id, evidence_id, derivation FROM edges "
                f"WHERE evidence_id IN ({placeholders}) ORDER BY source_id, relation, target_id",
                identifiers,
            )
            result.extend(GraphRelationship(*row) for row in rows)
        return tuple(result)
