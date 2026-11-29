# ORBIT final independent verification report

**Assessment date:** 29 November 2026  
**Assessment basis:** current working tree at `/Users/sidhant/Desktop/ORBIT`  
**Overall result:** **Suitable for a controlled synthetic local demonstration with disclosed limitations; not production-ready.**

## 1. Executive assessment

ORBIT is a substantial working extension of Continuum, not a mock-only shell. The current tree contains a FastAPI/React modular monolith, a separate transactional SQLite operational store, durable organizational sessions, tenant-scoped records, SOP governance, bounded imports, deterministic lifecycle reconstruction, findings/investigations, simple target/scenario calculations, a deterministic read-only analyst, and fixture-backed Gmail/Slack/Jira readers. The original Continuum application remains separately composed and its regression suite passes.

The repository is nevertheless **not complete against the broader implementation requirements**. Authority/delegation is shallow, process analytics and optimization are narrow, capacity is not resource-aware, AI extraction has no model adapter, provider retrieval has never been verified live, credentials/synchronization are not durable, extraction and retention-cleanup jobs do not exist, and production deployment is unverified. Four independently reproduced defects materially reduce trust:

1. Running jobs cannot be cancelled or stopped by source withdrawal before publication because the worker holds the same repository transaction/write lock required by cancellation. A controlled reproduction returned `cancel_returned_while_processing=False` and the supposedly cancelled job finished `succeeded` with a published result.
2. Findings are not reconciled after remediation. Three ownership findings remained visible after all missing assignments were added and analysis reran.
3. Scenarios accept nonexistent activities and still return the hardcoded statement `preserved_controls: true`.
4. The frontend's global process filter removes valid ownership and investigation rows because it filters on `data.process_id`, while assignments use `scope_id` and investigations have no `process_id`.

The entire ORBIT implementation is currently uncommitted or modified in a dirty working tree (38 untracked paths plus 17 tracked files with changes). Therefore, this review verifies the filesystem state only; it cannot attest to a reproducible committed revision or clean release provenance. No fixes were made.

## 2. Actual architecture and repository state

- **Runtime:** one FastAPI process serves `/operations`, `/app`, and the compiled React/Vite bundle. ORBIT routes are under `/api/v1/operations`; legacy Continuum routes remain under the existing `/api/v1` contracts. Composition is in `apps/api/continuum/bootstrap.py:45-158`.
- **Operational persistence:** a separate SQLite database in WAL mode with users, sessions, organizations, memberships, generic typed JSON records, tenant-scoped links/external keys, record versions, audit events, and jobs. See `db/operations_migrations/001_operations.sql:1-60` and `apps/api/continuum/adapters/persistence/operations/sqlite.py:16-405`.
- **Domain/application split:** Pydantic contracts in `apps/api/continuum/domain/operations/models.py`; deterministic reconstruction in `domain/operations/engine.py`; orchestration/authorization in `application/operations/service.py`; HTTP in `http/operations/router.py`.
- **Frontend:** one large operational component (`apps/web/src/features/operations/OperationsApp.tsx`, 2,235 lines) renders 12 major screens. It is functional but highly centralized and exposes several advanced structures only through raw JSON.
- **Jobs:** one in-process bounded worker handles only `import` and `analysis` jobs (`service.py:982-1013`; `bootstrap.py:60-85`). There is no external queue, extraction job, synchronization scheduler, or retention-cleanup handler.
- **Connectors:** OAuth grants are process-memory/session-bound. Operational readers call fixed Gmail, Slack, and Jira endpoints and retain selected evidence; no refresh tokens or cursors are persisted (`application/live_connectors.py:63-275`; `adapters/connectors/operations/readers.py:28-247`).
- **Deployment:** an `operations` Docker target exists (`Dockerfile:43-53`), but Docker is unavailable on this host and the image was not executed. `render.yaml` still describes the legacy Continuum hosted service and has no ORBIT database/persistent disk configuration.

## 3. Capability verification matrix

