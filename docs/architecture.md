# Architecture

Continuum is a modular monolith with a FastAPI backend, a React/TypeScript browser application and a read-only SQLite snapshot. The browser never accesses the raw workbook or database directly.

- `apps/api/continuum/domain`: pure decision, time and policy rules.
- `application`: orchestrates use cases and ports.
- `adapters`: source, snapshot and search implementations.
- `http`: request validation, session and route boundary.
- `bootstrap.py`: composition root and static web hosting.
- `apps/web/src/app`: application shell.
- `features`: independently owned product workflows.
- `api`: typed transport boundary.
- `ui`: shared design tokens and accessible components.
- `tools/ingest`, `db/migrations`: offline workbook import and versioned schema.
- `tests`: unit, integration, contract, browser and fixture isolation.
- `eval`: participant benchmark runner and review artifacts, separate from runtime.
- `deploy`: packaging and hosting configuration.
- `data`: ignored local raw files and generated snapshots.

Dependencies flow from HTTP to application to domain. Adapters implement application ports. The composition root supplies implementations.

## Current checkpoint

G4 connects the employee-facing Ask Continuum workspace to the authenticated
G3 API and G2 resolver. The initial workflow includes sign-in, project and
as-of selection, structured decisions and source previews. The G1 snapshot
remains read-only. The public health routes expose service status only.
G5 adds a decision catalog, multi-version Time Machine and interactive graph.
All four views share project and as-of context; source previews are bound to
the originating snapshot. View changes abort obsolete requests. The graph uses
deterministic SVG edges, keyboard-selectable HTML nodes and a relationship list.

## Source contract

The official participant workbook is supplied separately. Stable IDs join records, timestamps are IST, and visibility is enforced per evidence record. Approved document timestamps represent effective time for the benchmark. Preserve source values and document this assumption. See the development roadmap for the full workbook schema, policy and test cases.

## Connector and snapshot boundary

`application.ports.SourceConnector` consumes a local source and returns a
canonical `SourceBatch` with source hash, sheet/row provenance and source fields.
The Excel adapter implements that contract. The registry chooses the adapter.
Future source integrations must normalize records to the same contract before
passing them to ingestion; the resolver and persistence do not read Excel.

`application.ingestion` validates required fields, cross-project joins,
visibility, time and supersession; it derives the ledger and graph edges.
`adapters.persistence.snapshot` writes a temporary database using the versioned
SQL migration, verifies integrity and atomically replaces the destination.
The runtime uses read-only connections. Practice queries are validated during
import and deliberately excluded from the runtime evidence tables.

## Context resolution boundary

`domain.resolution` selects approved version heads by time and supersession.
`domain.query` normalizes explicit timestamps and reviewed topic aliases.
`application.resolution.ContextResolver` accepts a trusted viewer role and
uses the `ResolutionRepository` port. The SQLite implementation pins a single
read transaction, checks manifest integrity and filters evidence by visibility
and time. Hidden approved heads suppress stale visible predecessors; the
selector receives only chain metadata for these cases.

The local harness `tools/resolve/main.py` provides development verification.
The HTTP API derives the role from the authenticated principal before
invoking the same resolver. No request can select its own viewer role.

## Identity and authorized evidence boundary

`domain.identity` defines account and principal contracts.
`application.sessions.SessionService` manages bounded, signed, revocable
sessions. The composition root injects it into the HTTP authentication
dependency. The query, project, decision catalog, history, source and graph APIs apply this
dependency before reading organizational records.

`application.knowledge.KnowledgeService` implements the authorized view
operations through `KnowledgeRepository`. The SQLite adapter reuses the
resolution transaction and visibility policy. Graph nodes and edges are
restricted to dated visible evidence and associated identities. Source
previews redact mixed-sensitivity or unresolved references, and the resolver
also checks explicit evidence references in derived text.

The API boundary enforces request size, private/no-store responses and
request IDs. It logs static route labels and status, never query text,
source IDs or credentials. The demo uses a single process with memory-backed
sessions; shared or durable session storage is a future production concern.

## Browser application boundary

`apps/web/src/api/schema.ts` is generated from the backend OpenAPI document;
`api/client.ts` is the typed same-origin transport adapter. It validates
response shapes, requests no caching and never submits a viewer role.
`app/App.tsx` owns the authenticated session state, including clearing
account-scoped UI on logout, expiry and cross-tab session changes.

`features/auth` owns sign-in. `features/ask` owns the project/time context,
question workflow and structured answer. `features/evidence` owns the
source preview. Requests are cancellable and stale completions are discarded
when context changes. Source excerpts render as literal React text.
`ui` contains shared tokens, feedback, branding and IST date formatting.

The compiled browser client and local font assets are served by FastAPI
from the same origin. Vite proxies API paths during development. Browser
integration tests exercise the production build with a synthetic data
snapshot; a local mode also exercises the official workbook.

## Conversational extension

`application.conversation` uses the existing resolver as the authority for
all decision statements. Its optional `IntentModel` port is implemented by
the loopback-only `adapters.local_model.LocalIntentModel` adapter or the
optional HTTPS `adapters.gemini_model.GeminiIntentModel` adapter. Gemini
requires an explicit per-question opt-in, sees only typed question text and
the topic schema, and is bounded by a process-local request budget. Model output
is restricted to reviewed topic labels and is never inserted into an answer
as fact. The authenticated `/chat` endpoint re-resolves every turn, accepting
only a bounded context hint. `features/conversation` owns ephemeral chat
history and reuses shared project/time context and evidence preview. See the
[conversation runbook](runbooks/conversation.md).
