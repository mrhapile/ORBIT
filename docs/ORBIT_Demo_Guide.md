# ORBIT local development and demonstration

## Install pinned dependencies

Run from the repository root using Python 3.14.5 and Node 24.11.0. The current shell defaults differ, so select the runtimes explicitly:

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
npx --yes --package=node@24.11.0 -c 'npm ci'
```

No dependency versions were upgraded for ORBIT. Node 24.11.0 is available through the pinned npx invocation used during verification.

## Provision, migrate and seed

```sh
.venv/bin/python -m tools.orbit init --write-local-config
.venv/bin/python -m tools.orbit seed
npx --yes --package=node@24.11.0 -c 'make build'
make api
```

`init` prompts for a 12–128 character password, applies additive operational migrations and writes a random signing secret into ignored `.env.local` with restrictive permissions. Set `ORBIT_INITIAL_PASSWORD` through a protected environment for noninteractive provisioning. Do not put real passwords in shell history. Existing operational configuration is preserved.

Open [the organizational workspace](http://127.0.0.1:8000/operations). For Vite development, run `npx --yes --package=node@24.11.0 -c 'make web'` separately and use [the development workspace](http://127.0.0.1:5173/operations).

For this implementation session, a local owner and three demo organizations have already been created. The generated local password is in ignored `data/operations/local-credentials.json`; it is not included in Git or the public documentation.

Migrations are applied when opening the operational repository. The immutable snapshot is never migrated by operational startup. `make orbit-worker` processes one eligible queued job; the API lifespan normally runs one bounded worker automatically.

## Demonstration

Select one of the explicitly synthetic workspaces:

- Meridian Services: Client delivery.
- Northstar Technology: Incident response.
- Cedar Administration: Procure to pay.

Each contains a configured steward, formal assignments, approved active SOP, three cases, lifecycle evidence, missing-control findings, target and conditional scenario. Repeated `seed` calls preserve existing demo workspaces.

The synthetic clock starts shortly after recorded SOP approval, and seed analysis uses an explicit later cutoff. The fixtures deliberately include future synthetic timestamps; they are fictional records, not claims about real completed work. A current-time reanalysis can therefore differ until that synthetic window elapses.

1. Inspect Organization and its relationship map. Select a person or process to inspect configured relationships.
2. Inspect Ownership, validate coverage and review dated assignments.
3. Open the SOP library, inspect the active version and its history. Changes require a new draft.
4. Open Case explorer to inspect lifecycle timelines and raw source evidence.
5. Open Investigations to distinguish confirmed missing controls from other assessments and assign a resolution owner.
6. Open Targets and evaluate actual versus target; the deliberately small sample should return insufficient capacity data.
7. Open Optimization and evaluate the conditional waiting reduction. This is not labor or guaranteed financial savings.
8. Use Operational analyst to retrieve a cited case/finding or the authorized overview without a model.
9. Create a second organization or switch workspaces to verify isolated records and cleared prior UI state.

For new imports: register a source with explicit retention/visibility, create people and a process, assign accountability and business approval authority, create/review/approve an SOP, then preview and confirm the dataset. Approving a procedure after a historical case began does not retroactively bind that case.

The complete browser acceptance test creates an organization, person, assignments, approved SOP, source and dataset, runs analysis, inspects evidence and findings, opens an investigation, evaluates a scenario, queries the analyst and logs out.

## Back up and restore

```sh
.venv/bin/python -m tools.orbit backup --backup data/operations/manual-backup.sqlite
# Stop the server before restoring; destination must not already exist.
.venv/bin/python -m tools.orbit restore --backup data/operations/manual-backup.sqlite --database data/operations/restored.sqlite
```

Backup uses SQLite's consistent online backup API, including committed WAL contents. Restore checks integrity and refuses an existing destination. Point `ORBIT_OPERATIONS_DB` at the restored file after verification; retain the original database and signing-secret configuration. A local roundtrip was executed and restored three organizations with integrity `ok`.

## Verification

```sh
make check
make test
npx --yes --package=node@24.11.0 -c 'make build && make check-contracts && make test-e2e'
```

Use the pinned Node wrapper for `make check` too when Node 24 is not the shell default. The test report records actual results and unavailable external checks.

## Deployment

Use one API instance/worker with a durable writable directory for `ORBIT_OPERATIONS_DB`. Supply a separate random `ORBIT_SESSION_SECRET`, explicit HTTPS `ORBIT_ALLOWED_ORIGINS`, and `ORBIT_SECURE_COOKIE=1` from protected deployment configuration. Keep backups outside ephemeral storage. Operational cookies cannot authorize legacy routes.

An additive Docker target is available:

```sh
docker build --target operations -t orbit:local .
```

The target runs the operational API without a legacy snapshot and uses operational readiness. Mount a persistent volume at `/app/data/operations`, provision its user, and supply ORBIT configuration through protected environment/secrets. Container execution was not verified because Docker is unavailable on this host. Existing hosted/local-release targets continue to use their legacy snapshot requirements; do not deploy the operational database to an ephemeral free-tier filesystem.