| Capability | Status | Independent evidence and boundary |
|---|---|---|
| Organization onboarding and workspace creation | **VERIFIED** | API/UI creation works; owner membership is created transactionally (`sqlite.py:222-229`). Browser journey and isolated runtime succeeded. |
| Authentication and durable session revocation | **VERIFIED** | Signed opaque cookie, hashed persisted token, PBKDF2 password digest, expiry/revocation (`service.py:92-135`; `identity.py:12-17`). The same session returned HTTP 200 after an application restart; logout/revocation tests pass. |
| Tenant isolation | **VERIFIED** | Organization is part of record/link/external-key primary and foreign keys. Cross-tenant list/reference tests pass (`tests/integration/test_operations.py:196-228`). Direct review found no tenantless operational resource lookup. |
| Workspace roles and membership | **VERIFIED** | Server-side permission matrix and final-owner protection work (`models.py:33-84`; `router.py:298-333`; `sqlite.py:230-252`). This is local administrator provisioning, not invitation/SSO lifecycle. |
| Organization structure/map | **PARTIAL** | People, units, hierarchy, membership and assignments work. Map is a 40-node radial visualization with basic search/zoom (`OrganizationMap.tsx:20-147`); no rich graph layout, bulk editing, resource calendars, or generic business relationships. |
| Ownership and accountability | **PARTIAL** | Effective-dated accountable/responsible/resolution coverage is implemented (`detectors.py:34-53`). Conditional authority, monetary context, approval-limit evaluation and comprehensive conflict rules are absent. Remediated findings remain stale. |
| Delegation and authority | **PARTIAL** | Backend enforces scope/type/period/limit non-expansion (`service.py:274-302`), but any user with structure permission can create an immediately approved assignment; grantor consent/actor identity is not modeled. Activity-scoped authority is referenced by the engine but cannot be created because assignment save validates every non-reporting scope as a process (`service.py:277-282` versus `engine.py:242-254`). The UI exposes neither `delegate_of` nor `approval_limit`. |
| SOP creation and validation | **PARTIAL** | Draft/text creation, duplicate/reference/route/control checks and editing work (`engine.py:21-51`; `router.py:186-215`). Precedence-cycle validation, advanced route semantics, and first-class UI for alternatives, separation of duties, repeat rules and SLAs are missing; advanced editing is raw JSON. |
| SOP approval, activation and versioning | **VERIFIED** | Explicit business authority, rationale/effective date, immutable non-drafts, activation/supersession and history work (`service.py:396-478`). Historical case binding is implemented (`service.py:590-625`). |
| JSON/CSV/XLSX ingestion | **VERIFIED** | Preview/confirm, size/row/ZIP bounds, timezone handling, replay safety and atomic import are implemented and tested (`importing.py:17-217`; `service.py:480-654`). Compatibility with unavailable participant workbooks remains unverified. |
| Evidence provenance and review | **PARTIAL** | Source record text, hashes, provider metadata, supporting spans and reviewed non-observed proposals are retained. There is no automatic structured extractor; the UI requires users to paste candidate Event JSON (`OperationsApp.tsx:1634-1654`). `validate_extraction()` is not integrated into a model pipeline. |
| Lifecycle reconstruction and numerical calculations | **VERIFIED** | Independent fixtures confirm the documented 45-minute waiting, 55 processing, 100 elapsed example; shuffled order, overlaps, invalid/missing events, repeated instances, cutoffs and four unrelated domains pass (`engine.py:58-357`; `test_operations_engine.py`). Synthetic fixtures are not an official benchmark. |
| Conformance, alternatives and missing controls | **VERIFIED** | Three-valued absence, source completeness, approved alternative authorization, approval authority, precedence and separation-of-duties checks exist (`engine.py:207-334`). Parallel route alignment explicitly abstains. |
| Process filtering and advanced analytics | **BROKEN** | Basic API process filtering and variants/directly-follows exist. The UI filter independently reproduced 5 ownership rows becoming 0 because `scoped()` assumes `process_id` (`OperationsApp.tsx:499-500`, assignments use `scope_id`). Broad facets, drill-down analytics, critical path and calendars are missing. |
| Bottleneck detection | **PARTIAL** | Per-case waiting totals, longest wait and waiting-before stage are calculated (`engine.py:335-351`), but there is no robust aggregated bottleneck detector, capacity constraint analysis, cause model or confidence ranking. |
| Rework and inefficiency detection | **PARTIAL** | Unconfigured repeated activities emit rework findings and SLA breaches emit delays (`engine.py:223-240`). Legitimate rework scenarios, aggregated rework rates and generalized inefficiency detectors are absent. |
| Findings and investigations | **BROKEN** | Findings, evidence links, investigations, owners and lifecycle transitions work (`models.py:290-356`; `service.py:342-388`). However, findings are never closed/deactivated when a later analysis no longer emits them. Reproduction: all three missing-ownership findings remained after remediation and reanalysis (`service.py:677-729`). This can present obsolete violations as current. |
| Target vs achievable vs actual | **PARTIAL** | Actual completions and a conservative three-period empirical range exist (`service.py:782-826`). Only `completed_cases` is supported (`models.py:359-375`); resource availability, skill, calendar, demand and capacity constraints are not modeled. |
| Operational optimization | **BROKEN** | Only a waiting-reduction arithmetic scenario exists. Unknown activities are accepted, eligible cases become zero, and `preserved_controls` is hardcoded `True` (`service.py:748-780`). Rework, capacity redistribution, resource-aware scenarios, costs and before/after measurement are missing. |
| Operational analyst | **PARTIAL** | Four allowlisted read-only operations return authorized records/calculations/citations (`service.py:828-882`). It is a selector-driven deterministic query API, not a natural-language AI analyst, and has no inference/model adapter. |
| AI structured extraction | **MISSING** | A manual proposal schema, heuristic modality classifier and validator exist (`importing.py:220-259`), but no live/local extraction adapter, job, model call, evaluation set, precision/recall measurement or automated proposal production exists. |
| Gmail operational retrieval | **UNVERIFIED** | Code and fixture reader support exact user labels, pagination and message bodies (`readers.py:79-132`). No authorized live account was tested. |
| Slack operational retrieval | **UNVERIFIED** | Code and fixtures restrict reads to selected public member channels (`readers.py:133-181`). No authorized live workspace was tested. |
| Jira operational retrieval | **UNVERIFIED** | Code and fixtures retain selected project issue fields, changelog and comments (`readers.py:182-241`). No authorized live site was tested. |
| Connector authorization lifecycle | **BROKEN** | Grants are intentionally nonpersistent, so incremental/unattended sync is missing. Additionally, connector configuration requires legacy `AuthSettings` (`config.py:38-71`; `bootstrap.py:108-123`) and the shared callback calls legacy `session_service()` before detecting an ORBIT transaction (`http/connectors.py:169-189`). ORBIT connectors are therefore not independently deployable as documented. |
| Source withdrawal and restricted derived results | **BROKEN** | Reads do hide withdrawn/private source records and derived analyses (`service.py:150-193`), and fixture tests pass. Immediate withdrawal is not reliable while a job publishes because cancellation waits behind the worker transaction. Physical deletion and backup purge are absent. |
| Job retries and recovery | **PARTIAL** | Leasing, three attempts, backoff, stale-lease recovery, idempotency and terminal states work (`sqlite.py:283-395`). Cancellation cannot preempt a running worker, progress is only 0/100, and long jobs hold one write transaction. |
| Background extraction and retention cleanup | **MISSING** | `work_once()` accepts only `import` and `analysis`; all other types fail (`service.py:994-1004`). |
| Existing Continuum regression protection | **VERIFIED** | Full suite retained 148 legacy Python tests and 20 legacy browser flows; all passed. Operational cookies do not authorize legacy routes (`test_operations.py:367-413`). Official private-workbook benchmark remains unavailable. |
| Docker and production deployment | **UNVERIFIED** | Dockerfile target exists and wheel contains both migrations, but Docker execution was impossible. No live deployment, managed persistence, TLS rehearsal, multi-instance behavior, encryption at rest, SSO/MFA, managed backups or disaster recovery was verified. |

