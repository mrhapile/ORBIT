# Continuum — Development progress and remaining roadmap

- **Project:** INNOVEDAM 2026 · PS-01 — The Missing Context
- **Status:** G0–G6 complete; G7 offline release verified; G8 hosting prepared but not deployed
- **Last updated:** 28 November 2026
- **Repository revision reviewed:** `f98888f` — G8: Prepare secure free-tier Render deployment
- **Current checkpoint:** G8 preparation complete; hosted service and smoke verification pending

This document explains the product, what we have implemented, how it works, what we have tested, and what the team still needs to build. It is a practical handoff for anyone joining the project.

## 1. What Continuum is

An organization can have thousands of documents, emails, meeting records and tasks, yet an employee may still struggle to answer a simple question:

> What is the currently approved decision, why did it change, and can I trust the information I am seeing?

A newer message may contain an informal suggestion. An older document may contain a previously valid decision. A confidential revision may be inaccessible to some employees. The correct answer depends on the decision's authority, its date and the employee's permissions.

Continuum is an organizational memory and decision intelligence system. Its purpose is to:

- Connect records from different sources using stable identifiers and relationships.
- Preserve approved decisions, earlier versions and reasons for changes.
- Resolve the applicable decision at a particular point in time.
- Distinguish approved information from drafts, alternatives and outdated references.
- Enforce information visibility and avoid exposing restricted knowledge.
- Give employees an understandable answer with the evidence behind it.

Our original research recommended a knowledge graph, a temporal decision ledger, a context resolution engine, permission-aware retrieval and an employee-facing Organizational Time Machine. These remain the architecture of the product.

We are building the PS-01 hackathon prototype around the actual released participant workbook. We are not implementing the later enterprise governance specification as a separate set of requirements.

### A real example from the dataset

Atlas checkout originally approved its release window as Friday at 18:00. A later approved revision changed it to Tuesday at 10:00 because the customer acceptance criteria changed. A separate suggestion of Friday at 20:00 remained unapproved.

Continuum resolves the approved value according to the employee's requested date:

| Requested time (IST) | Expected result | Evidence |
|---|---|---|
| 4 Aug 2026, 12:00 | No approved decision yet | No approved record |
| 6 Aug 2026, 12:00 | Friday 18:00 | D002 |
| 8 Aug 2026, 08:59:59 | Friday 18:00 | D002 |
| 8 Aug 2026, 09:00 | Tuesday 10:00 | D003, D002 |
| 8 Aug 2026, 11:00 or later | Tuesday 10:00 | D003, D002, N001 |

D003 becomes available at 09:00. N001 is timestamped 11:00, so it cannot be cited in an answer requested at 10:00. D004 and later messages discussing the alternative do not change the approved answer.

This behavior is already implemented and tested.

## 2. Development checkpoint status

| Checkpoint | Scope | State | Commit |
|---|---|---|---|
| G0 | Codebase foundation | Complete | `679c2a2` |
| G1 | Data connectors, ingestion, ledger and graph data | Complete | `43e4118` |
| G2 | Context Resolution Engine | Complete | `1796ace` |
| G3 | Authentication, permissions and API | Complete | `239dca1` |
| G4 | Employee frontend and API integration | Complete | `e0c8348` |
| G5 | Dedicated timeline, Decision Explorer, graph interface and UX refinement | Complete | `234122c` |
| G6 | Final benchmark and evaluation report | Complete | `4c4e7f9` |
| G7 | Release packaging, performance and offline verification | Offline release verified; Docker/manual rehearsal gate pending | `7594772` |
| G8 | Free-tier deployment and release smoke tests | Configuration and local hosted restore verified; live service pending | G8 preparation commit |
| G9 | Final freeze, submission and jury rehearsal | Pending | — |

G0–G6 are implemented and locally verified. G7's portable offline release is verified; Docker execution and manual offline rehearsal remain unverified. G8 configuration and local hosted-snapshot restoration are prepared, but no provider service has been created, no participant snapshot or credentials have been uploaded, and no live hosted smoke test has run. G9 final freeze and jury rehearsal remain future work.

Two additional commits are present on `main`:

| Commit | Change |
|---|---|
| `bda5174` | Added the multi-stage Dockerfile, Docker exclusions and local container instructions |
| `689de1d` | Expanded the declared Python compatibility range, added a second Python version to CI and changed the container runtime tag |

Those code and configuration changes were inspected for this handoff. Their Docker build and updated CI matrix outcomes have not been verified in this documentation task.

### What someone can use right now

An employee can start Continuum locally, sign in, choose an accessible project and date, ask a supported decision question, view the approved value and reason, compare it with the earlier value, inspect unapproved alternatives and open authorized source records.

A developer can also import the workbook, use the resolver from the terminal, inspect the API, reproduce the benchmark tests and run browser integration tests.

## 3. The actual organizational dataset

The official participant file is `PS01_Missing_Context.xlsx`. It is synthetic and contains fictional records. The original workbook is supplied separately and is not committed.

### 3.1 Workbook sheets

| Sheet | Data rows | Purpose |
|---|---:|---|
| Readme | 14 total rows | Dataset purpose, time convention and row counts |
| People | 30 | Employee identities, teams and roles |
| Projects | 20 | The projects in the fictional organization |
| Documents | 100 | Approved, draft, reference and unapproved records |
| Messages | 500 | Chat, email and ticket comments |
| Tasks | 50 | Work items linked to decisions |
| Meetings | 20 | Review confirmations and rationale |
| Practice_Queries | 14 | Released benchmark questions |
| Access_Rules | 3 | Role-to-visibility mapping |

