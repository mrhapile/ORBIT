# ORBIT MVP final report

ORBIT is ready for a local hackathon demonstration with three isolated synthetic workspaces. The demonstration runs on the compiled React frontend and the FastAPI application with SQLite. It covers creating an organization, assigning authority, approving an SOP, importing records, reconstructing a workflow, investigating a finding and evaluating an improvement.

## Start the local demo

From the repository root, use Python 3.14.5, Node 24.11.0, Make, and OpenSSL. Install the locked dependencies and build the frontend if needed. The account initializer prompts for a password.

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
npx --yes --package=node@24.11.0 -c 'npm ci && make build'

ORBIT_PORT="${ORBIT_PORT:-8000}"
ORBIT_DEMO_DIR="$(mktemp -d "${TMPDIR:-/tmp}/orbit-mvp.XXXXXX")"
export ORBIT_OPERATIONS_DB="$ORBIT_DEMO_DIR/orbit.sqlite"
export ORBIT_SESSION_SECRET="$(openssl rand -hex 32)"
export ORBIT_ALLOWED_ORIGINS="http://127.0.0.1:$ORBIT_PORT"
export ORBIT_SECURE_COOKIE=0
.venv/bin/python -m tools.orbit init --username demo
.venv/bin/python -m tools.orbit seed --username demo --showcase --communications
.venv/bin/uvicorn continuum.bootstrap:app --host 127.0.0.1 --port "$ORBIT_PORT" --workers 1 --no-access-log --log-config deploy/logging.json
```

Open `http://127.0.0.1:8000/operations` and sign in as `demo` with the password you chose. Substitute your configured port if needed. Keep the same terminal environment to restart against the same database. The seed adds 24 cases per workspace across four weeks ending March 3, 2025 UTC. The optional Meridian communications are synthetic records with a human review candidate.

## Demo and architecture

The four-minute script starts in Meridian for client delivery, then shows where to find the incident response and procurement examples. [Demo script](ORBIT_MVP_Demo_Script.md) · [Architecture](ORBIT_Architecture.md)

## Critical fixes and verification

- Cancellation, withdrawal, revoked sessions and changed inputs are checked before atomic publication. Two-connection tests cover import and analysis publication races and lease recovery.
- Reassessment keeps finding history. Ownership remediation resolves the previous active finding and an older cutoff cannot reopen it.
- Improvement proposals require a valid activity from an approved SOP. The model limits calculations to eligible case waiting and reports potential control conflicts or insufficient information.
- Process filtering follows assignment scope and finding-to-investigation relationships. Browser assertions cover both views under a selected process.
- Operational OAuth can start and complete with an ORBIT session. Gmail, Slack and Jira callback regressions exercise fixture responses. Legacy Continuum browser regressions also ran.
- The CSV, XLSX and JSON regression imports the same lifecycle, preserves its route authorization and independently checks 30 elapsed, 20 processing and 10 waiting minutes. The showcase regression checks alternative routes, missing controls, rework, delays, tenant isolation and target and scenario arithmetic across all three workflows.

## Verification commands

```bash
npx --yes --package=node@24.11.0 -c 'make check check-contracts'
.venv/bin/python -m pytest -q
npx --yes --package=node@24.11.0 -c 'node_modules/.bin/playwright install chromium && ORBIT_CAPTURE_MVP=1 make test-e2e'
```

The capture command runs the built application against isolated test fixtures and writes 13 synthetic screenshots under `output/orbit-mvp/screenshots/`. Open `index.html` in the extracted bundle to browse the images locally.

## Known limitations

- An authorized PS-03 participant workbook was unavailable. Import and calculation results use synthetic fixtures and the fixture-specific schemas.
- Live Gmail, Slack and Jira retrieval remains unverified. Integrations show their real unconfigured state during the offline demo.
- Analyst intent matching supports a bounded set of operational questions. Waiting-time savings are hypothetical changes in case elapsed time. Capacity uses explicit assumptions, and scenario estimates require review before applying an operational change.
- The readiness assessment covers a locally hosted MVP. Enterprise deployment, scale and security certification were outside the hackathon acceptance scope.

## Submission verification

| Check | Result |
| --- | --- |
| Python unit and integration suite | 257 passed. Starlette emitted one TestClient deprecation warning. |
| Playwright against the packaged application | 23 passed, including the fresh organization workflow, the three-domain showcase and Continuum regression tests. |
| Production frontend build | Passed in the Playwright web-server startup. Vite reported dependency-level Lucide module-directive warnings. |
| Ruff, mypy, TypeScript, Prettier and OpenAPI contract | Passed. |
| Standalone launch | Loaded the packaged UI, signed in, seeded twice and verified 23 completed cases per workspace in an isolated temporary database. |
| Screenshot and mobile verification | 13 runtime captures generated. The mobile dashboard fit a 390-pixel viewport. |

The checks were rerun in a clean checkout of the feature branch at `a1a57b0` before this documentation update. The demo archive is `output/orbit-mvp/ORBIT_MVP_Demo_Bundle.zip`.
