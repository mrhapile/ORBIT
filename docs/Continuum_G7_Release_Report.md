# Continuum — G7 local release verification

- Date: 28 November 2026
- Local release and offline verification: **PASS**
- Docker build/runtime gate: **PENDING** (no Docker engine installed on the demo laptop)
- Baseline commit: `4c4e7f9`, with pending G7 changes

## Release artifact

| Property | Observed value |
|---|---|
| Archive | `release/continuum-darwin-arm64-20261128T120950382772Z.zip` |
| Size | Approximately 3.9 MiB |
| Platform | macOS arm64, Python 3.14 |
| SHA-256 | `1f18bf537336153b951d766e2dceec777cbfa2ba679c50d30fee5e87b95b3879` |
| Workbook SHA-256 | `43709d0442837785516b370bfe1bdb85c5325e53909cb5757bc765c1a6f4a132` |
| Verification report | `release/continuum-darwin-arm64-20261128T120950382772Z-verified-20261128T121027061488Z.json` |

The release is a self-contained application bundle, not a copied development
virtual environment. It includes the compiled React assets, fonts, the
application wheel, 17 version-pinned runtime dependency wheels, a validated
SQLite snapshot, safe logging configuration, a standalone launcher and a
per-file integrity manifest. It requires system Python of the matching
platform/minor version and a browser, but not Node, Docker, Git, a remote
database or live package installation.

The archive and extracted staging directory are private local artifacts, not
Git-tracked files. Raw workbooks, local account credentials and evaluation
oracles are excluded. Because the SQLite snapshot contains data across all
access levels, distribute the archive only to authorized teammates. The
application enforces role visibility when serving records; access to the
archive itself must be controlled separately.

## Observed verification results

| Check | Outcome |
|---|---|
| Python unit/integration tests | 100/100 |
| G6 integrated workbook benchmark | 678/678 |
| Fixture-backed Chrome scenarios | 14/14 |
| Packaged browser demo scenarios | 5/5 |
| Packaged release smoke checks | 36/36 |
| Ruff, mypy, TypeScript, Prettier and OpenAPI contract | Pass |
| Production frontend build | Pass |

The package was extracted into a fresh temporary directory. Dependencies were
installed with `pip --no-index` and macOS network access denied. The actual
packaged server ran with its outbound network access restricted to loopback;
the browser scenario suite blocked external page requests and observed zero.
This simulates unavailable internet without changing Wi-Fi settings.

The smoke checks include isolated account provisioning, read-only snapshot
mode, liveness/readiness, HTML and every compiled asset, unauthenticated
refusal, all three viewer roles, historical decision correctness, restricted
graph refusal, invalid time handling, session invalidation after restart,
re-login, byte-identical snapshot and rejection of deliberate tampering with
a temporary compiled asset. The packaged browser scenario suite exercises
the timeline, graph, mobile reflow, role switching and stale graph requests.

## Packaged runtime performance

Measurements were taken on the demo laptop (Darwin arm64, Python 3.14.5)
using actual authenticated HTTP requests to the extracted packaged server,
not in-process ASGI calls. One worker served localhost and the snapshot was
already warm. There were five excluded warm-up queries.

| Measurement | Samples | Median | p95 | Maximum |
|---|---:|---:|---:|---:|
| Warm sequential query | 60 | 3.832 ms | 4.160 ms | 4.351 ms |
| Four-worker concurrent client queries | 16 | 9.252 ms | 12.901 ms | 12.901 ms |

Observed server RSS after the sampled workload was 64.5 MiB. This is one
process RSS observation, not a peak, and excludes the browser/system Python
installer. The roadmap target of warm p95 below 1000 ms passed locally.
Network latency, hosted startup, container overhead and sustained multi-user
load have not been measured here. These values are not G8 hosted performance
claims.

## Docker and release boundaries

The revised Dockerfile uses verified Docker Hub manifest-list digests for
Node 24.11.0 Alpine and Python 3.14.5 slim (the latter matches the locally
tested runtime). It consumes the runtime lock and a locally generated,
validated snapshot input, explicitly excludes private and evaluation paths,
uses UID 10001, supports a platform-selected port and checks readiness.
The smoke tool exercises a read-only container filesystem, non-root UID,
non-default port and authenticated response. CI uses a synthetic fixture
snapshot; it does not receive the real workbook or any local credentials.

Docker is not installed on this workstation. The image has **not** been built
or run locally; no container health, memory, offline image or hosted smoke
result is claimed. Execute the Docker smoke job on a Docker-capable runner,
then build and validate the actual participant release image before G8. The
literal Wi-Fi-disconnected rehearsal is still a manual step, even though the
isolated offline bundle verification passed.

## Reproduce

Use the [release runbook](runbooks/release.md) for exact commands to construct
the bundle, provision demo credentials separately, install without internet,
launch the app, rerun the smoke and browser checks, and test the Docker image.
Rebuild from the clean G7 checkpoint commit before final freeze.
