# ADR 0001: Modular monolith

Status: accepted for the hackathon.

FastAPI serves the compiled React application and API from one origin. A
versioned SQLite snapshot is generated offline. Application services compose
pure domain rules and storage ports. This keeps the deployment small and the
decision resolver independently testable.

Use explicit boundaries in the repository so storage, retrieval and generation
can evolve independently. Keep the canonical resolution path deterministic.
Optional ranking and generation must preserve the resolved decision and its
authorized evidence.
