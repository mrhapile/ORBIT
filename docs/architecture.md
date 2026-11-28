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

G0 foundation only. The API liveness endpoint is operational; readiness returns 503 until G1 implements snapshot validation. Authentication, ingestion, resolution, evidence and product screens are upcoming checkpoints. No restricted records are served by this foundation.

## Source contract

The official participant workbook is supplied separately. Stable IDs join records, timestamps are IST, and visibility is enforced per evidence record. Approved document timestamps represent effective time for the benchmark. Preserve source values and document this assumption. See the development roadmap for the full workbook schema, policy and test cases.