## 4. Independently executed verification

| Check | Result |
|---|---|
| `.venv/bin/python -m pytest -q` | **231 passed**, 0 failed/skipped; one Starlette/httpx deprecation warning; 7.95 s |
| Ruff | **Passed** |
| mypy strict | **Passed**, 108 source files |
| TypeScript typecheck | **Passed** |
| Prettier check | **Passed** |
| Vite production build | **Passed**; two nonfatal lucide `use client` warnings |
| Generated OpenAPI/TypeScript contract check | **Passed** |
| Full Playwright suite | **22 passed** (2 ORBIT, 20 Continuum), 22.7 s |
| Independent isolated browser inspection | **12/12 major screens loaded**, no application alert; process filter/detail/target evaluation exercised; one expected initial unauthenticated 401 appeared in the console |
| Isolated DB restart | Session remained valid, 3 organizations and 108 records persisted; SQLite integrity `ok` |
| Backup/restore | **Passed**; restored DB integrity `ok`, 3 organizations |
| Wheel build/content | **Passed**; both operational migrations and operational packages present |
| `pip check` | **Passed** |
| `npm audit --omit=dev` | **0 known vulnerabilities** at execution time |
| Git whitespace check | **Passed** |
| Live Gmail/Slack/Jira | **Not run:** no authorized credentials/accounts |
| Live AI extraction evaluation | **Not run:** no adapter exists |
| Official participant benchmark | **Not run:** private participant files unavailable |
| Docker/container smoke | **Not run:** Docker executable unavailable |

