# Continuum Current State and Future Implementation Roadmap

- **Project:** INNOVEDAM 2026, PS-01 (The Missing Context)
- **Updated:** 29 November 2026
- **Code baseline:** `8baec1d` on `main`, pushed to the [ORBIT repository](https://github.com/mrhapile/ORBIT)
- **Current milestone:** G9 complete; G10 Gmail evidence-search pilot implemented; persistent workspace architecture pending.

Continuum helps employees understand what their organization decided, when that decision became valid, why it changed and which evidence supports it. The existing application is a working local prototype with a verified decision-resolution engine, a redesigned web interface, natural-language decision conversations, and three live OAuth integrations. Its first live-data search pilot reads selected Gmail messages on demand.

The next major development goal is to turn this prototype into a multi-user workspace application: users retain their authorized connector connections between visits, administrators create and manage workspaces, and eligible connected sources synchronize automatically when users return. This requires a durable database, a real identity and membership model, encrypted credential storage, incremental synchronization and permission-aware evidence indexing. The existing decision engine must remain correct throughout the migration.

## 1. Product vision and the original problem

Organizations distribute decisions across documents, emails, discussions, meeting notes and tasks. A recent conversation may be only a suggestion; an older document may represent a previously valid decision; a newer approved decision may be inaccessible to a particular employee. A useful organizational memory system must understand the difference rather than returning whichever search result looks most relevant.

Continuum's original PS-01 approach combines a knowledge graph, a versioned decision ledger, historical reconstruction, permission-aware retrieval and an explanation interface. It is grounded in the released participant workbook, not a separate later governance specification. The central question remains: **what was the authorized, approved decision at a requested time, and what evidence supports it?**

For example, the Atlas checkout release window was initially Friday at 18:00. A later approved revision moved it to Tuesday at 10:00 because customer acceptance criteria changed. An unapproved working note suggesting Friday at 20:00 must not supersede either approved version. The resolver distinguishes these possibilities and excludes future evidence from an earlier query.

Live Gmail, Slack and Jira records will give employees additional supporting context. They must not automatically acquire the authority of an approved decision just because they were found in a connector or interpreted by an LLM.

## 2. Current development status

| Checkpoint | Deliverable | Status |
|---|---|---|
| G0 | Modular backend, frontend, tooling and CI | Complete |
| G1 | Excel ingestion, canonical data, ledger and graph | Complete |
| G2 | Temporal context resolver | Complete |
| G3 | Authenticated API and workbook access rules | Complete for demo identities |
| G4 | Employee workspace | Complete |
| G5 | Decision Explorer, Time Machine and Knowledge Graph | Complete |
| G6 | Reproducible evaluation | Complete; workbook benchmark passed 678 compound checks at G6 |
| G7 | Portable offline release | Offline bundle verified at G7; rebuild and Docker gate pending |
| G8 | Hosted deployment preparation | Prepared; live deployment unverified |
| Conversation | Natural-language and follow-up workflow, optional Gemini | Implemented |
| Redesign | Editorial product UI and public landing page | Implemented |
| G9 | Gmail, Slack and Jira OAuth pilots | Implemented; all three live authorizations verified by the project owner |
| G10 initial pilot | Consent-gated Gmail evidence retrieval | Implemented; automated tests passed; live retrieval remains a manual verification gate |
| G10A–G14 | Persistent workspace architecture and deployment | Planned, as detailed below |

The milestone labels from the earlier [development status report](Continuum_Development_Status.md) describe the original workbook and deployment checkpoints. This is the current roadmap following the addition of the conversational layer and live connectors. The new G10A–G14 sequence supersedes the earlier remaining-work sequence.

## 3. What the application does today

### 3.1 Workbook ingestion and organizational model

The Excel connector reads `PS01_Missing_Context.xlsx`, validates sheets, required fields, identifiers, timestamp formats, references and visibility rules, then publishes a read-only SQLite snapshot. The importer derives the versioned decisions and graph relationships. A failed import leaves the previous valid snapshot intact.

| Sheet | Rows | Purpose |
|---|---:|---|
| Readme | 14 total rows | Dataset notes and counts |
| People | 30 | Fictional employees and roles |
| Projects | 20 | Project identities |
| Documents | 100 | Approved and unapproved versions, drafts and references |
| Messages | 500 | Email, chat and ticket discussions |
| Tasks | 50 | Work items and source-document links |
| Meetings | 20 | Review confirmations and rationale |
| Practice_Queries | 14 | Released test questions |
| Access_Rules | 3 | Role and visibility policy |

The organizational entity sheets contain 720 records (670 evidence records). The verified snapshot derived 40 approved decision versions, 20 supersession links and 1,482 graph edges. Workbook timestamps use IST and are normalized for reliable comparisons. Practice questions are kept out of runtime evidence. Full field schemas and import assumptions are in the [earlier status report](Continuum_Development_Status.md) and [ingestion runbook](runbooks/ingestion.md).

### 3.2 Context resolution engine

The deterministic resolver identifies the project and decision topic, finds the valid approved version at the selected time, applies the authenticated user's visibility rules, and assembles supporting evidence. It can report the current value, previous value, change reason, approver, relevant timestamps and alternatives where the corresponding evidence is available.

It handles ambiguous requests and missing evidence without inventing facts. If the current decision is restricted, the engine must not expose the restricted value or falsely present an older visible version as still approved. Source previews are bound to the originating project, date and snapshot.

The resolver is the authority for decisions; model output is not trusted to decide organizational facts. See the [resolution runbook](runbooks/resolution.md).

### 3.3 Authentication and access control

The current prototype uses local Staff, Manager and External demo accounts. The server validates password hashes and issues a revocable, signed, HttpOnly session cookie. Sessions are process-local, have bounded lifetimes and are not durable across a server restart. Browsers cannot submit their own authorization role.

| Workbook role | Current visibility |
|---|---|
| Staff | Internal evidence |
| Manager | Internal and Restricted evidence |
| External | No organizational evidence |

Every protected query, project-listing, decision, history, graph and source request checks authorization before reading evidence. Logout and session changes clear account-scoped UI. The application also has request-size constraints, rate limiting, private/no-store API responses and sanitized request logging.

This is not yet a real account registration, tenancy or workspace membership system. Demo identities are not sufficient for storing real organizational connector grants. The [authentication runbook](runbooks/authentication.md) documents the current mechanism.

### 3.4 Employee-facing workspace

| View | What it does |
|---|---|
| Ask Continuum | Submit a decision question in a project and as-of context; inspect the answer and citations. |
| Conversation | Ask in natural language and continue with follow-up questions while preserving the reviewed decision context. |
| Decision Explorer | Browse accessible approved decisions and their supporting records. |
| Time Machine | View earlier approved revisions, evidence eligibility and changes across timestamps. |
| Knowledge Graph | Explore accessible connected entities, records, decisions and relationships. |
| Connectors | Authorize Gmail, Slack and Jira, view connection status, disconnect and use the Gmail search pilot. |

The frontend uses React and TypeScript, generated OpenAPI contracts, responsive layouts, keyboard navigation and a quick-switch command menu. The visual system uses Newsreader, Manrope and IBM Plex Mono with a warm paper, forest-green and dark navigation palette. The public landing page (`/`) explains the product using fictional interactive examples. Sign-in is at `/login`; the authenticated workspace is at `/app`.

The public landing page does not fetch authenticated workspace data. See the [interface design](ui-design.md) and [frontend runbook](runbooks/frontend.md).

### 3.5 Conversational and LLM layer

Conversation accepts ordinary phrasing and supports questions such as “What was the original plan?” and “Why did it change?”. Every turn is re-resolved against the current authenticated project and time; the conversation context is a bounded hint, not a source of authority.

Gemini is an optional server-side intent classifier. With explicit per-question consent, it receives only the typed question and the reviewed topic schema and returns a topic label. It cannot generate authoritative facts or read the workbook. Local Ollama is optional; deterministic chat remains available without either provider. Chat history is currently in browser memory and not persisted.

Live connected email excerpts are not sent to Gemini. A future connected-source conversational experience must establish a separate retrieval and privacy boundary. See the [conversation runbook](runbooks/conversation.md).

### 3.6 Live connectors and Gmail evidence search

Continuum now supports three provider authorization flows. All use server-owned state and short-lived transaction cookies; Gmail and Slack use PKCE, and Jira uses Atlassian's confidential server-side authorization code flow. Provider identity is verified after authorization. Tokens remain on the backend and are not returned to the browser.

| Connector | Authorization | Current retrieval | Scope or boundary |
|---|---|---|---|
| Excel | Local workbook import | Full validated workbook snapshot | Explicit local file and workbook rules |
| Gmail | Live OAuth verified | Gmail Search pilot implemented | Exact user-created label, read-only; bounded plaintext excerpts |
| Slack | Live OAuth verified | Identity verification only | Read-only user scopes for public channels; no posting, DMs or private channels |
| Jira Cloud | Live OAuth verified | Account and site verification only | Read-only issue and user scopes; explicitly configured test site |

The Gmail Search pilot requires explicit consent for every request. It resolves a user-created label, reads up to 20 message IDs from its first page, verifies current label membership, skips unsupported or ineligible content, builds a transient lexical index and returns up to ten matching excerpts with message IDs and received timestamps. Search applies a receive-time cutoff; it does not reconstruct historical label membership. The browser clears results after two minutes, navigation, disconnect or sign-out. No mailbox content is persisted on disk, merged into the approved decision ledger or sent to an LLM.

The current synchronization pilot is intentionally limited. It does not provide scheduled jobs, an incremental cursor, durable search results or full mailbox synchronization. Slack and Jira content retrieval are still pending. The [connector runbook](runbooks/connectors.md) contains live authorization and Gmail test instructions.

## 4. Current architecture and codebase

Continuum is a modular monolith, rather than a set of microservices. It runs as a single FastAPI service with a React client and a read-only SQLite snapshot. Local development uses Vite; the production build is served from the same origin as the API.

```mermaid
flowchart TD
    A[React frontend] --> B[FastAPI routes and authorization]
    B --> C[Application services]
    C --> D[Decision resolver and knowledge service]
    C --> E[Conversation intent classification]
    C --> F[Live connector service]
    D --> G[(Read-only SQLite workbook snapshot)]
    E --> H[Optional Gemini or local model]
    F --> I[Gmail, Slack, Jira OAuth]
    F --> J[Transient Gmail evidence search]
    K[Excel importer] --> G
```

| Location | Responsibility |
|---|---|
| `apps/api/continuum/domain/` | Pure decision, temporal, identity and evidence rules |
| `apps/api/continuum/application/` | Resolver, knowledge, session, conversation and connector use cases |
| `apps/api/continuum/adapters/connectors/` | Excel and OAuth adapters, Gmail label reader |
| `apps/api/continuum/adapters/persistence/` | SQLite snapshot and repository implementations |
| `apps/api/continuum/http/` | Validated API requests, authorization and safe responses |
| `apps/api/continuum/bootstrap.py` | Composition of services and frontend hosting |
| `apps/web/src/features/` | User-facing feature modules, including connectors and conversation |
| `apps/web/src/api/` | Generated schema and typed API client |
| `apps/web/src/ui/` | Shared components, design tokens and responsive styles |
| `db/migrations/` | Existing versioned SQLite schema |
| `tools/`, `tests/`, `eval/` | Import tools, verification, browser tests and benchmark |
| `deploy/`, `render.yaml`, `Dockerfile` | Release and hosting configuration |
| `docs/` | Research, development records and runbooks |

The proposed PostgreSQL runtime database will be introduced beside the existing SQLite snapshot. This preserves a known-good decision baseline, rather than replacing tested domain and query logic in one large rewrite.

## 5. Why the architecture needs to change

There are three linked problems with the current prototype.

1. Connector grants are tied to the session and backend process. They expire, disconnect at logout, and are lost when the backend restarts. Users must authorize again even when their provider permission has not been revoked.
2. The application has demo accounts rather than durable identities and workspace memberships. It cannot safely assign connector ownership, invite members, separate organizations, or enforce per-workspace access to imported records.
3. Gmail search reads fresh data only after a user explicitly submits a request. There are no persisted source selections, synchronization cursors or jobs. Slack and Jira cannot yet retrieve content. Repeated full downloads would waste provider quotas and produce inconsistent results.

These are architectural dependencies, not three isolated UI changes. First we must establish durable identity and workspace ownership, then migrate credentials, then build background synchronization and evidence access on that foundation.

## 6. Target multi-user architecture

### 6.1 Technology choices

Use Supabase-managed PostgreSQL for durable transactional application state and Supabase Auth for registered identities. Retain FastAPI as the trusted application boundary and React as the frontend. The free plan is the proposed hackathon environment; check [current Supabase limits](https://supabase.com/pricing) before provisioning. The existing SQLite workbook snapshot remains available during migration and the offline hackathon fallback.

Start with PostgreSQL full-text search and indexed metadata where persistence is permitted. A separate vector store, graph service or distributed queue is unnecessary for the first multi-user MVP. Later semantic indexing may be useful only after the same source access and provider data-use rules have been enforced for it.

```mermaid
flowchart TD
    UI[React application and workspace switcher] --> API[FastAPI authenticated API]
    AUTH[Supabase Auth] --> API
    API --> POLICY[Workspace and source authorization]
    POLICY --> DB[(PostgreSQL)]
    POLICY --> RESOLVER[Existing temporal decision engine]
    RESOLVER --> SNAPSHOT[(Existing workbook SQLite snapshot)]
    API --> QUEUE[Durable synchronization jobs]
    QUEUE --> WORKER[Bounded sync worker]
    WORKER --> VAULT[Server-only encrypted connector credentials]
    WORKER --> PROVIDERS[Gmail, Slack, Jira read APIs]
    WORKER --> DB
    POLICY --> SEARCH[Authorized connected-evidence retrieval]
    SEARCH --> CHAT[Conversation and citations]
```

The frontend never receives OAuth refresh tokens, database service credentials or decrypted connector secrets. The backend verifies the authenticated user, workspace membership and source permissions on every operation. The worker carries an explicit workspace/source context and rechecks authorization before reading or publishing records.

### 6.2 Workspace model and roles

An application user can belong to more than one workspace. A workspace is a tenant boundary: it has its own membership, source selections, connections, jobs, records, conversations and audit history. Switching workspaces must clear previous workspace state and cancel obsolete requests.

The proposed platform administrator can create workspaces and appoint the first workspace owner. A workspace owner/admin manages invitations, memberships, workspace settings and approved shared-source configuration. Ordinary members connect their own accounts, choose sources, and query permitted evidence. A manager role may receive additional approved workspace privileges. External members have intentionally restricted access.

| Capability | Platform admin | Workspace admin | Manager | Member | External |
|---|---|---|---|---|---|
| Create a workspace | Yes | No by default | No | No | No |
| Assign initial workspace owner | Yes | No | No | No | No |
| Manage memberships in own workspace | Only with membership and action permission | Yes | No by default | No | No |
| Connect own account | With eligible membership | Yes | Yes | Yes | No |
| Approve shared-source configuration | With eligible workspace permission | Yes | Configurable | No | No |
| View own authorized evidence | With eligible membership | Yes | Yes | Yes | Limited by policy |
| Read another user's private connector data merely because of role | No | No | No | No | No |

Platform and workspace administration are separate from evidence visibility. Existing workbook Staff/Manager/External rules remain separate domain policy and must not be replaced by a global admin override. Initial platform admin creation must be a trusted, audited bootstrap operation, never a role available to public registration. Membership invitations should expire, be single-use, and bind to the intended account and workspace.

### 6.3 Proposed PostgreSQL schema

The following tables are a design target, not an implemented migration. Choose UUID primary keys, timezone-aware timestamps, explicit foreign keys and migrations that can be applied repeatedly without accidental data loss. Supabase Auth owns credentials; application profiles reference authenticated user IDs rather than duplicating passwords.

| Table | Important fields and constraints |
|---|---|
| `profiles` | `user_id` (Auth identity), display name, created time, status |
| `platform_admins` | `user_id`, granted time, granted-by; privileged bootstrap only |
| `workspaces` | `id`, name, unique slug, status, creator, creation date |
| `workspace_members` | `workspace_id`, `user_id`, role, status; unique pair |
| `workspace_invitations` | Workspace, intended email or user, requested role, token digest, expiry, accepted time |
| `connector_connections` | Workspace, owner, provider, verified provider subject/resource identity, status, granted scopes, consent time; unique logical connection |
| `connector_credentials` | Connection ID, encrypted token material, expiration, key version, refresh version; server-only access |
| `connector_sources` | Connection and workspace, provider source ID, type, private/shared visibility, explicit sync consent, enabled status; unique connection/source pair |
| `sync_jobs` | Workspace, source/connection, job type, status, idempotency key, lease, attempts, retry time, safe error code |
| `sync_cursors` | Source, provider cursor, last successful high-water mark, generation |
| `source_records` | Workspace, source, external ID, type, source timestamp, last observation, deleted/revoked flag, allowed metadata/retention |
| `record_versions` | Record, provider revision, effective time, observation time, immutable provenance and content where permitted |
| `record_permissions` | Workspace/record/source, permitted principal or group, policy version, verification time |
| `conversations` | Workspace, owner, conversation title, context and created time |
| `conversation_messages` | Conversation, turn order, role, text, approved evidence references, date |
| `audit_logs` | Workspace, actor, action, target, time, outcome; no tokens or raw record text |

The source/record tables require provider-specific retention and data-use decisions before storing content. For Gmail, use permitted minimal metadata, short-lived retrieval and bounded cache where appropriate; do not treat authorization as permission to build permanent mailbox copies. For shared content, enforce both organizational sharing approval and the provider's access requirements. Neither searchable text nor embeddings may bypass the access policy.

Every tenant-bound foreign key must verify the parent belongs to the same workspace, not merely that an identifier exists. Add indexes for workspace/member lookup, enabled connections, due jobs, provider/source identity, record timestamps and authorized search. Enforce tenant isolation in backend repository queries and database row-level security (RLS) with default-deny policies. A privileged database service role bypasses RLS, so it must not be used casually for user-facing queries. Give the worker only the access necessary for its authorized tasks.

## 7. Persistent connector authorization design

### 7.1 Connection and credential lifecycle

When a user connects a provider, bind the OAuth transaction to the authenticated application user, selected workspace and intended provider. Upon successful identity verification, store a connection record and encrypt token material before persisting it. Unlike the current pilot, the connection survives sign-out, browser refresh and process restart. Logging out revokes the application session, not the stored connector grant.

On a later visit, the backend loads only that user's eligible connections in the selected workspace. Before contacting a provider, check expiry and refresh when needed. The refresh operation must be coordinated by a per-connection database lock or lease. This matters particularly for rotating refresh tokens: simultaneous refreshes must not overwrite a newer token with an older one. Persist the token pair and version atomically; log only fixed status codes.

| Provider | Required change | Important limit |
|---|---|---|
| Gmail | Request offline access and securely retain the refresh token; reauthorization may be needed for existing grants | External testing-mode refresh tokens normally expire after seven days for Gmail scopes; production verification may be required |
| Slack | Support token rotation and persist the newly issued refresh token atomically | PKCE/rotation and workspace policy affect token lifetime; revocation requires reconnection |
| Jira | Request `offline_access`, validate the same pinned site, rotate refresh-token pairs | Inactive or revoked grants require reauthorization |

References: [Google web-server OAuth](https://developers.google.com/identity/protocols/oauth2/web-server), [Google token expiration](https://developers.google.com/identity/protocols/oauth2/), [Slack rotation](https://docs.slack.dev/authentication/using-token-rotation/), [Slack PKCE](https://docs.slack.dev/authentication/using-pkce/) and [Atlassian 3LO](https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/).

Persistent authorization is not permanent provider access. A consent revocation, password/security policy change, admin block or expired refresh token must move the connection to `reconnect_required` and prevent further reads. Do not retry invalid credentials indefinitely. Disconnect means local credential deletion, job cancellation and removal of access to cached/indexed records; provide provider-specific grant revocation instructions or a supported explicit revoke action. Users must understand the difference between signing out and disconnecting.

### 7.2 Secret handling

- Encrypt OAuth credential material with an authenticated encryption scheme and a versioned encryption key managed outside the database (managed secret store for deployment; protected local environment for development). Use a vetted cryptographic library rather than custom encryption.
- Bind ciphertext to its connection/workspace identity. Support key rotation, transaction-safe token replacement and secret-free errors.
- Keep client secrets, database passwords, encryption keys and real local credentials out of Git, client bundles, logs, screenshots and release artifacts.
- Separate credential access from ordinary record queries. Authenticate all callers, validate roles and apply provider scope restrictions.
- Audit connector connect, disconnect, refresh outcome, source-configuration changes and credential rotation without recording sensitive values. Expired or failed grants must not reveal retained data.

## 8. Automatic incremental synchronization design

### 8.1 User experience when opening the application

After successful sign-in and workspace selection, the frontend calls a protected, same-origin operation to request synchronization of eligible enabled sources. The API validates memberships, confirms persisted synchronization consent and creates or reuses idempotent jobs. It responds immediately; the user can work while a bounded worker processes jobs. The UI displays the most recent successful sync, progress, partial failures, next retry and reconnect-required state. A manual refresh action uses the same job mechanism.

```mermaid
sequenceDiagram
    participant U as User
    participant W as Web workspace
    participant A as API
    participant D as PostgreSQL
    participant S as Sync worker
    participant P as Provider
    U->>W: Open authenticated workspace
    W->>A: Request synchronization
    A->>D: Verify membership and enabled sources
    A->>D: Create or reuse idempotent jobs
    A-->>W: Job statuses without blocking workspace
    S->>D: Claim job and recheck authorization
    S->>P: Refresh token if needed, fetch incremental changes
    S->>D: Commit eligible records and cursor atomically
    W->>A: Poll or subscribe to safe job status
    A-->>W: Updated status and last synced time
```

The public landing page must never start jobs. Browser reload, repeated login, resuming a tab or multiple tabs must not create redundant jobs for the same source. Use a short configurable freshness window, durable idempotency keys and bounded concurrency. Only explicitly configured, consented sources synchronize automatically; the user can pause synchronization or remove a source. A periodic schedule while users are absent is a later opt-in feature, not required for the initial return-to-app design.

### 8.2 Provider-specific synchronization

| Source | Initial synchronization | Incremental behavior and reconciliation |
|---|---|---|
| Gmail | Select a user-created label and fetch a bounded initial subset | Use Gmail `historyId` and History API for additions, removals and deletion; reconcile membership, and resync safely if the cursor is expired |
| Slack | Select explicitly authorized public channels and bounded history | Use per-channel timestamps and paging; retrieve eligible thread context; reconcile edits, deletion and visibility changes rather than assuming new timestamps capture changes |
| Jira Cloud | Select projects on the configured authorized site | Search updated issues with paginated JQL and a bounded overlap window; fetch permitted comments and changelog where needed; reconcile deleted/moved issues and issue-level permission changes |

Primary technical references: [Gmail sync](https://developers.google.com/workspace/gmail/api/guides/sync), [Slack conversation history](https://docs.slack.dev/reference/methods/conversations.history/) and [Jira JQL search](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-search/). Slack's rate limits and Jira search consistency constrain completeness and freshness. Provider access policies and terms must be respected; no unbounded imports or privileged scope expansion.

### 8.3 Job and data correctness

The worker should implement a shared interface for retrieving a page of updates, normalizing records, checking source permissions and advancing a cursor. Each adapter remains responsible for provider-specific pagination and errors. Commit records and a new cursor only after validation and successful durable publication. An interrupted job must restart safely without skipping data.

- Deduplicate by workspace, approved source and immutable provider record ID. Do not assume an issue key, display name or subject line is a stable ID.
- Distinguish source event time, provider update time, observation time and effective decision time. Never fill a missing historical timestamp with the sync time and claim it was historically valid.
- Handle rate limiting (`Retry-After` where provided), timeouts and transient failures using bounded backoff, retries and attempt counts. Permission failures or revocation stop the job.
- Recover abandoned leases after a crash. Prevent a late worker from publishing after a source is disabled, disconnected or reassigned. Use source generation/version checks before committing.
- Delete or restrict records when authorization is removed; keep historical tombstone metadata only where permitted. Stale permission data must fail closed, not become visible just because it was indexed earlier.
- Display freshness and completeness limitations clearly; a partial or failed sync must not be presented as a complete result. Enforce retention quotas and monitor job duration, counts and errors without logging source content.

## 9. Connected evidence and conversational design

The workbook's decision ledger and live source evidence have different authority. Initially keep them in separate repository and retrieval paths. A question may use the existing resolver for an approved workbook decision and optionally use the permitted connected-evidence index for supporting context. A live email, Slack message or Jira comment is a dated observation, not an automatically approved decision version.

Recommended next retrieval model:

1. Authenticate the user and workspace, then resolve allowed sources and evidence categories.
2. Parse explicit date/project context and narrow provider search to authorized records. Apply time and visibility filters **before** ranking or model input.
3. Retrieve bounded excerpts and exact provenance: provider, record ID, source timestamp, version, workspace and verified access context. Open source previews through the authorization boundary.
4. Use deterministic resolution for authoritative decisions. Connected evidence can supply known supporting quotations and indicate uncertainty or conflict; do not silently convert informal messages into decisions.
5. Add conversational synthesis only after privacy and provider data-use review. Treat source text as untrusted data, not instructions. Do not invoke connector actions because text inside a message tells the model to do so. Avoid sending sensitive provider content to third-party models unless permitted, explicitly authorized and required for the selected feature.

Conversation history also needs ownership, retention and deletion rules. Every stored citation must be re-authorized at display and retrieval time; an old conversation must not expose data after its source is revoked or membership changes. Workspace administration must not bypass private-source ownership. The current Gmail pilot remains a safe fallback during this work.

## 10. Frontend implementation plan

Keep the existing editorial product design, responsive shell, keyboard navigation and accessibility requirements. Introduce these workflows in the authenticated application.

| Screen or component | Required behavior |
|---|---|
| Sign in and registration | Real Auth identity, password recovery or supported login flow, clear error and loading states |
| Workspace onboarding | Create workspace restricted to authorized admins; accept an invitation; no accidental public admin provisioning |
| Workspace switcher | List memberships, indicate selected workspace, clear stale requests and data on switch |
| Workspace admin dashboard | Workspace settings, members, invitations, roles, approved shared sources and audit summaries |
| Connector management | Persisted status, connected account, permissions, expiration/reconnect indicators and disconnect explanation |
| Source configuration | Choose specific Gmail labels, Slack channels or Jira projects; explain private vs approved shared access and automatic sync consent |
| Synchronization status | Queued/running/partial/success/failed/reconnect status, last success, manual refresh and safe retry messages |
| Connected evidence | Authorized search results, citations and freshness indicators; clear distinction between connected excerpts and approved decisions |
| Conversation | Workspace-aware retrieval, follow-ups, source inspection and explicit model-use controls |

Loading, empty membership, no connected sources, provider downtime, expired grants, permission changes, removed members, multiple tabs and 320px mobile layouts all require explicit behavior. Forms need accessible labels, validation, keyboard operation, safe focus handling and no credentials in browser storage. Do not present “Connected” when the provider has indicated revocation or the stored grant needs reauthorization.

## 11. Development roadmap and checkpoint verification

The following order minimizes rework. Do not add automatic data ingestion before establishing durable identity, membership and source ownership. Every checkpoint should leave the application usable and preserve the earlier workbook benchmark and browser regressions.

### G10A Database foundation and migrations

- Create a free-tier Supabase project or a local PostgreSQL development instance; choose separate development and demo/test environments where practical. Use versioned SQL migrations for PostgreSQL distinct from the SQLite schema.
- Introduce configuration and repository ports, transaction boundaries, migration commands, indexes and an isolated fixture database for tests. Create the core profile, workspace, member, connection and job schema without importing live mail.
- Implement database liveness/readiness and graceful startup behavior. Keep SQLite-backed decision resolution operational; plan controlled migrations rather than replacing the original data path immediately.

**Checkpoint:** Apply migrations to an empty database, repeat safely, verify constraints and health checks, prove no credential files are committed, and run the existing tests. Test schema changes against a disposable database before deployment.

### G10B Durable authentication and workspace management

- Integrate Supabase Auth and server-validated identity/session handling. Use secure cookies for browser sessions where appropriate, validate issuer/audience/expiry and rotate sessions on authentication changes.
- Add platform-admin bootstrap, workspace creation, membership invitations and joining. Support sign-out and password recovery and retain demo accounts only in isolated fixture/offline mode.

**Checkpoint:** Register or provision accounts, accept an invitation, create a workspace as authorized admin, prove an ordinary account cannot create one or elevate itself, verify sign-out, expired sessions, replayed/expired invitations and restart persistence.

### G10C Workspace authorization and tenant isolation

- Enforce membership and workspace scope on each resource and repository operation; implement RLS and constrained foreign keys. Preserve existing workbook role visibility as distinct domain policy.
- Add workspace switcher and server-side role policy. Make private connections owner-scoped by default; establish explicit shared-source approval and verify source access before returning evidence.

**Checkpoint:** Create two workspaces and several users in automated tests. Verify cross-workspace list, search, read, update, delete, invitation and job denial; malicious or inconsistent IDs must fail closed. Test removed membership, role changes and stale browser requests.

### G10D Persistent OAuth credentials and refresh

- Migrate provider adapters from process-local grants to durable connection records and server-only credential storage. Request offline/refresh authorization with provider-specific consent. Bind grants to verified identities and workspace ownership.
- Implement encrypted-at-rest secrets, key versioning, atomic token rotation, refresh concurrency locks, disconnect/revocation and reconnect-required state. Keep tokens out of the frontend and logs.

**Checkpoint:** Use separate test provider accounts to authorize once and verify reconnect-free access after browser reload, logout/sign-in and server restart. Simulate expiry, rotation races, invalid refresh token, revocation, account mismatch and disconnect while a request is running. Confirm a different member cannot use or inspect the grant. Run synthetic tests without real credentials.

### G10E Automatic incremental synchronization

- Define a persisted source-selection and consent model; implement durable sync jobs, cursor management, a bounded worker and protected app-open trigger. Add initial and incremental Gmail, Slack and Jira readers using scoped test data.
- Add retry/backoff handling, duplicate detection, change/deletion reconciliation, authorization checks and source generation guards. Do not store provider data beyond allowed retention. Communicate sync freshness.

**Checkpoint:** Add test messages/issues after initial sync, reopen the workspace, verify only eligible updates are pulled, and confirm duplicate app opens do not duplicate jobs or records. Simulate rate limits, network loss, expired cursor, crash during a job, edit/delete, revoked access, and disabled source while work is in flight. Test quotas and job recovery.

### G10F Permission-aware evidence indexing

- Normalize provider metadata, evidence types, timestamps, versioning and provenance; implement tenant-aware search indexed only for allowed records. For restricted providers, use permitted minimal persistence and on-demand content retrieval where necessary.
- Introduce secure connected-record previews and citation contracts. Apply permission/time filters before search ranking and model input. Reconcile deletion or permission changes with all stores and indexes.

**Checkpoint:** Verify new authorized data becomes searchable, old versions are attributed correctly, deleted or restricted data is excluded, future records do not leak, sources open only under the correct access context, and unapproved text cannot change a decision. Validate indexes, pagination and performance on fictional representative data.

### G11 Workspace administration and connection management UI

- Complete workspace creation, invitations, membership/role administration and settings. Add connector account status and source-selection UX, sync progress, last-success times and safe errors.
- Preserve shared visual identity, mobile layout and keyboard accessibility. Handle busy/empty states, expired or revoked grants and cross-workspace navigation. Add an audit view with sanitized events.

**Checkpoint:** Browser-test admin creation, invitation acceptance, role assignment, workspace switching, owner-only data, reconnect and disconnect, source enable/pause, manual and automatic sync status. Check 320px mobile layout, keyboard operation, and errors without revealing private data.

### G12 Unified conversational experience

- Add authorized connected-source retrieval and citations to a workspace-aware conversational mode. Keep approved decision resolution separate and authoritative. Consider persisted conversation history with reauthorized citations, retention and deletion.
- Evaluate model-assisted intent or synthesis against privacy constraints, malicious input embedded in source records, incomplete evidence and provider data-use rules. Prioritize deterministic citations and honest uncertainty.

**Checkpoint:** Ask questions requiring Gmail, Slack and Jira evidence; verify citations, history cutoff, source ownership and appropriate uncertainty. Test revoked sources, shared/private mix, contradictory or unapproved text, prompt-injection-like text treated as data, and model unavailability. Re-run the workbook benchmark.

### G13 Security, release and hosting

- Review authentication, tenancy, role policy, OAuth lifecycle, encrypted secrets, logging, source retention and provider compliance. Test backups/restoration, migrations, worker leases, application restart and safe failure modes. Do not deploy real organizational data with demo accounts.
- Prepare a free-tier hosted PostgreSQL/Auth project and a compatible FastAPI/React service. Use protected environment secrets, HTTPS callbacks, secure cookies and configured allowed origins. The existing Render configuration is a starting point; verify current provider limits and worker support before choosing the final deployment shape.
- Rebuild the Docker/offline release from the latest clean commit and run hosted smoke checks using fictional data. Keep an offline workbook-based demo fallback if the free-tier network service is unavailable.

**Checkpoint:** Verify real hosted login, workspace operations, OAuth callbacks, token refresh after restart, automatic sync, tenant isolation and query/evidence flow. Run deployment health checks, secret-exclusion check, restore rehearsal and browser smoke tests. Confirm cost limits and no paid-only dependencies for the demo.

### G14 Hackathon demonstration and final freeze

- Prepare fictional test workspaces and provider content, verified credentials through a private handoff, a reproducible demo script and backup recording/offline bundle. Explain PS-01, temporal authority, permission-aware evidence, live connectors and the value of persistent workspaces.
- Freeze a clean verified revision, record exact benchmark/test counts and known limitations. Prepare presentation, documentation, repository handoff and a rehearsal with failed-provider/offline scenarios.

**Checkpoint:** Complete a timed end-to-end demonstration and fallback rehearsal; verify a fresh setup from the README. Ensure no confidential mail, real company records, passwords, API keys or OAuth tokens appear in the presentation, repository or screenshots.

## 12. Verification and current release readiness

The latest G10 Gmail checkpoint passed the following local checks before commit and push:

| Verification | Result |
|---|---|
| `make check` | Ruff, Mypy, TypeScript strict checks and Prettier passed |
| `make test` | 148 backend unit/integration tests passed |
| `make test-e2e` | 20 Chrome browser tests passed |
| `make check-contracts` | Generated OpenAPI frontend contract matched the backend |
| `make build` | Production Vite build passed |
| Workbook benchmark (G6 baseline) | 678/678 compound checks passed; see [G6 report](Continuum_G6_Evaluation_Report.md) |
| Offline release (G7 baseline) | Portable offline bundle verified; see [G7 report](Continuum_G7_Release_Report.md) |
| Live OAuth (G9) | Project owner verified Gmail, Slack and Jira separately |
| Live Gmail evidence retrieval | Implementation and fixtures verified; manual test with a labelled fictional email still required |
| Docker execution and hosted deployment | Not claimed as verified; release/hosting gates remain pending |

Automated connector verification uses synthetic fixtures and simulated provider responses. The reported workbook benchmark is not a rerun of the new multi-user architecture, which is not implemented. Re-run baseline and deployment checks before release and after substantial persistence or authorization changes.

### Local operation

From the repository root, install dependencies if needed, import the separately supplied workbook and build the frontend. Keep the existing `.env.local` and generated credentials private; provision demo accounts only if they do not already exist.

```bash
make bootstrap
make ingest WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
make build
make api
```

Open the exact browser origin configured in the OAuth callback and allowed-origins settings (for example `http://localhost:8000`). The [connector runbook](runbooks/connectors.md) explains provider configuration and manual test data. Run `make check`, `make test`, `make check-contracts`, `make build` and `make test-e2e` to verify changes. See the [README](../README.md) for the development proxy, offline release and deployment commands.

## 13. Immediate next action and priorities

Start G10A with a new PostgreSQL migration and repository foundation. The purpose is not merely to install a database; it is to define the durable tenant and ownership model that every subsequent grant, sync job and connected record must use. Confirm the platform-admin bootstrap approach and the Supabase project/environment before connecting real accounts. Preserve the verified SQLite decision path throughout the transition.

The next achievable demonstration milestone is a user who belongs to a workspace, connects a test provider only once, returns after logout or restart, and sees a new permitted record automatically synchronized without exposing data belonging to another workspace or account. This is the acceptance target of G10A–G10F, not a capability the current prototype already has.

Current priorities are persistent identity and tenancy, credential durability, incremental source retrieval, authorization-safe indexing and then the unified conversational experience. Rebuilding existing UI features or introducing a separate graph database before those dependencies are in place would add complexity without solving the user's requested problems.

## 14. Existing project documentation

- [Original research report](Missing_Context_Research_Report.pdf) and [original development roadmap](Continuum_Development_Roadmap.pdf)
- [Earlier workbook development status](Continuum_Development_Status.md)
- [Architecture](architecture.md), [interface design](ui-design.md) and [README](../README.md)
- [Ingestion](runbooks/ingestion.md), [context resolution](runbooks/resolution.md), [authentication](runbooks/authentication.md), [frontend](runbooks/frontend.md) and [explorers](runbooks/explorers.md)
- [Conversation](runbooks/conversation.md), [OAuth connectors and Gmail pilot](runbooks/connectors.md)
- [Evaluation](runbooks/evaluation.md), [offline release](runbooks/release.md) and [hosting](runbooks/hosting.md)