The six organizational entity sheets contain 720 records in total. Of these, 670 are evidence records (documents, messages, tasks and meetings). Practice questions and access-rule rows are separate from that count.

### 3.2 Exact source schema

| Sheet | Columns |
|---|---|
| People | person_id, name, team, role |
| Projects | project_id, project |
| Documents | doc_id, project_id, title, status, timestamp, author_id, visibility, supersedes_doc, body |
| Messages | message_id, project_id, timestamp, author_id, channel, visibility, body |
| Tasks | task_id, project_id, owner_id, title, status, due_date, source_doc, visibility |
| Meetings | meeting_id, project_id, timestamp, chair_id, visibility, transcript_excerpt |
| Practice_Queries | query_id, project_id, viewer_role, question, as_of |
| Access_Rules | viewer_role, allowed_visibility |

Every project contains five documents, 25 messages, one meeting and two or three tasks.

The five documents include an initial draft, two approved decision versions, an unapproved working note and a reference handover guide. This gives us explicit examples of valid decisions, supersession, outdated information and alternatives.

### 3.3 Verified import results

| Derived information | Count |
|---|---:|
| Organizational entities | 720 |
| Approved decision versions | 40 |
| Supersession links | 20 |
| Task-to-document links | 50 |
| Total graph edges | 1,482 |
| Internal evidence records | 536 |
| Restricted evidence records | 134 |

The four restricted projects in the released workbook are Ember mobile (P005), Juniper search (P010), Orion scheduler (P015) and Tidal releases (P020).

The ten decision topics support the released questions:

- Release window
- Retention period
- Review requirement
- Retry limit
- Support coverage
- Pilot size
- Approval owner
- Export format
- Rollout region
- Fallback policy

These topics recur across projects, so the project must be resolved in addition to the topic.

### 3.4 Source assumptions

- Workbook timestamps are local Indian Standard Time (IST, Asia/Kolkata). The importer stores normalized UTC seconds and preserves source strings.
- Because the dataset has no separate effective date, the timestamp of an approved decision is treated as its effective time.
- Task due dates are dates, not timestamps for when the task was created or its status changed. Tasks are imported, but are intentionally omitted from as-of source previews and graph views.
- The workbook has no historical permission-change ledger or enterprise identity provider. We use its role-to-visibility rule table as the authorized policy.
- Approved document text follows known synthetic templates. Unrecognized approved text blocks the snapshot import instead of silently losing authoritative information.

## 4. Architecture in simple terms

Continuum is a modular monolith. It has independent modules but runs as one small application for the hackathon. This keeps deployment and debugging manageable.

```text
Participant Excel workbook
          |
          v
Excel connector --> Validation --> Decision versions and relationships
          |
          v
Read-only SQLite snapshot
          |
          v
FastAPI backend
  |-- Session and role checks
  |-- Context Resolution Engine
  |-- Authorized history, source and graph reads
          |
          v
React / TypeScript employee workspace
  |-- Sign in
  |-- Ask Continuum
  |-- Decision answer and evidence drawer
```

### Why the architecture is separated into layers

| Layer | Plain-language responsibility |
|---|---|
| Domain | The business rules, such as which decision is valid at a date |
| Application | Coordinates the steps needed to answer a request |
| Adapters | Read Excel or SQLite and translate source records into the application |
| HTTP | Validates requests, checks identity and exposes the API |
| Frontend | Presents the answer and evidence to the employee |

The direction of dependencies is deliberate: the decision-selection logic does not depend on Excel, React or HTTP. New connectors and future retrieval improvements can reuse it.

### Main technology choices

| Area | Technology | Reason |
|---|---|---|
| Backend | Python / FastAPI | Typed API and simple service implementation |
| Workbook processing | openpyxl | Read the actual XLSX source |
| Storage | SQLite | Small, portable, read-only snapshot |
| Frontend | React / TypeScript / Vite | Typed and interactive employee workspace |
| Graph storage | SQLite entity and edge tables | No separate graph server needed for this dataset |
| Frontend contracts | OpenAPI / openapi-typescript | Generate types from the actual server contract |
| Backend tests | Pytest / HTTPX | Unit, integration and API verification |
| Browser tests | Playwright | Real browser workflows |
| Code quality | Ruff, Mypy, TypeScript strict mode, Prettier | Consistent code and static checks |
| CI | GitHub Actions | Automated checks on repository changes |

The local development default is Python 3.14.5, and Node.js is pinned to 24.11.0. The project declares Python compatibility from 3.12 up to (but excluding) 3.16. CI is configured for Python 3.14.5 and 3.15.2. The Dockerfile pins Python 3.14.5-slim. Docker execution and the latest remote CI result are not claimed as verified here. Python and npm dependencies have lockfiles for local setup.

No paid inference service, external vector database or separate graph database is required for the current system. The current resolver is deterministic; it does not use an LLM, embeddings or full Hybrid GraphRAG yet.

## 5. What we built in each completed checkpoint

### G0 — Application foundation

G0 created the repository layout and established the separation between backend, frontend, ingestion, tests, evaluation and deployment.

