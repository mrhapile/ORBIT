# ORBIT

Organizational observability and operational intelligence, with the original Continuum Decision Intelligence workspace preserved.

## Organizational workspace

ORBIT runs independently of the legacy participant workbook and without an external LLM. Create a local owner and optional synthetic demonstration organizations:

```sh
# After installing the pinned dependencies described below:
.venv/bin/python -m tools.orbit init --write-local-config
.venv/bin/python -m tools.orbit seed
make build
make api
```

Open [ORBIT](http://127.0.0.1:8000/operations). The provisioning command prompts for a password and appends operational configuration to the ignored local environment file. It never overwrites existing operational configuration. Seeding is explicit and creates only labeled synthetic organizations. See the [demo and run guide](docs/ORBIT_Demo_Guide.md), [architecture](docs/ORBIT_Architecture.md), [readiness matrix](docs/ORBIT_Implementation_Status.md), and [security limitations](docs/ORBIT_Security_Model.md).

The original Decision Intelligence application remains at `/app` with its own demo authentication and immutable snapshot; organizational accounts do not grant access.

## Getting started

Use Python 3.14.5, Node.js 24.11.0, npm and Make.

The API declares compatibility with Python >=3.12,<3.16. CI tests Python
3.14.5 and 3.15.2; other versions within the declared range are not currently
tested in CI.

```sh
make bootstrap
make check
make test
make build
make provision-demo
```

Run `make api` and `make web` in separate terminals, then open
http://127.0.0.1:5173. The development frontend proxies API requests to port
8000. After `make build`, the API also serves the packaged frontend at
http://127.0.0.1:8000.

The public landing page (`/`) includes interactive fictional examples, with no
workspace API requests. Open `/login` to sign in or `/app` to enter the workspace;
unauthenticated visitors are directed to sign-in.

The workspace includes optional session-scoped Gmail, Slack and Jira OAuth connection
pilots. See [connector setup and G10 Gmail evidence search](docs/runbooks/connectors.md).
The Gmail pilot can search a selected test label through a fresh transient index;
live messages are not added to approved decisions or sent to a model.

The foundation provides `/api/v1/live` and `/api/v1/ready`. Readiness returns
503 when the local snapshot is missing, corrupt or incompatible. The local
offline archive is verified; Docker execution and hosted deployment remain
unverified as of the latest repository update.

## Offline release (G7)

Build a portable archive on the target OS/architecture with Python 3.14.5:

```sh
make release WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
```

The ignored `release/` archive includes the compiled frontend, pinned runtime
wheels, application wheel and validated SQLite snapshot. It excludes raw
workbooks, local credentials, tests and evaluation oracles. Extract into a
private directory and use the bundled `launch.py`; installation requires no
network, Node, repository checkout or Docker. See the
[release runbook](docs/runbooks/release.md) for setup, account provisioning,
verification and the container gate.

## Run with Docker

Build the image from the repository root:

```sh
make prepare-release-snapshot WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
docker build --target local-release -t continuum .
```

The recipe includes the API, compiled frontend and validated read-only SQLite
snapshot, but not local credentials. After provisioning local demo accounts,
run the image with a loopback-only published port and a read-only filesystem:

```sh
set -a
. ./.env.local
set +a

docker run --rm --name continuum \
  --read-only --tmpfs /tmp \
  -p 127.0.0.1:8000:8000 \
  -e PORT=8000 -e CONTINUUM_LOCAL_CONTAINER=1 \
  -e CONTINUUM_REQUIRE_AUTH \
  -e CONTINUUM_SESSION_SECRET \
  -e CONTINUUM_DEMO_ACCOUNTS \
  -e CONTINUUM_ALLOWED_ORIGINS \
  -e CONTINUUM_SECURE_COOKIE \
  -e CONTINUUM_SESSION_TTL \
  continuum
```

Open http://127.0.0.1:8000. For hosted use, provide the authentication
environment variables described in the
[authentication runbook](docs/runbooks/authentication.md) through your
deployment platform; do not use the local demo credentials.
Do not enable `CONTINUUM_LOCAL_CONTAINER` on a hosted deployment. The image
uses the configured `PORT` and a readiness health check. Docker execution
has not yet been verified on a Docker-capable machine; the portable release
has been tested.

## Hosted prototype (G8)

The default Docker target (`hosted`) is configured for one Render Free web
service using `render.yaml`. Unlike the local target, it does not require the
snapshot in Git or in the image. A protected runtime secret file restores the
read-only snapshot after every startup, with both file and workbook hashes
verified. See the [hosting runbook](docs/runbooks/hosting.md) before uploading
any data or creating a service. No Render service has been created, and the
live deployment is not yet verified. See the hosting runbook for prerequisites
and remaining verification steps.

Local demo passwords are generated once into the ignored
`data/raw/demo-credentials.json` file. `make api` starts the authenticated API
using the ignored `.env.local` configuration. Open the app and sign in with
one of the local demo accounts to use the Ask Continuum workspace.

## Import the participant workbook (G1)

The workbook is intentionally excluded from version control. Supply its path:

```sh
make ingest WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
```

The offline importer validates the workbook, builds an immutable SQLite snapshot
at `data/snapshots/continuum.sqlite`, and prints its SHA-256, source counts,
decision version count and relationship count. Failed imports retain the last
valid snapshot. See [ingestion runbook](docs/runbooks/ingestion.md).

## Resolve decisions locally (G2)

```sh
.venv/bin/python tools/resolve/main.py 'Why did the release window change?' \
  --project P001 --viewer-role Staff --as-of '2026-08-12 09:00:00'
make verify-practice WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
```

The local harness uses the same trusted resolver as the authenticated API.
See the [resolution runbook](docs/runbooks/resolution.md).

## Authenticated API (G3)

The server owns all identity and role assignment. Query, project, history,
source and graph routes require an authenticated session. The API enforces
workbook visibility and the requested historical cutoff.

```sh
make verify-api WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
```

See the [authentication and API runbook](docs/runbooks/authentication.md) for
endpoint contracts, local credentials and hosted configuration.

## Employee workspace (G4)

The frontend supports sign-in, authorized project selection, as-of questions,
decision rationale, previous values and source previews. It uses generated
OpenAPI types and self-hosted fonts.

```sh
make check-contracts
npx playwright install chromium
make test-e2e
```

See the [frontend runbook](docs/runbooks/frontend.md) for browser testing
against synthetic fixtures and the real participant workbook.

## Integrated benchmark (G6)

```sh
make benchmark WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
```

The runner checks the released practice set, all projects and roles, independent
question variants and historical explorer boundaries. It writes timestamped JSON
and Markdown reports under ignored `eval/results/` and exits nonzero on failure
or incomplete coverage. For setup, full regression commands and latency scope,
see the [evaluation runbook](docs/runbooks/evaluation.md) and
[G6 evaluation report](docs/Continuum_G6_Evaluation_Report.md).

## Conversational workspace (expansion phase)

Open **Conversation** in the workspace, choose a project and as-of time,
ask a decision question, then ask a follow-up such as "What was the original
plan?" or "Why did it change?". Responses and citations come from the
permission-aware deterministic resolver. Gemini can classify unfamiliar
phrasing when a server-side key is configured and the user explicitly opts
in for that question. Local Ollama remains optional; no model is necessary
for offline mode.
See the [conversation runbook](docs/runbooks/conversation.md) for the
configuration, constraints and next connector/retrieval milestones.

## Repository

- `apps/api`: FastAPI, application services, domain and adapters.
- `apps/web`: React, TypeScript and shared design system.
- `tools/ingest` and `db/migrations`: workbook ingestion and SQLite schema.
- `tests` and `eval`: verification and benchmark evaluation.
- `deploy`: deployment definitions.
- `docs`: architecture, research and development roadmap.
- `data/raw` and `data/snapshots`: local-only data and generated snapshots.

See [architecture](docs/architecture.md), the [interface design system](docs/ui-design.md) and the [development roadmap](docs/Continuum_Development_Roadmap.pdf).