The existing ORBIT browser test covers organization creation, person/process/authority setup, SOP submission and approval, manual source registration, dataset import, analysis, evidence inspection, investigation creation, scenario evaluation, analyst overview, mobile layout and logout (`tests/e2e/operations.spec.ts:3-148`). It does not activate the SOP, assess a target, exercise live connectors, test authority limits/delegation, or test cancellation during publication.

## 5. Critical bugs and security findings

### P0-1: cancellation and withdrawal cannot stop in-flight publication

`OperationsService.work_once()` opens a repository transaction before running the entire import/analysis and only finishes the job inside that transaction (`service.py:982-1007`). `SQLiteOperationsRepository.transaction()` holds an `RLock` and `BEGIN IMMEDIATE` for that duration (`sqlite.py:54-70`). `cancel()` and `cancel_pending()` need the same lock/write database (`sqlite.py:381-395`). Consequently, cancellation/withdrawal waits until publication commits; it then sees a succeeded job and cannot cancel it.

Independent controlled result:

```text
cancel_returned_while_processing False
final_status succeeded
result {'published': True}
```

This invalidates the documented assurance that cancellation and withdrawal prevent pending publication and is a security/privacy blocker for production.

### P1-1: stale findings survive remediation

Analysis only upserts findings it currently emits and never reconciles absent fingerprints (`service.py:677-729`). Independently, after adding accountable, responsible and resolution-owner assignments, the prior findings remained unchanged. The UI lists all findings as current (`OperationsApp.tsx:1266-1284`). Investigations and analyst answers can therefore be based on obsolete conclusions.

### P1-2: optimization reports an unsupported control guarantee

Scenario creation validates the process but not the activity against an SOP (`service.py:303-325`). Evaluation returns `preserved_controls: True` unconditionally (`service.py:770-779`). A scenario with `activity='not-in-any-sop'` was accepted and returned `{eligible_cases: 0, preserved_controls: True}`. This is a misleading assurance, not an evidence-backed result.

### P1-3: operational connectors are coupled to legacy authentication

Provider settings cannot load unless legacy auth is configured, even when ORBIT auth is valid (`config.py:38-71`). The shared callback obtains legacy `SessionService` before it checks whether the transaction is operational (`http/connectors.py:169-189`). The operational Docker target disables legacy authentication (`Dockerfile:45-53`), so it cannot independently configure and complete these connectors without additional undocumented legacy accounts/secrets.

### P1-4: process filter hides related records

The frontend filters every resource by `row.data.process_id` (`OperationsApp.tsx:499-500`). Assignments store `scope_id`; investigations only store `finding_id`. Independent browser result: ownership rows fell from 5 to 0 after selecting the only process. This makes the primary filtered workflow misleading.

### Security controls that were verified

- Tenant-aware composite references and membership authorization are server-side.
- Private/withdrawn sources are filtered from cases, events, analyses, findings, investigations, metrics and analyst responses when no job race is involved (`service.py:150-207`).
- Mutation requests require an allowed Origin; cookies are HttpOnly, SameSite Strict and optionally Secure (`router.py:62-79,97-149`).
- API bodies are bounded and responses use no-store, nosniff, no-referrer and frame denial headers (`http/boundary.py:50-133`).
- Source-content extraction cannot create observed events; accepted communication proposals remain non-observed (`service.py:918-980`).
- No tracked credential/database/private key file was found; local operational data and `.env.local` are ignored.

### Residual security limitations

No database encryption at rest, MFA/SSO, password recovery/rotation UI, account disable API, malware scanning, regulated deletion, backup purge, distributed rate limit, penetration test or managed secret/DR process exists. These are disclosed in `docs/ORBIT_Security_Model.md`, but still preclude production classification.

## 6. Frontend/backend integration issues

- Process filtering is semantically wrong for assignments and investigations (P1-4).
- Advanced SOP fields, delegation, approval limits, hypotheses, investigation evidence selection and source user grants lack first-class controls; some are only editable as raw JSON.
- The UI calls the source form “Register a manual operational source” while allowing Gmail/Slack/Jira providers (`OperationsApp.tsx:1101-1152`).
- The analyst UI requires internal IDs typed manually and is not natural-language interaction (`OperationsApp.tsx:1369-1409`).
- Audit `detail` is returned as a JSON string rather than decoded structured JSON (`sqlite.py:397-405`), producing double-encoded display in the raw audit panel.
- The workspace endpoint sends the first 200 records for every resource kind in one response and the client then fetches all remaining pages (`router.py:362-382`; `OperationsApp.tsx:394-458`). This is not a scalable analytics/UI contract.
- The job cancel button implies cancellation can stop processing, which is false for an already running job.

