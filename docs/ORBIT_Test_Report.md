# ORBIT test and runtime report

## Environment and baseline

Python 3.14.5, Node 24.11.0 through pinned npx, committed Python/npm lockfiles. The default shell Python 3.11.14 and Node 26.7.0 were not used for final checks. `npm ci` initially emitted a Node engine warning; subsequent checks used the supported Node version. No dependency upgrades were made.

Before extending existing composition: 148 original Python tests passed; TypeScript, Prettier, production build and OpenAPI checks passed. Private workbook, original snapshot, live provider credentials and Docker were absent. Existing regression tests construct clearly synthetic snapshots.

## Final commands and results

| Command | Result |
|---|---|
| `.venv/bin/python -m pytest -q` | 231 passed; 0 failed; 0 skipped; 1 dependency deprecation warning |
| `.venv/bin/ruff check .` | Passed |
| `.venv/bin/mypy` | Passed; 108 source files checked |
| Pinned Node `make check` | Python checks, TypeScript and Prettier passed |
| Pinned Node `make build` | Passed; compiled application served locally |
| Pinned Node `make check-contracts` | Passed; generated schema matches OpenAPI |
| Pinned Node `make test-e2e` | 22 passed: 2 ORBIT flows and 20 original Continuum flows |
| `git diff --check` | Passed |
| Local `tools.orbit backup` → `restore` | Passed; 3 organizations restored; SQLite integrity `ok` |
| Application wheel build and content inspection | Passed; both operational SQL migrations packaged |
| Docker/container execution | Not run: Docker unavailable |
| Private participant workbook/official benchmark | Not run: authorized files unavailable |
| Live Gmail/Slack/Jira operational retrieval | Not run: authorized credentials unavailable |
| Live model precision/recall/F1 | Not run: no model extraction evaluation configured |

The locked Starlette/httpx combination emits a deprecation warning requesting httpx2. Dependency versions were preserved rather than arbitrarily upgraded. Vite reports existing nonfatal lucide `use client` directive warnings.

## Meaningful coverage

New tests cover independent sequential arithmetic, shuffled input, lifecycle pairing, missing starts/completions, invalid durations, uncertain modalities, overlapping intervals, alternatives, repeated instances and legitimate iteration, completed/incomplete distributions, future cutoffs, duplicate replay/conflict, timezone/DST handling, invalid model references and configured SOP vocabulary.

Security/persistence tests include foreign-tenant lists and composite references, source-private metrics/analyst isolation, withdrawal, membership removal while jobs are queued, owner protection, process-owner scope, distinct source namespaces, durable session restart/revocation, independent connection job claims, lease recovery, retry backoff/exhaustion and cancellation. Text-draft extraction and organizational import dry-run are exercised over HTTP.

The connected browser acceptance flow creates organization/person/authority/SOP/source, approves a version, previews and imports a dataset, analyzes it, inspects lifecycle source evidence and missing-control findings, opens an investigation, evaluates a scenario, queries the deterministic analyst and signs out. The second flow proves a delayed response from a previous workspace cannot restore its records after switching. Desktop/mobile screenshots and a horizontal-overflow assertion are included.

## Independent numerical and cross-domain fixtures

The required 09:00 case with A 09:10–09:30, B 10:00–10:15, C 10:20–10:40 asserts waiting `[10, 30, 5]`, total waiting 45, processing 55, elapsed 100 and longest wait 30 before B.

A separately shifted, shuffled holdout runs Client Delivery, Procure-to-Pay, IT Incident Management and Employee Onboarding using different activity vocabularies and case identifiers. Each asserts one completed case, three valid instances, waiting `[17, 30, 5]`, processing 55 and elapsed 107. These are synthetic deterministic fixtures, not official participant benchmark results.

The seeded three-domain demo contains 9 cases and 48 lifecycle records, including deliberately missing controls. The same runtime engine processes all domains without changing source code.

## UI/runtime artifacts

- `output/playwright/orbit-workflow.png`: connected acceptance workflow's actual dashboard.
- `output/playwright/orbit-mobile.png`: mobile dashboard after the same flow.
- Local API: `http://127.0.0.1:8000/operations`; sign-in layout also inspected using Computer Use.

Source withdrawal behavior exposed a staging-confirmation bug during development, and the connected browser test exposed excessive refresh requests. Both were fixed and regression coverage retained. Final status is defined by the successful checks above, not earlier failed development runs.
