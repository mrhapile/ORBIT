# ORBIT MVP architecture

ORBIT extends the Continuum modular monolith. The built React and TypeScript frontend and FastAPI server run in one deployable application. The operational workspace uses a separate, writable SQLite database. Continuum uses its own session and read-only workbook snapshot.

```mermaid
flowchart LR
    Browser["React workspace /operations"] --> API["FastAPI operational routes"]
    API --> UseCases["Tenant-scoped application services"]
    UseCases --> Domain["Python domain rules and calculations"]
    UseCases --> Store[("Operational SQLite")]
    Worker["Embedded import and analysis worker"] --> UseCases
    Operator["Provisioning and showcase CLI"] --> UseCases
```

## Runtime components

| Component | Responsibility | Repository path |
| --- | --- | --- |
| Browser workspace | Organization, SOP, case, investigation, target, scenario, and analyst views | `apps/web/src/features/operations/` |
| HTTP and composition | Operational routes, session and request boundaries, adapter wiring, and worker lifecycle | `apps/api/continuum/http/operations/`, `apps/api/continuum/bootstrap.py` |
| Application services | Authorization, staging, job orchestration, findings, and authorized read models | `apps/api/continuum/application/operations/` |
| Domain | Typed records, dated authority, lifecycle reconstruction, conformance, and calculation rules | `apps/api/continuum/domain/operations/` |
| Persistence | Tenant-aware record keys and references, version history, audit, and job leases | `apps/api/continuum/adapters/persistence/operations/` |
| Provisioning and demo | Local account, migration startup, backup and restore, and synthetic fixtures | `tools/orbit.py`, `tools/orbit_showcase.py` |

## From import to evidence

1. An authorized user selects a process and source, previews a validated CSV, XLSX, or JSON envelope, and confirms the import.
2. The worker claims a durable job and prepares results outside the final write transaction. Publication rechecks the lease, cancellation, authorization, source access, and input revision before committing. Imported cases bind to the approved SOP applicable when they opened.
3. Analysis reconstructs activity instances, compares them with the bound SOP, computes process and waiting metrics, and reconciles findings against earlier assessments. Incomplete or uncertain evidence limits the classification.
4. The workspace reads authorized findings, linked events, investigations, target assessments, and conditional scenario estimates. The analyst matches supported intents and uses the same authorized operational records.

## Storage and boundaries

- SQLite uses WAL, foreign keys, transactional publication, and tenant-aware links. Versioned migrations in `db/operations_migrations/` match the packaged migrations used by installed application builds.
- Access depends on the operational session, organization membership, permissions, and source visibility. Source withdrawal also limits access to dependent results. The separate Continuum session has its own snapshot and authorization.
- The OAuth integrations are optional. The offline showcase uses synthetic evidence and a deterministic analyst. Provider callbacks were exercised with fixtures. Live retrieval remains unverified.
- The MVP is scoped to one API process and one embedded worker on writable storage. The independently verified launch is local. The repository contains an ORBIT-specific Docker target. Hosted execution, high availability, and production readiness remain unverified.

[Final MVP report](ORBIT_MVP_Final_Report.md) · [Four-minute demo script](ORBIT_MVP_Demo_Script.md)