We implemented:

- A FastAPI application and React/TypeScript application shell.
- Public liveness and readiness health endpoints.
- An application composition root that connects modules together.
- Same-origin packaging: FastAPI can serve the built frontend and API together.
- A Vite development proxy for local frontend development.
- Python/npm lockfiles, environment templates, ignored directories and build commands.
- GitHub Actions CI, static checks and initial integration tests.
- The first architectural decision record describing the modular monolith.

**Why it matters:** Every subsequent feature can be developed and tested in a consistent, understandable structure.

G0 passed its two initial backend integration tests and the frontend production build.

### G1 — Data ingestion and organizational knowledge infrastructure

G1 turns the Excel file into a trustworthy, portable data snapshot.

#### Connectors

We created a common connector interface. Every connector is responsible for reading a source and returning records in the same agreed format.

The Excel connector is the only implemented connector today. Documents, messages, tasks and meetings in Excel simulate information from common enterprise applications. Slack, Teams, Jira, Google Drive, SharePoint and meeting-platform connectors remain future integrations.

This means adding a live source later should not require rewriting the decision resolver.

#### Import and validation

The importer:

1. Reads the workbook and calculates its SHA-256 fingerprint.
2. Confirms all required sheets and expected headers exist.
3. Validates required values, IDs, dates, source counts and visibility labels.
4. Validates project, author, owner, chair and document references.
5. Extracts approved decision records and their predecessor links.
6. Creates entity and relationship records with source worksheet/row provenance.
7. Builds a temporary SQLite database and checks its integrity.
8. Publishes the snapshot only after all checks pass.

If an import fails, the previous valid database stays available. The runtime reads snapshots without modifying them. Importing the same workbook twice produced identical logical database contents.

Reordered headers are supported. Missing, duplicate or unknown headers, corrupt files, invalid timestamps, broken links, unsupported approval formats and formula cells are rejected. Input limits include a 10 MiB workbook, 50 MiB expanded size, 10,000 source rows per sheet and 64 columns.

#### Temporal Decision Ledger

The ledger stores the approved version of a decision, its value, effective time, rationale and predecessor. The `supersedes_doc` field provides an explicit link between old and revised decisions.

#### Knowledge Graph

Relationships are already stored in SQLite. Examples include:

| Relationship | Meaning |
|---|---|
| BELONGS_TO_PROJECT | A record is part of a project |
| AUTHORED_BY | An employee authored a document or message |
| OWNED_BY | An employee owns a task |
| CHAIRED_BY | An employee chaired a meeting |
| SUPERSEDES | A newer approved decision replaces an earlier one |
| REFERENCES | One record points to another |
| CONFIRMS | A meeting corroborates an approved document |

Structured joins are distinguished from text-derived links and inferred confirmations. G5 uses the graph data and G3 graph API in the interactive explorer.

**G1 verification:** 27 automated tests passed; all source counts, relationship counts, visibility labels and repeat imports were checked against the actual workbook.

### G2 — Context Resolution Engine

G2 is the intelligence layer that decides what is authoritative.

When an employee asks a question, the resolver:

1. Validates the question and exact as-of time.
2. Finds the selected or mentioned accessible project.
3. Recognizes a supported decision topic using reviewed natural-language aliases.
4. Finds approved decision versions valid at or before the requested instant.
5. Removes earlier versions that are superseded by an eligible approved revision.
6. Identifies the applicable approved version or reports ambiguity.
7. Recovers rationale, an accessible predecessor and eligible meeting confirmations.
8. Returns a structured answer with source citations.

A newer draft or unapproved suggestion cannot override an approved decision. A meeting dated after the query instant cannot be cited. If two independent approved heads remain unresolved, the system reports ambiguity.

The resolver distinguishes the business reason (why a decision changed) from the selection reason (why the evidence makes that decision authoritative).

It also handles:

- Different supported wording and project/topic clarification.
- Dates before approval and exact revision-time boundaries.
- Missing rationale and partial answers.
- Later irrelevant or unapproved records.
- Hidden approved successors, without presenting stale visible predecessors as current.
- Hidden predecessors, without showing their values or rationale.
- Invalid or timezone-ambiguous inputs.
- Stable results across snapshot replacement during a request.

#### Answer states

| State | What it means |
|---|---|
| answered | An approved value and supporting rationale were established |
| partial | The approved value is known but the rationale is unavailable |
| ambiguous | Multiple approved candidates remain unresolved |
| insufficient_evidence | No applicable approved answer was established |
| needs_clarification | The project or topic needs clarification |
| unavailable | Knowledge cannot be safely provided |

The G2 resolver works without external AI. We have intentionally kept the decision itself controlled by verified source data and explicit business rules. An optional semantic retrieval or language model layer can later support broader wording and presentation, provided it cannot override the resolved facts.

**G2 verification:** 60 automated tests, 14/14 official practice cases, and 144/144 independent historical/access checks passed. The 144-case sweep covers all 20 projects.

### G3 — Authentication, authorization and secure API

G3 makes the resolver available through authenticated API endpoints.

#### How identity and access work

Authentication establishes the employee's identity. Authorization determines which records that identity may access.

The browser submits a username and password. The server verifies the credentials, assigns the role, creates a signed session and sends an HttpOnly cookie. The browser never submits a viewer role as its own access decision.

