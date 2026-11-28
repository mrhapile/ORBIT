-- Version 1: normalized organizational evidence with immutable source provenance.
PRAGMA foreign_keys = ON;

CREATE TABLE snapshot (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    source_sha256 TEXT NOT NULL CHECK (length(source_sha256) = 64),
    connector TEXT NOT NULL,
    schema_version INTEGER NOT NULL CHECK (schema_version = 1),
    counts_json TEXT NOT NULL,
    version_count INTEGER NOT NULL CHECK (version_count >= 0),
    edge_count INTEGER NOT NULL CHECK (edge_count >= 0),
    policy_count INTEGER NOT NULL CHECK (policy_count >= 0)
);

CREATE TABLE entities (
    entity_id TEXT PRIMARY KEY,
    source_sheet TEXT NOT NULL,
    source_row INTEGER NOT NULL CHECK (source_row >= 2),
    UNIQUE (source_sheet, source_row)
) STRICT;

CREATE TABLE people (
    person_id TEXT PRIMARY KEY REFERENCES entities(entity_id),
    name TEXT NOT NULL,
    team TEXT NOT NULL,
    role TEXT NOT NULL
) STRICT;

CREATE TABLE projects (
    project_id TEXT PRIMARY KEY REFERENCES entities(entity_id),
    project TEXT NOT NULL
) STRICT;

CREATE TABLE documents (
    doc_id TEXT PRIMARY KEY REFERENCES entities(entity_id),
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    title TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('Approved','Draft','Unapproved','Reference')),
    timestamp TEXT NOT NULL,
    timestamp_utc INTEGER NOT NULL,
    author_id TEXT NOT NULL REFERENCES people(person_id),
    visibility TEXT NOT NULL CHECK (visibility IN ('Internal','Restricted')),
    supersedes_doc TEXT REFERENCES documents(doc_id) DEFERRABLE INITIALLY DEFERRED,
    body TEXT NOT NULL
) STRICT;

CREATE TABLE messages (
    message_id TEXT PRIMARY KEY REFERENCES entities(entity_id),
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    timestamp TEXT NOT NULL,
    timestamp_utc INTEGER NOT NULL,
    author_id TEXT NOT NULL REFERENCES people(person_id),
    channel TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK (visibility IN ('Internal','Restricted')),
    body TEXT NOT NULL
) STRICT;

CREATE TABLE tasks (
    task_id TEXT PRIMARY KEY REFERENCES entities(entity_id),
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    owner_id TEXT NOT NULL REFERENCES people(person_id),
    title TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('Open','In progress','Done')),
    due_date TEXT NOT NULL,
    source_doc TEXT NOT NULL REFERENCES documents(doc_id),
    visibility TEXT NOT NULL CHECK (visibility IN ('Internal','Restricted'))
) STRICT;

CREATE TABLE meetings (
    meeting_id TEXT PRIMARY KEY REFERENCES entities(entity_id),
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    timestamp TEXT NOT NULL,
    timestamp_utc INTEGER NOT NULL,
    chair_id TEXT NOT NULL REFERENCES people(person_id),
    visibility TEXT NOT NULL CHECK (visibility IN ('Internal','Restricted')),
    transcript_excerpt TEXT NOT NULL
) STRICT;

CREATE TABLE viewer_roles (
    viewer_role TEXT PRIMARY KEY CHECK (viewer_role IN ('External','Staff','Manager'))
) STRICT;

CREATE TABLE access_policy (
    viewer_role TEXT NOT NULL REFERENCES viewer_roles(viewer_role),
    visibility TEXT NOT NULL CHECK (visibility IN ('Internal','Restricted')),
    PRIMARY KEY (viewer_role, visibility)
) STRICT;

CREATE TABLE decision_versions (
    doc_id TEXT PRIMARY KEY REFERENCES documents(doc_id),
    project_id TEXT NOT NULL REFERENCES projects(project_id),
    topic TEXT NOT NULL,
    value TEXT NOT NULL,
    previous_value TEXT,
    rationale TEXT,
    previous_doc_id TEXT REFERENCES decision_versions(doc_id) DEFERRABLE INITIALLY DEFERRED,
    effective_at INTEGER NOT NULL
) STRICT;

CREATE TABLE edges (
    source_id TEXT NOT NULL REFERENCES entities(entity_id),
    relation TEXT NOT NULL,
    target_id TEXT NOT NULL REFERENCES entities(entity_id),
    evidence_id TEXT NOT NULL REFERENCES entities(entity_id),
    derivation TEXT NOT NULL CHECK (derivation IN ('structured','text_reference','text_inferred')),
    PRIMARY KEY (source_id, relation, target_id, evidence_id, derivation)
) STRICT;

CREATE INDEX documents_scope ON documents(project_id, visibility, timestamp_utc);
CREATE INDEX messages_scope ON messages(project_id, visibility, timestamp_utc);
CREATE INDEX meetings_scope ON meetings(project_id, visibility, timestamp_utc);
CREATE INDEX tasks_scope ON tasks(project_id, visibility);
CREATE INDEX task_source ON tasks(source_doc);
CREATE INDEX decision_scope ON decision_versions(project_id, topic, effective_at);
CREATE INDEX edge_target ON edges(target_id, relation);
CREATE INDEX edge_evidence ON edges(evidence_id);

PRAGMA user_version = 1;
