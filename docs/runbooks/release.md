# G7 — Release, offline demo and container verification

## Release architecture

The release contains one FastAPI worker, an immutable validated SQLite snapshot
and compiled React assets, including fonts, from the same application origin.
There is no runtime dependency on an external model, remote database, Node.js
or CDN. Local credentials and session secrets are provided separately; sessions
are intentionally invalidated on restart. The challenge workbook contains the
records used in the demo; do not distribute the archive outside authorized
participants, because the SQLite file itself contains all visibility levels.

Two packaging paths coexist: a portable offline wheel archive for the demo
laptop, and a pinned Docker recipe for the hosted release. The local archive
is verified. The Docker build/smoke gate remains pending until a Docker-capable
runner executes it; CI has a synthetic fixture smoke job for that purpose.

## 1. Build the portable offline release

On the target platform using Python 3.14.5 and Node 24.11.0, with the separately
supplied participant workbook and a matching snapshot:

```sh
make bootstrap
make ingest WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
make release WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
```

The build validates the supplied workbook's SHA-256 against the snapshot
manifest, copies the immutable snapshot, compiles the frontend, downloads
the exactly pinned runtime wheels and builds the app wheel from runtime code
alone. It records the platform, Git revision/dirty flag, workbook hash and
SHA-256 of every payload file. An exclusive timestamped archive is written to
ignored `release/` with mode 0600. Preserve the archive checksum separately
and compare it before extraction. The manifest detects accidental modification,
not authenticity against an attacker who can replace both payload and manifest.

The wheel bundle is platform-specific: the tested archive is macOS arm64,
Python 3.14. The target needs matching system Python and a browser already
installed; build a separate archive for a different OS/architecture. A network
connection is needed to build/download wheels, not to install or run the bundle.

## 2. Start on another matching laptop, including offline

Copy the verified archive using an authorized private transfer. Extract into
a fresh private directory. For example (replace the archive name):

```sh
mkdir -m 700 continuum-demo
unzip continuum-<platform>-<timestamp>.zip -d continuum-demo
cd continuum-demo
python3.14 launch.py verify
python3.14 launch.py install
python3.14 launch.py provision --auth-dir ../continuum-private --port 8000
python3.14 launch.py run --env-file ../continuum-private/.env.local
```

Installation creates a fresh isolated environment, uses only the bundled
binary wheels with `pip --no-index`, runs `pip check` and marks the snapshot
read-only. The account provisioning action creates separate mode-0600 files
without replacing existing credentials. Keep `continuum-private` outside the
extracted payload, and open its `demo-credentials.json` locally to sign in as
Staff, Manager or External. Do not paste passwords or configuration into logs,
screenshots, Git or chat. Existing compatible local `.env.local` can be used
instead of provisioning a new one. The browser URL is `http://127.0.0.1:8000`.

Manifest verification runs before install, provision and startup. A tampered
or missing payload, incompatible platform, missing auth or invalid port stops
startup. Restart by pressing Ctrl-C and rerunning **run**, not **install**.
The snapshot persists; sign in again after restart. Do not expose the loopback
local account setup to the public internet. A hosted release must use HTTPS,
secure cookies and separate hosting secrets.

## 3. Reproduce the packaged smoke and performance tests

From the repository checkout, specify the generated archive:

```sh
.venv/bin/python -m tools.verify_release release/<archive>.zip --browser
```

On macOS, use `--network-isolated` for OS-enforced network-denied installation
and loopback-only runtime. This uses the system `sandbox-exec` tool and must
run outside any parent sandbox that prevents nested profiles; it does not
change the machine's networking settings. For installed Chrome, set
`PLAYWRIGHT_CHANNEL=chrome`.

```sh
PLAYWRIGHT_CHANNEL=chrome .venv/bin/python -m tools.verify_release \
  release/<archive>.zip --network-isolated --browser
```

The verifier extracts a separate temporary bundle, installs without network,
provisions disposable accounts in a separate temporary directory, chooses an
available loopback port, starts a packaged process, checks readiness and every
web asset, exercises all roles, measures 60 authenticated warm loopback HTTP
queries after five warmups and 16 queries with a four-worker client pool,
reads process RSS, checks historical and restricted results, restarts the
server, verifies old sessions are invalidated and the snapshot hash is
unchanged, then deliberately modifies only its temporary payload to establish
that manifest verification rejects it. With `--browser`, the five G5/G6 flows
also exercise the packaged UI, forbidding non-local page network requests.
The verifier stops only the process it starts and removes its temporary files.
It writes an ignored timestamped JSON summary next to the archive, with no
passwords, cookies, raw response text or participant records.

The [G7 release report](../Continuum_G7_Release_Report.md) records the observed
local results. Repeat these checks after a clean release commit and before the
jury demonstration. A literal rehearsal with Wi-Fi disconnected remains a
manual check; the automated local test denies network access to installation
and external runtime connections without changing Wi-Fi.

## 4. Docker build and smoke (pending execution)

Install/start a trusted Docker engine separately and run:

```sh
make prepare-release-snapshot WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
docker build --target local-release -t continuum:release .
.venv/bin/python -m tools.container_smoke smoke --image continuum:release
```

The preparation command writes only `release-input/continuum.sqlite` after
validating it against the workbook. The Dockerfile pins verified Docker Hub
manifest-list digests for Node 24.11.0 Alpine and Python 3.14.5 slim, installs
the runtime-only pinned lock, builds the compiled frontend, validates the
baked SQLite file and runs the app as UID 10001. It uses one worker, the
platform-supplied `PORT`, readiness health check and required auth configuration.
The image does not include workbook files, credentials or benchmark oracles.
The smoke tool generates disposable credentials and a uniquely named container,
publishes only a loopback port, tests a non-default internal port, a read-only
filesystem, non-root UID, readiness and an authenticated answer, and stops
its own container. For an ordinary local demo container see the README.

CI runs a separate `container-smoke` job against a synthetic fixture snapshot
created from the existing browser fixture. It never needs access to the
participant workbook or private accounts. Do not run the fixture preparation
command in an environment containing a prepared real release snapshot: the
tool intentionally refuses to overwrite it.

After a successful Docker verification, optionally save the locally built
image to a private archive with `docker save -o continuum-release.tar continuum:release`
and restore on a compatible engine with `docker load -i continuum-release.tar`.
Do not publish the participant snapshot/image to a public registry. G8 hosting
preparation is documented in the [hosting runbook](hosting.md). The provider
service and live verification remain pending.

## Recovery and gate

- If a hash or readiness check fails, do not start from that artifact. Import
  the original workbook, rebuild and reverify in a fresh directory.
- If the port is occupied, provision a separate private account configuration
  for an available loopback port; do not kill an unrelated process.
- If offline installation fails, rebuild the wheel bundle for that platform
  before the event. Do not attempt dependency downloads during the demo.
- If the hosted demo is unavailable, start the verified offline archive.
- The local offline path has passed. Docker image build/smoke and manual
  Wi-Fi-disconnected rehearsal remain unverified G7 gate items. G8 hosting
  configuration is prepared, but no live provider deployment is verified.
