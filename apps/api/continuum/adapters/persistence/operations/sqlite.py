"""Transactional operational store with tenant-aware references."""

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import cast

from pydantic import JsonValue

from continuum.domain.operations.models import Entity, Organization, Record, Role, identifier, now

LEASE_SECONDS = 300


class SQLiteOperationsRepository:
    def __init__(self, path: Path, migrations: Path | None = None):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=10)
        path.chmod(0o600)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=10000")
        self.lock = threading.RLock()
        self.depth = threading.local()
        migrations = migrations or Path(__file__).resolve().parents[6] / "db/operations_migrations"
        if not migrations.is_dir():
            migrations = Path(__file__).with_name("migrations")
        with self.lock:
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS schema_versions("
                "version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
            )
            for path_sql in sorted(migrations.glob("*.sql")):
                version = int(path_sql.stem.split("_")[0])
                if not self.db.execute(
                    "SELECT 1 FROM schema_versions WHERE version=?", (version,)
                ).fetchone():
                    script = path_sql.read_text().replace("PRAGMA foreign_keys = ON;", "")
                    try:
                        self.db.executescript("BEGIN IMMEDIATE;\n" + script)
                        self.db.execute(
                            "INSERT INTO schema_versions VALUES (?,?)", (version, now().isoformat())
                        )
                        self.db.execute("COMMIT")
                    except Exception:
                        if self.db.in_transaction:
                            self.db.execute("ROLLBACK")
                        raise
            if not self.db.execute("SELECT 1 FROM schema_versions WHERE version=1").fetchone():
                raise ValueError("Operational migrations unavailable")

    @contextmanager
    def transaction(self) -> Iterator[None]:
        with self.lock:
            nested = getattr(self.depth, "active", False)
            if nested:
                yield
                return
            self.db.execute("BEGIN IMMEDIATE")
            self.depth.active = True
            try:
                yield
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            finally:
                self.depth.active = False

    def close(self) -> None:
        with self.lock:
            self.db.close()

    def publication_revision(self, org: str) -> int:
        with self.lock:
            row = self.db.execute(
                "SELECT publication_revision FROM organizations WHERE id=?", (org,)
            ).fetchone()
            if row is None:
                raise LookupError("Organization unavailable")
            return int(row[0])

    def put(
        self,
        org: str,
        kind: str,
        entity: Entity,
        user: str,
        links: list[tuple[str, str]] | None = None,
    ) -> None:
        if entity.organization_id != org:
            raise ValueError("Organization mismatch")
        with self.transaction():
            existing = self.db.execute(
                "SELECT kind,revision FROM records WHERE organization_id=? AND id=?",
                (org, entity.id),
            ).fetchone()
            if existing and existing["kind"] != kind:
                raise ValueError("Record type mismatch")
            revision = existing["revision"] + 1 if existing else 1
            data = entity.model_dump_json()
            stamp = now().isoformat()
            self.db.execute(
                "INSERT INTO records VALUES (?,?,?,?,?,?,?) "
                "ON CONFLICT(organization_id,id) DO UPDATE SET "
                "data=excluded.data,revision=excluded.revision,updated_at=excluded.updated_at",
                (org, entity.id, kind, data, revision, entity.created_at.isoformat(), stamp),
            )
            self.db.execute(
                "INSERT INTO record_versions VALUES (?,?,?,?,?)",
                (org, entity.id, revision, data, stamp),
            )
            if links is not None:
                self.db.execute(
                    "DELETE FROM record_links WHERE organization_id=? AND record_id=?",
                    (org, entity.id),
                )
                self.db.executemany(
                    "INSERT INTO record_links VALUES (?,?,?,?)",
                    [(org, entity.id, target, relationship) for target, relationship in links],
                )
            self.audit(org, user, f"{kind}.saved", entity.id, {"revision": revision})

    def get(self, org: str, kind: str, identifier: str) -> Record:
        with self.lock:
            row = self.db.execute(
                "SELECT * FROM records WHERE organization_id=? AND kind=? AND id=?",
                (org, kind, identifier),
            ).fetchone()
            if row is None:
                raise LookupError("Record unavailable")
            return Record(id=row["id"], kind=row["kind"], data=json.loads(row["data"]))

    def list_records(self, org: str, kind: str) -> list[Record]:
        with self.lock:
            rows = self.db.execute(
                "SELECT * FROM records WHERE organization_id=? AND kind=? ORDER BY created_at,id",
                (org, kind),
            ).fetchall()
            return [Record(id=r["id"], kind=r["kind"], data=json.loads(r["data"])) for r in rows]

    def audit(
        self,
        org: str | None,
        user: str,
        action: str,
        record: str | None,
        detail: dict[str, JsonValue] | None = None,
    ) -> None:
        with self.lock:
            self.db.execute(
                "INSERT INTO "
                "audit_events(organization_id,user_id,action,record_id,recorded_at,detail) "
                "VALUES (?,?,?,?,?,?)",
                (org, user, action, record, now().isoformat(), json.dumps(detail or {})),
            )

    def user(self, username: str) -> tuple[str, bytes, bytes] | None:
        with self.lock:
            row = self.db.execute(
                "SELECT id,salt,digest FROM users WHERE username=? AND active=1", (username,)
            ).fetchone()
            return (row[0], row[1], row[2]) if row else None

    def create_user(self, username: str, salt: bytes, digest: bytes) -> str:
        user_id = identifier()
        with self.transaction():
            self.db.execute(
                "INSERT INTO users VALUES (?,?,?,?,1,?)",
                (user_id, username, salt, digest, now().isoformat()),
            )
            self.audit(None, user_id, "user.provisioned", user_id)
        return user_id

    def save_session(self, token_hash: str, user: str, expires: int) -> None:
        with self.lock:
            self.db.execute("INSERT INTO sessions VALUES (?,?,?,0)", (token_hash, user, expires))

    def session(self, token_hash: str, instant: int) -> tuple[str, str] | None:
        with self.lock:
            row = self.db.execute(
                "SELECT u.id,u.username FROM sessions s JOIN users u ON u.id=s.user_id "
                "WHERE s.token_hash=? AND s.revoked=0 AND s.expires_at>? AND u.active=1",
                (token_hash, instant),
            ).fetchone()
            return (row[0], row[1]) if row else None

    def revoke_session(self, token_hash: str) -> None:
        with self.lock:
            self.db.execute("UPDATE sessions SET revoked=1 WHERE token_hash=?", (token_hash,))

    def role(self, org: str, user: str) -> Role | None:
        with self.lock:
            row = self.db.execute(
                "SELECT role FROM memberships WHERE organization_id=? AND user_id=?", (org, user)
            ).fetchone()
            return Role(row[0]) if row else None

    def organizations(self, user: str) -> list[Organization]:
        with self.lock:
            return [
                Organization.model_validate_json(row[0])
                for row in self.db.execute(
                    "SELECT o.data FROM organizations o JOIN memberships m ON "
                    "o.id=m.organization_id WHERE m.user_id=? ORDER BY o.name",
                    (user,),
                ).fetchall()
            ]

    def update_organization(self, organization: Organization, user: str) -> None:
        with self.transaction():
            self.db.execute(
                "UPDATE organizations SET name=?,data=? WHERE id=?",
                (organization.name, organization.model_dump_json(), organization.id),
            )
            self.audit(organization.id, user, "organization.updated", organization.id)

    def history(self, org: str, identifier: str) -> list[dict[str, JsonValue]]:
        with self.lock:
            return [
                {"revision": row[0], "recorded_at": row[1], "data": json.loads(row[2])}
                for row in self.db.execute(
                    "SELECT revision,recorded_at,data FROM record_versions "
                    "WHERE organization_id=? AND record_id=? ORDER BY revision DESC LIMIT 200",
                    (org, identifier),
                ).fetchall()
            ]

    def create_organization(self, organization: Organization, user: str) -> None:
        with self.transaction():
            self.db.execute(
                "INSERT INTO organizations(id,name,data) VALUES (?,?,?)",
                (organization.id, organization.name, organization.model_dump_json()),
            )
            self.set_membership(organization.id, user, Role.OWNER, user)

    def set_membership(self, org: str, user: str, role: Role | None, actor: str) -> None:
        with self.transaction():
            current = self.role(org, user)
            if current == Role.OWNER and role != Role.OWNER:
                count = self.db.execute(
                    "SELECT count(*) FROM memberships WHERE organization_id=? AND role='owner'",
                    (org,),
                ).fetchone()[0]
                if count <= 1:
                    raise ValueError("Cannot remove the final owner")
            if role is None:
                self.db.execute(
                    "DELETE FROM memberships WHERE organization_id=? AND user_id=?", (org, user)
                )
            else:
                self.db.execute(
                    "INSERT INTO memberships VALUES (?,?,?) ON "
                    "CONFLICT(organization_id,user_id) DO UPDATE SET role=excluded.role",
                    (org, user, role.value),
                )
            self.audit(
                org, actor, "membership.changed", user, {"role": role.value if role else None}
            )

    def members(self, org: str) -> list[dict[str, str]]:
        with self.lock:
            return [
                {"user_id": r[0], "username": r[1], "role": r[2]}
                for r in self.db.execute(
                    "SELECT u.id,u.username,m.role FROM memberships m JOIN users u ON "
                    "u.id=m.user_id WHERE m.organization_id=? ORDER BY u.username",
                    (org,),
                ).fetchall()
            ]

    def external(self, org: str, source: str, kind: str, key: str) -> tuple[str, str] | None:
        with self.lock:
            row = self.db.execute(
                "SELECT record_id,content_hash FROM external_keys WHERE "
                "organization_id=? AND source_id=? AND kind=? AND external_id=?",
                (org, source, kind, key),
            ).fetchone()
            return (row[0], row[1]) if row else None

    def bind_external(
        self, org: str, source: str, kind: str, key: str, record: str, content_hash: str
    ) -> None:
        with self.lock:
            self.db.execute(
                "INSERT INTO external_keys VALUES (?,?,?,?,?,?)",
                (org, source, kind, key, record, content_hash),
            )

    def enqueue(
        self, org: str, user: str, kind: str, key: str, payload: dict[str, JsonValue]
    ) -> str:
        with self.transaction():
            existing = self.db.execute(
                "SELECT id FROM jobs WHERE organization_id=? AND type=? AND idempotency_key=?",
                (org, kind, key),
            ).fetchone()
            if existing:
                return str(existing[0])
            job_id = identifier()
            self.db.execute(
                "INSERT INTO "
                "jobs(id,organization_id,user_id,type,status,payload,idempotency_key,created_at) "
                "VALUES (?,?,?,?,'queued',?,?,?)",
                (job_id, org, user, kind, json.dumps(payload), key, now().isoformat()),
            )
            self.audit(org, user, "job.queued", job_id)
            return job_id

    def job(self, org: str, identifier: str) -> dict[str, JsonValue]:
        with self.lock:
            row = self.db.execute(
                "SELECT * FROM jobs WHERE organization_id=? AND id=?", (org, identifier)
            ).fetchone()
            if row is None:
                raise LookupError("Job unavailable")
            result = dict(row)
            for key in ("payload", "result"):
                if result[key] is not None:
                    result[key] = json.loads(result[key])
            return cast(dict[str, JsonValue], result)

    def claim(self, worker: str, instant: int) -> dict[str, JsonValue] | None:
        with self.transaction():
            self.db.execute(
                "UPDATE jobs SET status='failed',error='Retry limit exhausted',finished_at=? "
                "WHERE status='running' AND lease_until<=? AND attempts>=3",
                (now().isoformat(), instant),
            )
            row = self.db.execute(
                "SELECT organization_id,id FROM jobs WHERE ((status='queued' AND "
                "retry_at<=?) OR (status='running' AND lease_until<=?)) AND attempts<3 "
                "ORDER BY created_at LIMIT 1",
                (instant, instant),
            ).fetchone()
            if row is None:
                return None
            self.db.execute(
                "UPDATE jobs SET "
                "status='running',lease_owner=?,lease_until=?,attempts=attempts+1,started_at=?, "
                "progress=0,error=NULL "
                "WHERE organization_id=? AND id=?",
                (worker, instant + LEASE_SECONDS, now().isoformat(), row[0], row[1]),
            )
            return self.job(row[0], row[1])

    def renew(self, org: str, identifier: str, worker: str, instant: int, progress: int) -> bool:
        with self.lock:
            result = self.db.execute(
                "UPDATE jobs SET lease_until=?,progress=max(progress,?) "
                "WHERE organization_id=? AND id=? AND status='running' AND lease_owner=? "
                "AND lease_until>?",
                (instant + LEASE_SECONDS, progress, org, identifier, worker, instant),
            )
            return result.rowcount == 1

    def finish(
        self,
        org: str,
        identifier: str,
        worker: str,
        result: dict[str, JsonValue] | None,
        error: str | None,
    ) -> None:
        with self.lock:
            self.db.execute(
                "UPDATE jobs SET "
                "status=?,result=?,error=?,progress=100,finished_at=?,"
                "lease_owner=NULL,lease_until=NULL "
                "WHERE organization_id=? AND id=? AND status='running' AND lease_owner=?",
                (
                    "failed" if error else "succeeded",
                    json.dumps(result) if result is not None else None,
                    error,
                    now().isoformat(),
                    org,
                    identifier,
                    worker,
                ),
            )

    def retry(self, org: str, identifier: str, worker: str, instant: int) -> None:
        with self.transaction():
            job = self.job(org, identifier)
            attempts = int(str(job["attempts"]))
            self.db.execute(
                "UPDATE jobs SET status=?,retry_at=?,error=?,lease_owner=NULL,lease_until=NULL "
                "WHERE organization_id=? AND id=? AND status='running' AND lease_owner=?",
                (
                    "queued" if attempts < 3 else "failed",
                    instant + 5 * (2**attempts),
                    "Transient processing failure",
                    org,
                    identifier,
                    worker,
                ),
            )

    def cancel(self, org: str, identifier: str) -> bool:
        with self.lock:
            result = self.db.execute(
                "UPDATE jobs SET status='cancelled',lease_owner=NULL,lease_until=NULL,"
                "finished_at=? "
                "WHERE organization_id=? AND id=? AND status IN ('queued','running')",
                (now().isoformat(), org, identifier),
            )
            return result.rowcount == 1

    def cancel_pending(self, org: str) -> None:
        with self.lock:
            self.db.execute(
                "UPDATE jobs SET status='cancelled',lease_owner=NULL,lease_until=NULL,"
                "finished_at=? "
                "WHERE organization_id=? AND status IN ('queued','running')",
                (now().isoformat(), org),
            )

    def audit_history(self, org: str, limit: int, offset: int) -> list[dict[str, JsonValue]]:
        with self.lock:
            return [
                cast(dict[str, JsonValue], dict(row))
                for row in self.db.execute(
                    "SELECT id,user_id,action,record_id,recorded_at,detail FROM "
                    "audit_events WHERE organization_id=? ORDER BY id DESC LIMIT ? OFFSET ?",
                    (org, limit, offset),
                ).fetchall()
            ]