| Account | Role | Allowed evidence |
|---|---|---|
| staff | Staff | Internal |
| manager | Manager | Internal and Restricted |
| external | External | None |

The three role rules come from the participant workbook. Staff can discover the 16 Internal projects when their evidence is available at the requested time. Manager can discover all 20. External has no accessible project evidence.

Passwords are salted and hashed. Sessions are random, signed, expire after one hour by default and are revoked on logout or successful account switching.

#### Implemented API endpoints

All paths have prefix `/api/v1`.

| Method | Route | Purpose |
|---|---|---|
| GET | /live | Is the server running? |
| GET | /ready | Is a valid snapshot available? |
| POST | /session | Sign in |
| GET | /session | Check the authenticated identity |
| DELETE | /session | Sign out and revoke the session |
| GET | /projects | List authorized projects at the selected time |
| POST | /query | Resolve the decision question |
| GET | /history | Read authorized historical versions |
| GET | /sources/{source_id} | Read an authorized evidence preview |
| GET | /graph/{project_id} | Return authorized graph nodes and relationships |

The knowledge routes verify identity, scope and the requested historical instant. Direct requests for unavailable records receive a generic response whether the record is missing, restricted, belongs to another project or is dated in the future.

The source preview conservatively suppresses excerpts and explicit references when they cannot be safely disclosed. Graph edges are returned only when their evidence and both endpoints are visible.

#### Operational safeguards

- Secure, HttpOnly, SameSite Strict session cookies (Secure is enabled for hosted HTTPS; local development uses loopback HTTP).
- Exact origin checks on session mutations and query requests.
- Rate limits, password verification limits and concurrent read limits.
- Request body limit of 16 KiB, history pages up to 50 records, graph limits of 200 nodes and 500 edges, preview excerpts up to 2,000 characters.
- No-store API responses and request IDs.
- Generic errors that do not echo sensitive submitted values.
- Logs with static route labels, status and duration, rather than raw URLs, questions, source IDs, passwords or cookies.

The demo uses memory-backed sessions in a single server process. Restarting or redeploying the server revokes sessions. This is suitable for the hackathon, but a real multi-instance enterprise deployment will need shared session management, identity-provider integration and stronger lifecycle controls.

**G3 verification:** 80 automated tests, 14 practice cases, 144 historical/access cases and 260 authenticated API checks passed. The 260-case matrix covers every role, every project and each authorized knowledge surface, plus sign-in, project discovery and the practice questions.

### G4 — Employee-facing frontend and API integration

G4 converted the backend into a usable web application.

#### Current screens

**Sign-in:** employees enter their own credentials. The server assigns the role. Failed sign-ins display a generic error.

**Ask Continuum workspace:** shows the current identity, permission-scoped projects, project selection, an IST date/time selector and a question field. Employees can choose a project or allow the system to infer it from their question.

**Answer panel:** presents the approved value, the change rationale, previous value, authority explanation, effective time, recorded author, unapproved alternatives and clickable evidence citations.

**Source preview:** opens a dedicated side panel on desktop, a dialog on tablet and a bottom sheet on mobile. It shows source ID, record type/status, date, author and an authorized excerpt. Source text is rendered literally.

#### User experience and frontend safety

- Project, date and question changes clear obsolete answers and previews.
- Outstanding requests are cancelled when the context changes.
- A delayed response cannot overwrite a newly selected date.
- Closing a loading preview prevents its late response from reopening it.
- Logout and session expiry remove account-specific UI.
- Cross-tab logout revalidates identity and clears prior results.
- A preview from a different snapshot is rejected until the employee asks again.
- Inconsistent response shapes are rejected instead of being rendered.
- Keyboard users can close source previews with Escape; focus returns to the citation.
- Mobile views were tested at 375 px and 320 px widths.
- Reduced-motion settings are respected.

#### Design choices

| Item | Choice |
|---|---|
| Body and headings | Source Sans 3 |
| IDs and technical metadata | IBM Plex Mono |
| Primary green | #12615A |
| Canvas | #F6F8F7 |
| Surface | #FFFFFF |
| Main text | #162C38 |
| Secondary text | #475569 |
| Border | #CBD5D1 |
| Approved | #166534 |
| Warning | #854D0E |
| Error | #991B1B |
| Keyboard focus | #1D4ED8 |
| Icons | Lucide |

Fonts and their licenses are bundled locally. The design uses a light editorial enterprise workspace with a project rail, main answer column and evidence panel. The login screen uses a darker teal brand area.

Backend OpenAPI types are generated into the frontend. The client validates responses, sends same-origin requests and requests no caching. The generated schema has a drift check in CI.

**G4 verification:** 9/9 browser tests passed against an independent synthetic fixture, and 3/3 core browser workflows passed against the real participant workbook. The local Vite development proxy and packaged application passed session, query and logout smoke tests. All earlier backend and dataset tests remained green.

## 6. Current codebase map

