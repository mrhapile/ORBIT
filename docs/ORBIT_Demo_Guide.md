# ORBIT operations runbook

Use the [submission setup](../README.md#run-the-showcase) to install dependencies, provision an isolated database, and start the packaged application. The [four-minute demo script](ORBIT_MVP_Demo_Script.md) uses the three organizations created by `seed --showcase`. The [final report](ORBIT_MVP_Final_Report.md) records the verification results.

## Develop and import data

For frontend development, configure and provision ORBIT using the README, then start the API with `make api` and the frontend with `make web` in a separate terminal. Use Node 24.11.0. The Vite proxy expects the API on loopback port 8000. Include `http://127.0.0.1:5173` in `ORBIT_ALLOWED_ORIGINS` and open [the development workspace](http://127.0.0.1:5173/operations). If a local `.env.local` file is used, keep it out of version control.

To import a new process, create people and a process, assign accountability and business approval authority, and approve an SOP. Register a source with explicit retention and visibility, then preview and confirm the dataset. A SOP approved after a case opened does not retroactively govern that case.

The API lifespan runs a bounded job worker. For a manually managed local worker, `make orbit-worker` processes one eligible queued job using the configured database.

## Back up and restore

Use a protected directory outside the checkout. Set `ORBIT_BACKUP_DIR` to that directory before running these commands. Each target filename must be new.

```sh
.venv/bin/python -m tools.orbit backup --backup "$ORBIT_BACKUP_DIR/orbit.sqlite"
```

Stop the API before restoring. Verify the restored database and point `ORBIT_OPERATIONS_DB` at the chosen copy before restarting.

```sh
.venv/bin/python -m tools.orbit restore --backup "$ORBIT_BACKUP_DIR/orbit.sqlite" --database "$ORBIT_BACKUP_DIR/orbit-restored.sqlite"
```

The backup uses SQLite's online backup API. Restore checks database integrity and refuses an existing destination.

## Single-instance hosting

1. Build the frontend and install the API using the README commands. Provision an account on a writable persistent volume. The account initializer can read `ORBIT_INITIAL_PASSWORD` from protected environment configuration if a terminal prompt is unavailable.
2. Run the packaged server with one Uvicorn worker and a durable `ORBIT_OPERATIONS_DB`. Behind a same-host HTTPS proxy, the API may bind to loopback. Set `ORBIT_ALLOWED_ORIGINS` to the public HTTPS origin without a path, set `ORBIT_SECURE_COOKIE=1`, and provide a protected `ORBIT_SESSION_SECRET`.
3. Set readiness to `/api/v1/operations/ready`, verify sign-in and data access through the proxy, and keep backups on separate storage. Continuum's legacy readiness checks a different database.

## Optional ORBIT container

The repository defines an `operations` target that starts the operational API with one worker on port 8000. ORBIT-specific container execution and hosted deployment are outside the verified submission path.

```sh
docker build --target operations -t orbit:mvp .
```

Provision the database first from the repository, using the initializer described in the README. Set `ORBIT_DEPLOY_DATA` to its absolute parent directory. The directory and SQLite files must be writable by the container user (UID 10001 on Linux). Use the basename `orbit.sqlite` and supply the public origin and secret through protected environment configuration.

```sh
docker run --rm --name orbit \
  --mount "type=bind,source=$ORBIT_DEPLOY_DATA,target=/app/data/operations" \
  -p 127.0.0.1:8000:8000 \
  -e ORBIT_OPERATIONS_DB=/app/data/operations/orbit.sqlite \
  -e ORBIT_SESSION_SECRET -e ORBIT_ALLOWED_ORIGINS -e ORBIT_SECURE_COOKIE \
  orbit:mvp
```

For a loopback-only demonstration, use the HTTP origin and cookie settings in the README. For an HTTPS proxy, use the hosted settings above. The `local-release` and `hosted` Docker targets described in the [Continuum release runbook](runbooks/release.md) serve the legacy snapshot.
