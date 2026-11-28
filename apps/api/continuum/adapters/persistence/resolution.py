"""Read-side SQLite adapter. Restricted payloads are filtered before loading."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path

from continuum.adapters.persistence.snapshot import inspect_connection, readonly
from continuum.application.resolution_ports import ApprovedEvidence, MeetingEvidence, Project
from continuum.domain.decisions import DecisionVersion
from continuum.domain.evidence import references_visible
from continuum.domain.resolution import VersionPointer


class SQLiteResolutionRepository:
    def __init__(self, snapshot: Path):
        self.snapshot = snapshot

    @contextmanager
    def read(self) -> Iterator["SQLiteResolutionReader"]:
        with closing(readonly(self.snapshot)) as connection:
            connection.execute("BEGIN")
            info = inspect_connection(connection)
            yield SQLiteResolutionReader(connection, info.sha256)


class SQLiteResolutionReader:
    def __init__(self, connection: sqlite3.Connection, snapshot_id: str):
        self.connection = connection
        self._snapshot_id = snapshot_id

    @property
    def snapshot_id(self) -> str:
        return self._snapshot_id

    def allowed_visibility(self, role: str) -> frozenset[str]:
        rows = self.connection.execute(
            "SELECT visibility FROM access_policy WHERE viewer_role = ?", (role,)
        )
        return frozenset(row[0] for row in rows)

    def visible_reference_ids(self, project_id: str, role: str, as_of: int) -> frozenset[str]:
        rows = self.connection.execute(
            """
            WITH dated_ids AS (
                SELECT doc_id AS id, author_id AS actor_id, visibility FROM documents
                 WHERE project_id = ? AND timestamp_utc <= ?
                UNION ALL
                SELECT message_id, author_id, visibility FROM messages
                 WHERE project_id = ? AND timestamp_utc <= ?
                UNION ALL
                SELECT meeting_id, chair_id, visibility FROM meetings
                 WHERE project_id = ? AND timestamp_utc <= ?
            ), visible AS (
                SELECT id, actor_id FROM dated_ids d JOIN access_policy a
                  ON a.visibility = d.visibility WHERE a.viewer_role = ?
            )
            SELECT id FROM visible UNION SELECT actor_id FROM visible
            """,
            (project_id, as_of, project_id, as_of, project_id, as_of, role),
        )
        return frozenset({project_id.upper(), *(row[0].upper() for row in rows)})

    def projects(self, role: str, as_of: int) -> tuple[Project, ...]:
        # Project metadata lack their own visibility or creation timestamps.
        # Infer discoverability from authorized, dated evidence at the cutoff.
        rows = self.connection.execute(
            """
            WITH visible_evidence AS (
                SELECT project_id FROM documents d JOIN access_policy a
                  ON a.visibility = d.visibility
                WHERE a.viewer_role = ? AND d.timestamp_utc <= ?
                UNION
                SELECT project_id FROM messages m JOIN access_policy a
                  ON a.visibility = m.visibility
                WHERE a.viewer_role = ? AND m.timestamp_utc <= ?
                UNION
                SELECT project_id FROM meetings n JOIN access_policy a
                  ON a.visibility = n.visibility
                WHERE a.viewer_role = ? AND n.timestamp_utc <= ?
            )
            SELECT p.project_id, p.project
            FROM projects p JOIN visible_evidence v ON v.project_id = p.project_id
            ORDER BY p.project_id
            """,
            (role, as_of, role, as_of, role, as_of),
        )
        return tuple(Project(*row) for row in rows)

    def versions(self, project_id: str, topic: str, as_of: int) -> tuple[VersionPointer, ...]:
        # Only non-content chain metadata reach the trusted selector. Including
        # hidden revisions here prevents outdated visible heads from winning.
        rows = self.connection.execute(
            """
            SELECT v.doc_id, v.project_id, v.topic, v.effective_at,
                   v.previous_doc_id, d.visibility
              FROM decision_versions v JOIN documents d ON d.doc_id = v.doc_id
             WHERE v.project_id = ? AND v.topic = ? AND v.effective_at <= ?
               AND d.status = 'Approved' AND d.timestamp_utc <= ?
             ORDER BY v.effective_at, v.doc_id
            """,
            (project_id, topic, as_of, as_of),
        )
        return tuple(VersionPointer(*row) for row in rows)

    def approved_evidence(
        self, doc_id: str, project_id: str, topic: str, role: str, as_of: int
    ) -> ApprovedEvidence | None:
        row = self.connection.execute(
            """
            SELECT v.doc_id, v.project_id, v.topic, v.value, v.previous_value,
                   v.rationale, v.previous_doc_id, v.effective_at, p.person_id, p.name
              FROM decision_versions v JOIN documents d ON d.doc_id = v.doc_id
              JOIN people p ON p.person_id = d.author_id
              JOIN access_policy a ON a.visibility = d.visibility
             WHERE v.doc_id = ? AND v.project_id = ? AND v.topic = ?
               AND a.viewer_role = ? AND d.status = 'Approved'
               AND v.effective_at <= ? AND d.timestamp_utc <= ?
            """,
            (doc_id, project_id, topic, role, as_of, as_of),
        ).fetchone()
        if row is None:
            return None
        version = DecisionVersion(*row[:8])
        visible = self.visible_reference_ids(project_id, role, as_of)
        if not references_visible(version.value, visible):
            return None
        if version.rationale and not references_visible(version.rationale, visible):
            version = replace(version, rationale=None)
        return ApprovedEvidence(version, row[8], row[9])

    def confirmations(
        self, doc_id: str, project_id: str, role: str, as_of: int
    ) -> tuple[MeetingEvidence, ...]:
        rows = self.connection.execute(
            """
            SELECT DISTINCT m.meeting_id, m.timestamp_utc, m.transcript_excerpt
              FROM edges e JOIN meetings m ON m.meeting_id = e.source_id
              JOIN access_policy a ON a.visibility = m.visibility
              JOIN documents d ON d.doc_id = e.target_id
              JOIN access_policy target_policy ON target_policy.visibility = d.visibility
             WHERE e.target_id = ? AND e.relation = 'CONFIRMS'
               AND e.evidence_id = m.meeting_id
               AND m.project_id = ? AND d.project_id = m.project_id
               AND a.viewer_role = ? AND target_policy.viewer_role = ?
               AND m.timestamp_utc <= ? AND d.timestamp_utc <= ?
               AND d.status = 'Approved'
               AND NOT EXISTS (
                   SELECT 1 FROM edges ref
                   JOIN documents additional ON additional.doc_id = ref.target_id
                   WHERE ref.source_id = m.meeting_id
                     AND (additional.timestamp_utc > ? OR NOT EXISTS (
                        SELECT 1 FROM access_policy allowed
                        WHERE allowed.viewer_role = ? AND allowed.visibility = additional.visibility
                     ))
               )
             ORDER BY m.timestamp_utc, m.meeting_id
             LIMIT 8
            """,
            (doc_id, project_id, role, role, as_of, as_of, as_of, role),
        )
        visible = self.visible_reference_ids(project_id, role, as_of)
        return tuple(MeetingEvidence(*row) for row in rows if references_visible(row[2], visible))
