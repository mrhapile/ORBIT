# G3 Authentication and authorized API

## Local setup

Run from the repository root after G1 ingestion:

```sh
make bootstrap
make provision-demo
make api
```

Provisioning generates isolated Staff, Manager and External accounts and a
random session signing secret. The two generated files are ignored by Git
and have mode 0600:

- `.env.local`: signing secret, salted password hashes, origin and cookie settings.
- `data/raw/demo-credentials.json`: local-only demo usernames and passwords.

The usernames are `staff`, `manager` and `external`. Provisioning refuses
to overwrite existing files. Never commit these files, paste their contents
into logs, or bundle them into the frontend. The G4 sign-in workflow is
available in the browser; see the [frontend runbook](frontend.md).

## Endpoints

Base path: `/api/v1`. All timestamps are supplied as ISO instants with an
explicit offset, or workbook-style IST timestamps.

| Method / route | Inputs | Outcome |
|---|---|---|
| GET /live | none | process status |
| GET /ready | none | snapshot availability |
| POST /session | username, password | authenticated identity and cookie |
| GET /session | cookie | current username and role |
| DELETE /session | cookie | revoke session and expire cookie |
| GET /projects | as_of | authorized projects |
| POST /query | question, as_of, optional project_id and topic | structured decision answer |
| GET /history | project_id, topic, as_of, offset, limit | visible historical versions |
| GET /decisions | project_id, as_of | approved decision catalog, with unresolved conflicts and redacted rationale |
| GET /sources/{source_id} | project_id, as_of | authorized source preview |
| GET /graph/{project_id} | as_of | authorized nodes and edges |

The authentication cookie is sent automatically by same-origin browsers.
Session mutation and query POST require an exact configured Origin. GET
requests reject a mismatching Origin when one is provided. No CORS grants
are configured. The account role comes exclusively from the server.

Knowledge responses contain `Cache-Control: private, no-store` and a request
ID. Invalid input returns a generic 422 without echoing submitted values;
unauthenticated requests return 401. A direct unavailable resource returns
the same 404 for missing, restricted, wrong-project or future evidence.
The query route returns its structured unavailable state with no disclosed
evidence or project details. Snapshot failures return generic 503.

## Session and request safeguards

Passwords are salted and hashed with PBKDF2-HMAC-SHA256 (600,000 iterations).
Sessions use random IDs signed with HMAC-SHA256, stored server-side and
revoked on logout or successful account switching. The session cookie is
HttpOnly, SameSite Strict, scoped to /api/v1, and expires after one hour by
default. Hosted use requires Secure cookies and HTTPS origins.

The single-process demo permits 10 login attempts per minute per client
address, 120 globally, 4 concurrent password verifications, 120 authenticated
knowledge requests per account per minute and 8 concurrent knowledge reads.
The API rejects request bodies larger than 16 KiB; history pages allow up to
50 versions, graph results at most 200 nodes and 500 edges, and source
excerpts up to 2,000 characters.

Sessions are intentionally memory-backed: restart, redeploy or worker
replacement revokes them. Use one worker for the demo. Distributed session
storage, production SSO, account lifecycle management and multi-instance
rate limiting are future production requirements.

## Evidence policy

Staff see Internal records; Managers see Internal and Restricted; External
see none. The actual policy rows are loaded from the snapshot. The query
resolver examines trusted approval-chain metadata to prevent a restricted
head from making a stale visible predecessor appear current.

Source previews and graph labels are conservative for mixed-visibility
projects. A visible source may have its excerpt suppressed when it references
unknown, future, cross-project or unauthorized records. A visible revision
with a hidden predecessor cannot disclose the predecessor or its previous
value/rationale. Explicit source references are also checked in derived
decision values and meeting text. Graph edges require visible evidence and
both visible endpoints. Undated task records are excluded from as-of source
and graph views because the workbook lacks task availability timestamps.

This is policy enforcement for the participant data model. Arbitrary
unmarked sensitive prose would require additional classification and
review in a real enterprise. The frontend must render source text literally.

## Hosted configuration

Use the host's protected environment variables instead of uploading local
credential files. Required values:

- `CONTINUUM_REQUIRE_AUTH=1`
- `CONTINUUM_SESSION_SECRET`: at least 32 bytes in hexadecimal.
- `CONTINUUM_DEMO_ACCOUNTS`: JSON mapping usernames to role, salt and digest.
- `CONTINUUM_ALLOWED_ORIGINS`: exact HTTPS application origin(s).
- `CONTINUUM_SECURE_COOKIE=1`
- `CONTINUUM_SESSION_TTL=3600`

Use a separate credential set for shared hosting. When authentication is
required, incomplete or malformed configuration prevents application startup.
If no authentication settings are supplied, the development app starts in
health-only mode; protected endpoints return 503. Hosted secure configuration
disables the public OpenAPI documentation endpoints.

Run Uvicorn with `--no-access-log --log-config deploy/logging.json` (the local
Make target does this). Application logging records request ID, static route template, HTTP status
and elapsed time; never log raw request URLs, bodies, credentials or cookies.

## Verification

```sh
make check
make test
make verify-practice WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
make verify-history WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
make verify-api WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
```

The API matrix independently tests all three roles against all 20 projects
using query, source, decision catalog, history and graph routes. It additionally checks sign-in,
project discovery and the 14 official practice inputs.

Observed G3 verification: 80 automated tests and 260/260 authenticated API
checks against the participant dataset passed. A separate live loopback HTTP
smoke test verified startup, authentication, source access and logout.
