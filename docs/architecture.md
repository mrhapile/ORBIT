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

G1 provides offline workbook ingestion, a normalized SQLite snapshot, decision
versions, evidence graph edges, policy rows and read-only readiness checks.
Authentication, authorized resolution, evidence endpoints and product screens
are upcoming checkpoints. The public health routes expose only service status.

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
