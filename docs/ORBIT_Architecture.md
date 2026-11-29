# ORBIT architecture

ORBIT extends the existing modular monolith. FastAPI composes pure operational contracts and deterministic calculations, application use cases, repository ports, SQLite adapters, and the existing React/Vite client. Continuum packages and legacy API payloads remain compatible.

## Two intelligence paths

- Decision Intelligence: canonical workbook → validated immutable snapshot → historical deterministic resolver. Existing demo configuration explicitly authorizes access; operational cookies and memberships never grant legacy access.
- Operational Intelligence: selected authorized input → staged validation → transactional import → events/cases → approved SOP selection → deterministic analysis → findings/investigations → targets/scenarios/analyst.

The original snapshot and `db/migrations/001_initial.sql` are unchanged. Operational migrations live in `db/operations_migrations`; identical packaged copies support installed application wheels, with a regression check against divergence.

## Runtime boundaries

`domain/operations` contains validated contracts, lifecycle reconstruction, conformance and detector definitions. `application/operations` implements authorization, persistence orchestration, ingestion, scenarios, empirical targets and read-only analyst operations. `adapters/persistence/operations` implements the repository protocol. Provider readers implement a distinct operational evidence port. The composition root supplies concrete adapters.

The operational application uses `/operations` in the existing frontend build. Legacy `/app`, `/login`, landing page and workspace remain available. Both share the React application entry point, assets and server. Operational readiness is independent of snapshot readiness.

## Persistence and processing

A separate SQLite file uses WAL, foreign keys, transactions and tenant-aware record references. Domain records are validated typed JSON documents with indexed organization/kind identifiers; relational link and external-key tables enforce tenant-aware relationships. This is a pragmatic document-record representation, not a separate SQL table for every conceptual entity.

One bounded worker claims durable jobs using an immediate transaction. It records attempts, progress, lease, retry eligibility and safe errors. Imports and analyses publish atomically after checking membership/source access. Cancellation and source withdrawal prevent pending publication. Interrupted leases recover; exhausted attempts become terminal failures.

No Redis, vector database, graph service, external LLM or paid database is required. SQLite is a local/single-instance baseline; large-volume analytics and multi-instance workers are not certified.
