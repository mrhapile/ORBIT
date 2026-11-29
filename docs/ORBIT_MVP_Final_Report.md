# ORBIT MVP final report

ORBIT is ready for a local hackathon demonstration with three isolated synthetic workspaces. The demonstration runs on the compiled React frontend and the FastAPI application with SQLite. It covers creating an organization, assigning authority, approving an SOP, importing records, reconstructing a workflow, investigating a finding and evaluating an improvement.

## Start the local demo

From the repository root, use Python 3.14.5 and Node 24.11.0. Run `make bootstrap` once if dependencies are missing. The account initializer prompts for a local password.

```bash
make build
ORBIT_DEMO_DIR="$(mktemp -d /tmp/orbit-mvp.XXXXXX)"
export ORBIT_OPERATIONS_DB="$ORBIT_DEMO_DIR/orbit.sqlite"
export ORBIT_SESSION_SECRET="$(openssl rand -hex 32)"
export ORBIT_ALLOWED_ORIGINS="http://127.0.0.1:8000"
export ORBIT_SECURE_COOKIE=0
.venv/bin/python -m tools.orbit init --username demo
.venv/bin/python -m tools.orbit seed --username demo --showcase --communications
.venv/bin/uvicorn continuum.bootstrap:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open `http://127.0.0.1:8000/operations` and sign in as `demo` with the password you chose. Keep the same terminal environment to restart against the same database. The seed adds 24 cases per workspace across four weeks ending March 3, 2025 UTC. The optional Meridian communications are synthetic records with a human review candidate.

## Four-minute demo

| Time | What to show |
| --- | --- |
| 0:00–0:40 | Select **Synthetic · Meridian Client Services Showcase** and the **Client delivery** process. The dashboard shows 24 observed cases and 23 completed. Open **Organization**, then **Ownership** to show the team and Avery Morgan’s configured approval authority. |
| 0:40–1:20 | Open **SOP library → Client delivery operating procedure**. Show the standard workflow, quality review and the expedited route. In **Processes**, compare the most common observed route with the approved procedure. Client approval leads the waiting analysis with 435 accumulated minutes and an 80-minute 90th percentile. |
| 1:20–2:10 | In **Case explorer**, open **DEL-101** for a delayed approval and **DEL-102** for an authorized alternative. In **Investigations**, open the existing quality-review investigation for **DEL-403**. Show its owner, hypothesis and a recorded source excerpt. **DEL-404** shows repeated execution and a rework finding. |
| 2:10–2:55 | In **Targets**, inspect **Weekly completion target** and click **Evaluate against evidence**. The target is 8, the modeled achievable level is 6 under the stated assumptions, and the actual result is 5. In **Optimization**, evaluate **Reduce approval queue waiting**. The modeled 25% reduction is 108.75 eligible case-waiting minutes, with a potential control conflict flagged for review. |
| 2:55–4:00 | Ask the **Operational analyst** “Which mandatory controls are missing?” and open a supporting event. If time allows, ask “Where are the biggest bottlenecks?” or switch to **Northstar Technology Operations** for the missing responsible executor. **Cedar Procurement** shows USD 5,000 approval limits and an over-limit case, **PO-405**. |

## Critical fixes and verification

- Cancellation, withdrawal, revoked sessions and changed inputs are checked before atomic publication. Two-connection tests cover import and analysis publication races and lease recovery.
- Reassessment keeps finding history. Ownership remediation resolves the previous active finding and an older cutoff cannot reopen it.
- Improvement proposals require a valid activity from an approved SOP. The model limits calculations to eligible case waiting and reports potential control conflicts or insufficient information.
- Process filtering follows assignment scope and finding-to-investigation relationships. Browser assertions cover both views under a selected process.
- Operational OAuth can start and complete with an ORBIT session. Gmail, Slack and Jira callback regressions exercise fixture responses. Legacy Continuum browser regressions also ran.
- The CSV, XLSX and JSON regression imports the same lifecycle, preserves its route authorization and independently checks 30 elapsed, 20 processing and 10 waiting minutes. The showcase regression checks alternative routes, missing controls, rework, delays, tenant isolation and target and scenario arithmetic across all three workflows.

## Verification commands

```bash
make check check-contracts
.venv/bin/python -m pytest -q
make build
npx playwright install chromium
ORBIT_CAPTURE_MVP=1 make test-e2e
```

See the final execution results and Git status below. The browser capture command launches the built application in an isolated fixture environment and writes the 13 screenshots under `output/orbit-mvp/screenshots/`. Open `output/orbit-mvp/index.html` for the gallery.

## Known limitations

- An authorized PS-03 participant workbook was unavailable. Import and calculation results use synthetic fixtures and the fixture-specific schemas.
- Live Gmail, Slack and Jira retrieval remains unverified. Integrations show their real unconfigured state during the offline demo.
- Analyst intent matching supports a bounded set of operational questions. Waiting-time savings are hypothetical changes in case elapsed time. Capacity uses explicit assumptions, and scenario estimates require review before applying an operational change.
- The readiness assessment covers a locally hosted MVP. Enterprise deployment, scale and security certification were outside the hackathon acceptance scope.

## Final results and Git status

| Check | Result |
| --- | --- |
| Python unit and integration suite | 257 passed. Starlette emitted one TestClient deprecation warning. |
| Playwright against the packaged application | 23 passed, including the fresh organization workflow, the three-domain showcase and Continuum regression tests. |
| Production frontend build | Passed in the Playwright web-server startup. Vite reported dependency-level Lucide module-directive warnings. |
| Ruff, mypy, TypeScript, Prettier and OpenAPI contract | Passed. |
| Standalone launch | Loaded the packaged UI, signed in, seeded twice and verified 23 completed cases per workspace in an isolated temporary database. |
| Screenshot and mobile verification | 13 runtime captures inspected. The mobile dashboard fit a 390-pixel viewport. |

The MVP was verified on `feat/orbit-operational-intelligence`, based on `0ce65d9`. The demo archive is `output/orbit-mvp/ORBIT_MVP_Demo_Bundle.zip`.
