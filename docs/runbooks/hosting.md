# G8 — Render Free deployment (prepared, not deployed)

## Prerequisites and cost guard

Confirm that the hackathon permits hosting the supplied synthetic participant
dataset with Render before any upload. The protected snapshot includes all
visibility levels; application authorization does not make an unauthorized
transfer permissible. Do not commit or publish it in a container registry.

Use one Free web service in Singapore with a single instance, no database,
no disk, no paid inference service, no paid workspace plan or add-ons.
Check the workspace's actual included usage before deploying. Render's
[Free tier](https://render.com/docs/free) currently provides 750 free instance
hours per workspace/month, spins down after 15 idle minutes and can take
about a minute to start again. Bandwidth/build limits also apply. Do not
add a payment method or accept paid compute; with no payment method Render
can suspend usage rather than charge overage. If a free-only configuration
cannot be confirmed, use the verified offline archive.

## 1. Prepare the private snapshot locally

```sh
.venv/bin/python -m tools.prepare_hosted snapshot \
  ../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx
```

This writes a mode-0600 plaintext Base64 file named `continuum-snapshot.b64`
and `snapshot.env` containing its two fingerprints, in an ignored timestamped
directory under `deploy-private/`. The observed encoded size is 693,592 bytes,
below the 1 MB combined [Render secret file limit](https://render.com/docs/configure-environment-variables#secret-files).
Base64 is **not encryption**; treat the file as private data. The code never
uploads it. The Docker ignore rules exclude this file even if the provider
places a secret in the build context. Do not copy it into a Docker layer.

## 2. Create the service

After confirming the dataset authorization and Free allowance, use the
[Render dashboard](https://dashboard.render.com) to create one Git-backed
Web Service linked to the private repository and `main` branch. Alternatively,
use `render.yaml` as a Blueprint. Use Docker, Free, Singapore, health-check
path `/api/v1/ready`, auto-deploy off, and the default `Dockerfile` **hosted**
target (do not select the local-release target). The default target includes
no snapshot or credentials and does not need the local generated inputs.

Copy the exact assigned `https://...onrender.com` origin, without a trailing
slash. Generate independent hosted demo credentials:

```sh
.venv/bin/python -m tools.prepare_hosted accounts https://YOUR-SERVICE.onrender.com
```

Import the generated `.env.hosted` and `snapshot.env` values into the service's
protected Environment settings. Do not upload `hosted-credentials.json`: it
contains plaintext demo account passwords for local use when signing in.
Never reuse the laptop's `.env.local` or account passwords for hosting.
Add a Secret File named exactly `continuum-snapshot.b64` containing the
locally prepared Base64 snapshot. Keep `CONTINUUM_HOSTED=1`,
`CONTINUUM_REQUIRE_AUTH=1`, `CONTINUUM_SECURE_COOKIE=1`; do not enable
`CONTINUUM_LOCAL_CONTAINER`. Render supplies the port. See the official
[Docker](https://render.com/docs/docker) and [web service](https://render.com/docs/web-services)
instructions.

Deploy manually when both the secret file and required env variables are
configured. Startup fails closed if configuration or snapshot validation fails.
The server restores the database in a private ephemeral directory, validates
byte and workbook SHA-256, checks SQLite integrity and enables read-only mode.
It repeats restoration after every restart. There is no need for a paid disk
or external database. Session cookies are Secure, HttpOnly and SameSite Strict.

## 3. Verify the deployed URL

Only after actual deployment and user confirmation of the destination, run:

```sh
.venv/bin/python -m tools.verify_hosted https://YOUR-SERVICE.onrender.com \
  --credentials deploy-private/accounts-<timestamp>/hosted-credentials.json \
  --workbook-sha256 <workbook_sha256>
```

This sends only the separately provisioned hosted credentials to the explicitly
specified HTTPS Render origin, never follows redirects, checks public readiness,
disabled API docs, anonymous denial, all three role sessions, secure cookie
flags, query, catalog, timeline, graph, source access and logout. Record the
URL, deployed revision, snapshot fingerprint, readiness duration and results.
Run existing Playwright scenarios against the deployed URL if permitted. Wait
for normal idle spin-down, then measure cold readiness again. Restart or
redeploy manually and verify old sessions are invalid and the same snapshot
is restored. Test rollback to a previously checked deployment only after
one exists; Render Free rollback history is limited.

## Status

Local snapshot preparation and secure hosted restoration tests passed. No
provider service was created, no snapshot was uploaded, no credentials were
transferred and no billing action was taken. The private GitHub Actions result
and actual Render build, service, HTTPS smoke, cold start and rollback gates
remain pending. The already verified local archive is ready for a jury demo.