```text
Continuum/
├── apps/
│   ├── api/continuum/
│   │   ├── domain/          # Decision, time, identity and record rules
│   │   ├── application/     # Ingestion, resolution, sessions, authorized views
│   │   ├── adapters/
│   │   │   ├── connectors/  # Excel connector and registry
│   │   │   └── persistence/ # SQLite snapshots and knowledge reads
│   │   ├── http/            # Health, session and knowledge API
│   │   ├── bootstrap.py     # Connect services and create app
│   │   └── config.py        # Runtime configuration
│   └── web/
│       ├── public/licenses/  # Bundled font/package notices
│       └── src/
│           ├── app/         # Session-aware application shell
│           ├── api/         # Typed client and generated OpenAPI schema
│           ├── features/
│           │   ├── auth/    # Sign-in
│           │   ├── ask/     # Employee workspace and answers
│           │   ├── evidence/# Source preview
│           │   ├── decisions/ # G5 decision catalog
│           │   ├── timeline/  # G5 chronological version explorer
│           │   ├── workspace/ # Shared context, navigation and request lifecycle
│           │   └── graph/     # G5 relationship map
│           └── ui/          # Branding, design tokens, feedback, time
├── db/migrations/           # SQLite schema
├── data/raw/                # Ignored source and local demo files
├── data/snapshots/          # Ignored generated SQLite database
├── tools/                   # Import, local resolution, provisioning, codegen
├── tests/                   # Unit, integration and browser tests
├── eval/                    # Released participant benchmark harnesses
├── deploy/                  # Logging config and future hosting definitions
├── docs/                    # Roadmap, research, ADRs and runbooks
├── .github/workflows/       # CI
├── Makefile                 # Development commands
├── Dockerfile               # Initial multi-stage container definition
├── .dockerignore            # Excludes local data and credentials
├── pyproject.toml           # Python project settings
├── requirements.lock       # Locked Python dependencies
├── package.json             # npm workspace scripts
└── package-lock.json        # Locked frontend dependencies
```

### Important files

| File | Purpose |
|---|---|
| `apps/api/continuum/adapters/connectors/excel.py` | Reads and validates Excel structure |
| `apps/api/continuum/application/ingestion.py` | Validates joins and derives ledger/graph |
| `apps/api/continuum/adapters/persistence/snapshot.py` | Atomic snapshot creation and inspection |
| `apps/api/continuum/domain/decisions.py` | Extracts decision records and meeting context |
| `apps/api/continuum/domain/resolution.py` | Selects the valid approved version |
| `apps/api/continuum/application/resolution.py` | Orchestrates the context answer |
| `apps/api/continuum/application/sessions.py` | Server-side session lifecycle |
| `apps/api/continuum/application/knowledge.py` | Authorized history/source/graph views |
| `apps/web/src/app/App.tsx` | Browser session state and application flow |
| `apps/web/src/features/ask/Workspace.tsx` | Query context, request handling and results |
| `apps/web/src/features/evidence/EvidencePanel.tsx` | Source preview |
| `apps/web/src/api/client.ts` | Typed and validated API requests |
| `apps/web/src/api/schema.ts` | Generated backend contract |
| `db/migrations/001_initial.sql` | Snapshot database structure |
| `eval/verify_practice.py` | Official practice cases |
| `eval/verify_history.py` | Historical and access sweep |
| `eval/verify_api.py` | Authenticated API matrix |
| `tests/e2e/workspace.spec.ts` | Browser regression workflows |

## 7. How to run Continuum

All commands below are run from the repository root.

### First-time setup

Ensure Python and Node.js are installed using the pinned versions, then:

```sh
make bootstrap
make ingest WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
make provision-demo
make build
```

If the demo credentials already exist, skip `make provision-demo`. It deliberately refuses to overwrite existing credentials.

The workbook can be in another location. Supply its correct path using the `WORKBOOK` argument.

### Development mode

Run in separate terminals:

```sh
make api
```

```sh
make web
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173).

### Packaged mode

After `make build`, run `make api` and open [http://127.0.0.1:8000](http://127.0.0.1:8000). This serves both the UI and API from one application.

### Initial Docker mode

The repository now contains a Dockerfile that builds the frontend and installs the backend in a runtime image. The image intentionally excludes the local workbook, database and credentials. The README shows how to supply the locally generated environment variables and mount `data/snapshots` read-only.

```sh
docker build -t continuum .
```

The subsequent run command is documented in the [README](../README.md). For a private local demo, prefer binding the host port to loopback (for example, `-p 127.0.0.1:8000:8000`). Check that the non-root container user can read the mounted snapshot. The container build and run must be independently verified at G7 before claiming the Docker release is ready.

### Local credentials

Use the usernames `staff`, `manager` and `external`. Open the local ignored `data/raw/demo-credentials.json` file to find their generated passwords. The `.env.local` file holds the local signing secret and hashed account configuration.

Never commit either file or put the generated passwords into logs, frontend source code or shared documentation.

### Example local resolver command

```sh
.venv/bin/python tools/resolve/main.py \
  "Why did the release window change?" \
  --project P001 --viewer-role Staff --as-of "2026-08-12 09:00:00"