## 7. Verified versus unverified connectors

| Provider | Code/fixture status | Live status | Missing production capability |
|---|---|---|---|
| Gmail | Fixture-verified selected user label, message/body pagination and metadata | **UNVERIFIED** | Live OAuth/read, persisted authorization, incremental cursor/sync, refresh, operational-only deployment |
| Slack | Fixture-verified selected public member channel and message/thread metadata | **UNVERIFIED** | Live OAuth/read, persisted authorization, incremental sync, refresh, rate-limit behavior |
| Jira | Fixture-verified selected project, issue fields, changelog and comments | **UNVERIFIED** | Live 3LO/read, persisted authorization, incremental sync, refresh, large changelog/comment pagination |

Fixture responses and mocked `_json()` calls in `tests/unit/test_operations_connectors.py` are adapter tests, not provider certification. No connector should be represented as live-verified.

## 8. Prioritized remaining work

### P0 — production/security blockers

1. Redesign job execution so authorization/source status/cancellation can be checked during work and atomically immediately before publication without holding the cancellation write lock for the entire computation. Add a race test for cancellation and withdrawal during import/analysis publication.
2. Establish a production data lifecycle: encryption at rest, physical retention/deletion and backup purge, managed secrets, TLS, durable backups/restore rehearsal and disaster recovery.
3. Run container and deployment smoke tests on a Docker-capable clean host with a persistent ORBIT volume; create an ORBIT-specific production deployment configuration and verify rollback/restart behavior.

### P1 — correctness and demonstration blockers

1. Reconcile findings by analysis run/fingerprint, track active/resolved/superseded state, and prevent stale findings from appearing in current views/analyst results.
2. Validate scenario activity/control assumptions against the bound SOP; remove the hardcoded control guarantee. Implement rework and capacity scenarios or explicitly mark them unsupported.
3. Fix process filtering with resource-specific relationships and add browser coverage for assignments, investigations, sources and evidence.
4. Decouple ORBIT connector configuration/callbacks from legacy authentication; then verify Gmail, Slack and Jira end to end with authorized test accounts.
5. Implement durable connector authorization and incremental synchronization if unattended sources are required; otherwise keep the capability explicitly interactive-only.
6. Complete authority/delegation governance: delegator/grantor identity, acceptance/revocation, activity scopes, approval amounts/limits, conflicts and audit semantics; add first-class UI.
7. Add finding/analysis freshness semantics, source-version lineage and current-run filtering to investigations and metrics.
8. Implement actual structured extraction adapters and a background extraction job, then measure accuracy on an authorized labeled corpus. Do not present the current manual JSON queue as AI extraction.
9. Add resource/calendar/skill-aware capacity estimation before claiming achievable targets.

### P2 — maturity and usability

1. Add broad process facets, saved filters, date/source/status/variant drill-down, aggregate bottleneck/rework views and scalable pagination/query APIs.
2. Add rich SOP editing for precedence, alternatives, SLAs, repeats, evidence requirements and separation of duties; validate cycles and advanced route semantics.
3. Add retention-cleanup jobs, job progress/heartbeat, operational observability and administrator retry controls.
4. Replace raw JSON editors/results/audit panels with validated forms and human-readable evidence/lineage views.
5. Add accessibility-focused keyboard/focus-trap testing for ORBIT dialogs and organization map, plus higher-volume performance tests.
6. Commit the implementation on a clean branch, reproduce every gate from a fresh checkout, and attach immutable build provenance.

## 9. Final readiness decision

### Live demonstration

**Conditional GO for a local, synthetic, deterministic demonstration.** Use the existing seeded fixtures, disclose that connectors and AI extraction are not live-verified, avoid demonstrating cancellation/withdrawal during a running job, avoid using the process filter on Ownership/Investigations, and do not claim that scenarios prove control preservation or capacity improvement. Rehearse from a clean checkout after the current dirty tree is committed and retested.

### Production use

**NO-GO.** The in-flight withdrawal/cancellation race is a material privacy/control defect. Stale findings and unsupported optimization assurances undermine decision correctness. Live connectors, durable synchronization, AI extraction, resource-aware capacity, retention cleanup, Docker/runtime deployment, at-rest protection and operational recovery are unverified or missing. The current implementation is a credible prototype, not a production operational-intelligence platform.
