# ORBIT

ORBIT is a hackathon MVP for organizational observability and operational intelligence. It lets teams compare an approved procedure with recorded work, investigate discrepancies using source evidence, and evaluate conditional improvements. The synthetic showcase runs locally without a participant workbook, provider credentials, or an external language model.

![ORBIT executive dashboard with a synthetic client-delivery dataset](output/orbit-mvp/screenshots/01-executive-dashboard.png)

## What it does

- Creates organization workspaces with people, units, process ownership, approval authority, and scoped access.
- Reviews and versions SOPs, including mandatory controls and approved alternative routes.
- Previews and imports supported CSV, XLSX, and JSON lifecycle data. Reconstructs case timelines and calculates stage waiting and process variants.
- Links deviations, rework, and missing-control findings to evidence and investigations. Preserves finding history after reassessment.
- Compares targets with actual results and modeled capacity. Evaluates conditional waiting-time scenarios and flags potential control conflicts.
- Answers supported natural-language questions through deterministic intent matching and authorized operational evidence.

## Architecture

React, TypeScript, and Vite provide the browser workspace. FastAPI serves the built frontend and the operational API. Python domain services calculate conformance and metrics. A separate SQLite database stores organization data, evidence, and durable import and analysis jobs. The API starts one embedded worker. Continuum Decision Intelligence uses its own authentication and read-only snapshot.

See the [architecture and runtime boundaries](docs/ORBIT_Architecture.md), [data model](docs/ORBIT_Data_Model.md), and [operational contracts](docs/ORBIT_Operational_Contracts.md).

## Run the showcase

Install Git, Python **3.14.5** (`python3.14`), Node.js **24.11.0** with npm and npx, Make, and OpenSSL. The pinned npx wrapper also works when a different Node version is on your path. Installing dependencies and Chromium requires network access. The seeded demo runs without external services after setup.

Run from the repository root.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
npx --yes --package=node@24.11.0 -c 'npm ci && make build'
```

Create an isolated database and choose a demo password when prompted. Set `ORBIT_PORT` before running this block if port 8000 is in use.

```sh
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

Open [ORBIT at http://127.0.0.1:8000/operations](http://127.0.0.1:8000/operations), or substitute the port you set. Sign in as `demo` with the password you chose. To restart against the same database, rerun the Uvicorn command in the configured shell or restore those environment values from private storage.

| Synthetic workspace | Process | What to show |
| --- | --- | --- |
| Meridian Client Services Showcase | Client delivery | Delayed approval, an approved expedited route, and a missing quality control |
| Northstar Technology Operations Showcase | Incident response | A missing responsible executor |
| Cedar Procurement Showcase | Procure to pay | Dated approval authority, USD 5,000 limits, and an over-limit case |

Each workspace contains 24 cases across four historical weeks. The showcase seed can be run again in the same database without duplicating its workspaces. Omit `--communications` to skip the optional Meridian evidence and review fixture. To start with an empty workspace, provision the account and skip the seed command. Follow the [four-minute demo script](docs/ORBIT_MVP_Demo_Script.md).

## Environment configuration

| Variable | Purpose |
| --- | --- |
| `ORBIT_OPERATIONS_DB` | SQLite database path. The API needs a writable parent directory for SQLite sidecar files. Provisioning applies the operational migrations. |
| `ORBIT_SESSION_SECRET` | Hex-encoded signing secret of at least 32 bytes. Generate it locally and keep it in protected configuration. |
| `ORBIT_ALLOWED_ORIGINS` | Comma-separated browser origins with scheme and port, without a path. |
| `ORBIT_SECURE_COOKIE` | Defaults to `1` for HTTPS. Use `0` only for the loopback HTTP demo. |
| `ORBIT_INITIAL_PASSWORD` | Optional protected input to the provisioning command for noninteractive use. Interactive setup prompts for a password. |

## Verification

Run the browser suite in a disposable checkout if you want to keep the checked-in screenshots unchanged. The capture flag runs the showcase test and regenerates its 13 images. The Playwright fixture server uses loopback port 8765 and isolated synthetic databases.

```sh
npx --yes --package=node@24.11.0 -c 'make check check-contracts'
.venv/bin/python -m pytest -q
npx --yes --package=node@24.11.0 -c 'node_modules/.bin/playwright install chromium && ORBIT_CAPTURE_MVP=1 make test-e2e'
```

The submission verification passed **257 Python tests** and **23 Playwright tests**, including the showcase capture test and Continuum regression flows. The production frontend build, lint, type checks, and OpenAPI contract check also passed. See the [final MVP report](docs/ORBIT_MVP_Final_Report.md) for scope and findings.

## Screenshots and submission materials

All 13 screenshots were captured from the running application using explicitly synthetic data. Download the [sanitized demo bundle](output/orbit-mvp/ORBIT_MVP_Demo_Bundle.zip), extract it, and open `index.html` locally to view the gallery.

| Workflow | Runtime screenshots |
| --- | --- |
| Organization | [Dashboard](output/orbit-mvp/screenshots/01-executive-dashboard.png) · [Organization explorer](output/orbit-mvp/screenshots/02-organization-explorer.png) · [Ownership](output/orbit-mvp/screenshots/03-ownership-and-authority.png) |
| Process analysis | [SOP workflow](output/orbit-mvp/screenshots/04-sop-workflow.png) · [Intended and actual](output/orbit-mvp/screenshots/05-intended-versus-actual.png) · [Bottlenecks](output/orbit-mvp/screenshots/06-bottleneck-analysis.png) · [Case timeline](output/orbit-mvp/screenshots/07-case-timeline.png) |
| Decisions | [Investigation](output/orbit-mvp/screenshots/08-investigation-and-evidence.png) · [Targets](output/orbit-mvp/screenshots/09-target-intelligence.png) · [Optimization](output/orbit-mvp/screenshots/10-optimization-scenario.png) · [Operational Analyst](output/orbit-mvp/screenshots/11-operational-analyst.png) |
| Other views | [Integrations](output/orbit-mvp/screenshots/12-integrations.png) · [Mobile dashboard](output/orbit-mvp/screenshots/13-mobile-dashboard.png) |

## Deployment

The verified submission path is the single-instance packaged server above. For a hosted evaluation, provision the account on persistent writable storage, run one Uvicorn worker, and put it behind an HTTPS reverse proxy. Set the explicit public origin and `ORBIT_SECURE_COOKIE=1` through protected configuration. Use `/api/v1/operations/ready` for the operational readiness probe. See the [operations runbook](docs/ORBIT_Demo_Guide.md) for the optional Docker target, volume setup, and backup and restore commands.

## Limitations

- The evidence and arithmetic checks used synthetic fixtures. An authorized PS-03 participant workbook was unavailable.
- Gmail, Slack, and Jira authorization was exercised with fixture responses. Live provider retrieval remains unverified.
- Analyst questions use supported intents. Capacity and optimization outputs depend on explicit assumptions, selected cases, available data, and control review.
- The submission verifies a local MVP. ORBIT-specific container execution, hosted operation, multi-instance scaling, and production readiness remain unverified.

Continuum remains available at `/login` and `/app` when separately configured. Its workbook import, accounts, and release process are documented in the [ingestion](docs/runbooks/ingestion.md), [authentication](docs/runbooks/authentication.md), [offline release](docs/runbooks/release.md), and [hosting](docs/runbooks/hosting.md) runbooks. ORBIT accounts are scoped to the operational workspace.