```

This command is for local evaluation. HTTP callers cannot set their own viewer role; the authenticated API determines it from the session.

## 8. Verification completed so far

The most recent fully verified checkpoint (G4, before the two Docker/Python configuration commits) recorded the following results:

| Suite | Passed | What it checks |
|---|---:|---|
| Automated Python tests | 80/80 | Ingestion, temporal resolution, identity and API behavior |
| Official participant practice set | 14/14 | Correct values, reasons, sources and required denials |
| Independent historical/access sweep | 144/144 | All 20 projects, temporal boundaries and role denials |
| Authenticated API matrix | 260/260 | Three roles, every project and API read surfaces |
| Synthetic browser tests | 9/9 | Core UI, sign-in, races, session changes, errors and mobile |
| Official-workbook browser tests | 3/3 | Actual Atlas workflow, role isolation and mobile evidence |
| **Total reported checks across these suites** | **510/510** | Includes overlapping scenarios across test layers |

Ruff, Mypy, TypeScript strict checking, Prettier, OpenAPI drift checking, dependency installation, production build, same-origin packaged smoke and Vite proxy smoke also passed locally.

The 510 count is the sum of the listed suites. It is not 510 unique real-world decisions and it does not establish the result of the 16 unseen jury questions. The jury answer key is not available to participants.

### Reproduce the checks

```sh
make check
make test
make build
make check-contracts
make verify-practice WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
make verify-history WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
make verify-api WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
```

Browser test setup:

```sh
npx playwright install chromium
make test-e2e
```

On a machine with Google Chrome installed, the browser harness also accepts `PLAYWRIGHT_CHANNEL=chrome make test-e2e`. It builds a temporary synthetic workbook and uses test-only credentials. To rerun browser checks against the actual workbook, see the frontend runbook.

CI is configured to install dependencies, check Python and TypeScript, run backend tests, build the frontend, check OpenAPI drift and run browser tests. The updated CI matrix includes Python 3.14.5 and 3.15.2. Its remote results and the new Docker configuration have not been independently verified in this handoff; final hosted CI and release verification remain part of the release checkpoints.

## 9. Delivered checkpoints and remaining G7–G9 gates

### G5 — Dedicated Decision Explorer, Time Machine and Knowledge Graph

**Objective:** Make the organization’s memory easy to explore visually, in addition to asking a question.

G5 connects the backend ledger, graph, history and preview to dedicated employee-facing screens and adds a permission-aware decision catalog endpoint. The shared project and cutoff, history slider, graph map, evidence inspector and relationship list are implemented. Local validation passed: 80 Python tests, 14 practice cases, 144 historical/access checks, 320 authenticated API checks, 12 fixture-backed browser tests and 3 workbook-backed G5 browser tests. These suites overlap and should not be described as distinct independent cases. Full release/device coverage remains for G6–G7. See the [G5 runbook](runbooks/explorers.md).

#### Delivered features

| Feature | What it should do |
|---|---|
| Decision Explorer | Browse accessible decisions by project and topic, inspect approved values, authority, previous versions and evidence |
| Organizational Time Machine | Provide an interactive as-of control and a chronological decision timeline with version selection |
| Timeline detail | Show effective dates, approved versus historical versions, rationale and source IDs |
| Knowledge Graph Explorer | Visualize connected project, evidence and people nodes with explicit relationship labels |
| Graph navigation | Select a visible node or edge to inspect its evidence; support an equivalent accessible relationship list |
| Navigation | Connect Ask, Decisions, Time Machine and Graph through consistent workspace navigation |
| UX refinement | Improve responsive reflow, keyboard navigation, focus, empty states, error handling and device coverage |

The current Ask answer already shows an immediate previous/current comparison. The new timeline should support chronological exploration rather than repeating the existing two-value card.

#### Implementation approach

1. Add typed client functions for the existing history and graph endpoints.
2. Build the shared project and time context across the new views.
3. Implement the Decision Explorer and chronological version list.
4. Add the interactive timeline, including precise IST date handling.
5. Add the graph display and accessible graph relation table. Consider a lightweight graph visualization library only if needed.
6. Reuse the existing evidence preview and enforce the same backend permissions for every node and document.
7. Add clear loading, no-history, no-results, restricted and retry states.
8. Verify the frontend purges state and cancels requests on role, project or time changes.

#### Important edge cases

- Query before the first approved decision.
- Exact transition to a new decision and a later meeting.
- No visible history, restricted head, or multiple independent approved heads.
- Wrong-project, future or restricted graph nodes and edges.
- Historical tasks without availability timestamps. Do not represent them as dated historical facts.
- Graph truncation at API limits, long labels, disconnected nodes and repeated relationships.
- Slow, failed or obsolete requests; role switches; mobile dialogs; browser back and keyboard navigation.
- A visible source whose related content cannot be safely previewed.

#### Gate G5 passes when

- Atlas can be reconstructed at both the old and revised dates from the real UI.
- Only sources available at the chosen cutoff appear.
- Staff and External cannot see restricted graph/history content.
- A user can open evidence from a timeline or graph, close the preview, and return focus correctly.
- Desktop, tablet and mobile layouts work at 320–1440 px.
- Automated frontend/backend tests and the existing benchmark suites still pass.

G5 is locally verified and committed as `234122c`.

### G6 — Final benchmark and evaluation

**Objective:** Produce reproducible evidence that the application works, including difficult and negative cases.

G6 now provides a unified benchmark runner (`make benchmark`) and timestamped JSON/Markdown reports. The integrated workbook evaluation passed all 678 checks: 14 official practice rows, 144 historical/access checks, 320 role/API checks, 80 additional query variants and 120 exact historical explorer API checks. The regression suite passed 87 Python tests, 14 fixture-backed browser scenarios and five workbook-backed G5/G6 browser scenarios. Type checking, contract generation and production frontend build passed. These counts overlap and are not unique jury questions. The report records dataset and code fingerprints, per-check outcomes and measured sequential ASGI query latency; packaged performance remains G7 work.

Delivered verification:

- Re-run the 14 official practice queries using their exact inputs and as-of times.
- Verify expected values, reasons, citations, authorization and time independently.
- Extend browser scenarios across the new timeline and graph.
- Record incorrect answers or disputed expected labels directly against workbook records.
- Validate representative cases outside the released practice subset.
- Run the permission and temporal negative-case suite after every fix.
- Report measured latency and any limitations rather than unmeasured accuracy claims.
- Keep participant-only evaluation inputs separate from runtime code.
- Prepare the application to accept the unseen jury case at the event without accessing the answer key.

The challenge handbook gives ten benchmark marks: three for correctness, two for evidence/rationale, two for conflict/time, two for authorization/uncertainty and one for efficiency/usable evidence.

**Gate:** Passed locally against the participant workbook with no observed unauthorized-disclosure, future-evidence or incorrect-authority blocker in the exercised cases. See the [evaluation report](Continuum_G6_Evaluation_Report.md) and [reproduction runbook](runbooks/evaluation.md). Rerun from the clean G6 commit for release evidence.

### G7 — Packaging, performance and offline release

**Objective:** Create a reproducible release that does not depend on the developer workstation state.

The G7 portable offline archive has been built and verified with network access denied during installation and restricted to loopback at runtime. It includes a compiled frontend, pinned runtime wheels, application wheel, validated snapshot and integrity manifest. Account provisioning is separate. The full benchmark still passes 678/678, Python tests 100/100, fixture browser tests 14/14, packaged browser scenarios 5/5, and release smoke checks 36/36. Measured warm localhost HTTP p95 is 4.160 ms, four-worker client p95 12.901 ms and observed server RSS 64.5 MiB. See the [release report](Continuum_G7_Release_Report.md) and [runbook](runbooks/release.md).

**Already added:**

- Multi-stage Dockerfile pins Node 24.11.0 Alpine and Python 3.14.5 slim registry digests, matching the tested local runtime.
- Non-root runtime user, configurable `PORT`, safe logging and readiness health check.
- Runtime-only dependency lock, baked validated snapshot, excluded credentials and evaluation code.
- Portable offline archive, manifest, launcher and separate account provisioning.
- CI synthetic fixture container build/smoke job; actual Docker execution is pending.

The container recipe uses the prepared, ignored `release-input/continuum.sqlite` rather than a raw workbook or local mount. The offline archive is already verified. Docker is not installed on the demo workstation, so the updated container recipe must still be executed on a Docker-capable machine.

Remaining gate items:

- Execute the Docker build and synthetic smoke job on a Docker-capable runner, then smoke the actual snapshot image.
- Confirm the image's non-root/read-only operation, readiness and configurable port; record container measurements and restart behavior.
- Save a private local release image if needed and rehearse the verified offline bundle with Wi-Fi physically disconnected.

**Gate:** Portable install, launch, restart, integrity, network isolation, browser smoke and local warm p95 target have passed. Docker execution and literal Wi-Fi-disconnected rehearsal are outstanding, so the full G7 gate is not yet closed.

### G8 — Free-tier deployment and release smoke tests

**Objective:** Host the application for the hackathon without paid infrastructure, while retaining a reliable offline fallback.

The roadmap recommends one Render Free web service serving the UI and API together. G8 now has a Free-only Blueprint, private runtime snapshot restoration and separate hosted account preparation. The encoded snapshot is 693,592 bytes and is kept in ignored local storage. Hosted restoration, secure HTTPS cookie behavior, session restart and failure-path tests are verified locally (112 Python tests passed). No live service or upload has been performed. See the [hosting runbook](runbooks/hosting.md).

Why this fits:

- The dataset is small; the hosted target can reconstruct it from a protected runtime secret file after each restart, while the local target still bakes the validated snapshot.
- One application can serve both the frontend and backend.
- No paid database, model or vector service is required.

The free hosting constraints documented during roadmap preparation include idle spin-down, restart-related loss of local filesystem changes and monthly usage limits. Recheck the provider's current terms and remaining free allowance before deployment. See [Render's free-tier documentation](https://render.com/docs/free).

Work to complete:

1. Create and validate the deployment configuration and release image.
2. Confirm hosting the synthetic participant data is permitted.
3. Configure the provider's protected environment variables and a separate hosted account set.
4. Require authentication, HTTPS, Secure cookies and the correct application origin.
5. Configure readiness and safe logging.
6. Deploy to the Free instance with no paid database or inference service.
7. Smoke test sign-in, queries, history, graph, source previews, permissions and session expiry.
8. Test cold startup and restart recovery.
9. Rehearse rollback to a previously validated release.
10. Retain the offline laptop image for network or provider failure.

**Gate:** The hosted URL and offline fallback both pass representative scenarios. If the free hosting setup cannot guarantee a zero-cost run, the verified laptop release remains the fallback.

### G9 — Final freeze, jury demonstration and submission

**Objective:** Deliver the actual tested hackathon prototype.

Work to complete:

- Freeze dependencies and tag the known-good commit.
- Record the dataset fingerprint, release image ID and all test outcomes.
- Verify source repository, setup instructions, architecture documentation and contribution notes.
- Document third-party libraries, tools, licenses, limitations and assumptions.
- Rehearse the demo twice, including an offline or service-failure scenario.
- Make sure another teammate can operate the app and explain the resolution logic.
- Prepare for a live unseen query from the jury.
- Submit the repository, prototype, verification evidence and required disclosures.

A proposed eight-minute demo:

1. Introduce the missing-context problem and Continuum.
2. Explain the ledger, graph, permission checks and resolver.
3. Ask the Atlas decision question and open real source evidence.
4. Reconstruct its previous approved value with the Time Machine.
5. Demonstrate the exact revision/meeting cutoff and ignored alternative.
6. Run a previously unseen jury input.
7. Demonstrate a restricted-role denial.
8. Explain limitations, implementation and future direction.

**Gate:** The team can demonstrate the same frozen build under both hosted and offline conditions, and all material test blockers are resolved.

## 10. Work that is intentionally beyond the current MVP

These are useful for a future enterprise product, but are not prerequisites for the remaining G7–G9 hackathon scope.

| Capability | Current position |
|---|---|
| Live Slack, Jira, Teams, Drive or CRM connectors | Connector abstraction exists; only Excel is implemented |
| Hybrid semantic search and full GraphRAG | Graph/ledger data exist; deterministic routing and evidence retrieval are implemented; embedding and reranking layers are pending/optional |
| LLM-generated response prose | Structured deterministic answer works today; optional, grounded generation can be added after core correctness |
| Enterprise SSO and fine-grained ACLs | Demo roles and current visibility rules implemented; real provider and employee-specific ACL integrations deferred |
| Distributed sessions and long-lived persistent storage | Single-process sessions and an immutable snapshot are sufficient for the prototype |
| Full historical permission or task status changes | The released workbook lacks the necessary timestamps |
| Multiple ingestion sources and complex entity resolution | Canonical source contract exists; future sources must provide and validate the required data |
| Knowledge health dashboard and human verification | Stretch features after the core demo and benchmark |
| Full enterprise audit, operational monitoring and compliance processes | Demo logging and tests exist; production requirements need further work |

We should preserve the working deterministic decision resolver when extending retrieval and generation. New components should improve the ability to find evidence while keeping approval, time and permission decisions controlled by the backend.

## 11. Remaining risks and practical priorities

| Risk | Mitigation |
|---|---|
| G5 frontend scope becomes too large | Finish the accurate timeline and accessible list first, then graph visualization |
| Restricted or future evidence leaks through a new UI | Reuse authorized endpoints, test role changes, test direct source reads |
| A new graph or history screen causes stale answer state | Cancel pending requests and clear state when context changes |
| Query wording outside known topic aliases | Return clarification or insufficient evidence; expand reviewed aliases only with tests |
| Hosted free service sleeps or restarts | Follow the G8 hosting runbook, check cold-start and restart behavior, and keep the verified offline archive available |
| Demo credentials are accidentally shared | Keep private files ignored and use separate hosted accounts |
| Unseen jury input differs from practice questions | Exercise independent temporal, conflict and access cases rather than hardcoding query IDs |
| Packaging changes behavior | Test the final image, not only the development server |
| Time pressure | Prioritize correctness, evidence, access and an executable demo over optional infrastructure |

### Remaining work, in order

1. Run the G7 Docker build/smoke and manual offline rehearsal on a capable machine; record results without implying they have passed.
2. Before any G8 upload, confirm the dataset may be hosted and verify that the selected provider configuration stays within the intended free allowance.
3. If authorized, deploy manually and run the G8 hosted checks in the [hosting runbook](runbooks/hosting.md), including restart, cold-start and rollback coverage.
4. Freeze the reviewed revision, run the documented final checks and rehearse the jury demo (G9).

## 12. References and existing documentation

The following files are the deeper technical source for this handoff:

- [Original research report](Missing_Context_Research_Report.pdf) — problem analysis, industry examples and original product vision.
- [Development roadmap](Continuum_Development_Roadmap.pdf) — 24-hour checkpoint plan and implementation requirements.
- [Architecture](architecture.md) — current module boundaries and design decisions.
- [Modular monolith decision record](adr/0001-modular-monolith.md) — the architectural decision made at G0.
- [G1 ingestion runbook](runbooks/ingestion.md) — workbook validation, snapshot generation and recovery.
- [G2 resolution runbook](runbooks/resolution.md) — deterministic logic and historical evaluation.
- [G3 authentication runbook](runbooks/authentication.md) — session configuration, endpoints and access policy.
- [G4 frontend runbook](runbooks/frontend.md) — browser workflow, design, contract generation and tests.
- [Repository README](../README.md) — setup and common commands.

## Current handoff

G0 through G6 are finished and locally verified. The application runs locally, resolves actual organizational decisions, explains them with authorized evidence and offers dedicated decision, timeline and graph exploration. A reproducible benchmark documents the exercised behavior. G7's offline archive is verified and measured; its Docker runtime gate and manual rehearsal remain.

The current handoff is G8 preparation. The next operational steps are to complete the G7 Docker and manual offline rehearsal gates if a suitable runner is available; confirm dataset hosting permission and the provider's free allowance; then, if authorized, deploy and run the G8 hosted smoke, restart, cold-start and rollback checks. After those gates, freeze the reviewed revision and rehearse the jury demonstration (G9). No hosted deployment or transfer is implied by this plan.
