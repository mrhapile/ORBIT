PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS schema_versions(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
CREATE TABLE users(
 id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, salt BLOB NOT NULL,
 digest BLOB NOT NULL, active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
 created_at TEXT NOT NULL
);
CREATE TABLE sessions(
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
 expires_at INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0 CHECK(revoked IN (0,1))
);
CREATE INDEX session_user ON sessions(user_id);
CREATE TABLE organizations(id TEXT PRIMARY KEY, name TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE memberships(
 organization_id TEXT NOT NULL REFERENCES organizations(id), user_id TEXT NOT NULL REFERENCES users(id),
 role TEXT NOT NULL CHECK(role IN ('owner','administrator','operations_manager','process_owner','analyst','member','viewer')),
 PRIMARY KEY(organization_id,user_id)
);
CREATE TABLE records(
 organization_id TEXT NOT NULL REFERENCES organizations(id), id TEXT NOT NULL,
 kind TEXT NOT NULL, data TEXT NOT NULL CHECK(json_valid(data)), revision INTEGER NOT NULL DEFAULT 1,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 PRIMARY KEY(organization_id,id), UNIQUE(organization_id,kind,id)
);
CREATE INDEX records_kind ON records(organization_id,kind,created_at,id);
CREATE TABLE record_links(
 organization_id TEXT NOT NULL, record_id TEXT NOT NULL, target_id TEXT NOT NULL,
 relationship TEXT NOT NULL,
 PRIMARY KEY(organization_id,record_id,target_id,relationship),
 FOREIGN KEY(organization_id,record_id) REFERENCES records(organization_id,id),
 FOREIGN KEY(organization_id,target_id) REFERENCES records(organization_id,id)
);
CREATE INDEX record_targets ON record_links(organization_id,target_id);
CREATE TABLE external_keys(
 organization_id TEXT NOT NULL, source_id TEXT NOT NULL, kind TEXT NOT NULL,
 external_id TEXT NOT NULL, record_id TEXT NOT NULL, content_hash TEXT NOT NULL,
 PRIMARY KEY(organization_id,source_id,kind,external_id),
 FOREIGN KEY(organization_id,source_id) REFERENCES records(organization_id,id),
 FOREIGN KEY(organization_id,record_id) REFERENCES records(organization_id,id)
);
CREATE TABLE audit_events(
 id INTEGER PRIMARY KEY AUTOINCREMENT, organization_id TEXT REFERENCES organizations(id),
 user_id TEXT NOT NULL REFERENCES users(id), action TEXT NOT NULL, record_id TEXT,
 recorded_at TEXT NOT NULL, detail TEXT NOT NULL CHECK(json_valid(detail))
);
CREATE INDEX audit_org ON audit_events(organization_id,id);
CREATE TABLE record_versions(
 organization_id TEXT NOT NULL, record_id TEXT NOT NULL, revision INTEGER NOT NULL,
 data TEXT NOT NULL CHECK(json_valid(data)), recorded_at TEXT NOT NULL,
 PRIMARY KEY(organization_id,record_id,revision),
 FOREIGN KEY(organization_id,record_id) REFERENCES records(organization_id,id)
);
CREATE TABLE jobs(
 id TEXT NOT NULL, organization_id TEXT NOT NULL REFERENCES organizations(id),
 user_id TEXT NOT NULL REFERENCES users(id), type TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed','cancelled')),
 payload TEXT NOT NULL CHECK(json_valid(payload)), result TEXT CHECK(result IS NULL OR json_valid(result)),
 idempotency_key TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
 lease_owner TEXT, lease_until INTEGER, retry_at INTEGER NOT NULL DEFAULT 0,
 progress INTEGER NOT NULL DEFAULT 0, error TEXT, created_at TEXT NOT NULL, finished_at TEXT,
 PRIMARY KEY(organization_id,id), UNIQUE(organization_id,type,idempotency_key)
);
CREATE INDEX jobs_acquire ON jobs(status,retry_at,lease_until);
