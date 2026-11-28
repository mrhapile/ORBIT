# G4 Frontend and API integration

## Local development

Complete G1 ingestion and G3 local credential provisioning, then run:

```sh
make api
make web
```

Open http://127.0.0.1:5173. After `make build`, FastAPI also serves
the packaged app at http://127.0.0.1:8000. The built application requires
no external font or inference services.

The root route is the public product overview. The sign-in entry is `/login`;
`/app` opens the authenticated workspace. Landing examples are fictional and
make no API calls. Workspace browser regressions enter via `/login`.

Sign in with a local Staff, Manager or External account. Credentials are
in the ignored `data/raw/demo-credentials.json` file. The role is derived
from the session. The browser has no role selector or credential storage.

## G4 vertical slice

1. Sign in as Staff and select Atlas checkout.
2. Set the as-of time to 12 August 2026, 09:00 IST.
3. Ask for the approved release window and why it changed.
4. Verify Tuesday 10:00, the earlier Friday 18:00 value and the recorded reason.
5. Open D003 from the reason or evidence list. The right-side preview shows
   authorized metadata and verbatim source text.
6. Close the preview, change the time to 6 August 2026, 12:00 IST and ask
   again. The previous result clears immediately. Verify Friday 18:00 and
   D002, with no future meeting citation.
7. Sign out and verify the result and project information are removed.
   A Manager may access Restricted projects, while Staff cannot discover
   them. External may ask but receives the generic unavailable result.

The initial workflow shows the previous and active decision values inside
the answer. G5 adds dedicated decision exploration, a multi-version timeline and
graph screens, documented in the [explorer runbook](explorers.md).

## Design system

Source Sans 3 is self-hosted for headings and body text, IBM Plex Mono for
IDs and timestamps. The established light editorial palette uses #F6F8F7
canvas, #FFFFFF surfaces, #162C38 text and #12615A primary controls.
Approved, uncertain and unavailable states have descriptive labels and
distinct treatments. Desktop uses a project rail, flexible answer column
and optional evidence sidebar. Tablet collapses the project rail and opens
evidence in a dialog; mobile stacks the controls and uses a bottom sheet.

The source preview restores focus to the originating citation when closed.
It supports Escape and renders untrusted source text literally. Reduced
motion preferences are respected. Third-party font and package notices are
included in the built public licenses directory.

## API contract

After backend response models change, regenerate frontend types:

```sh
make contracts
make check-contracts
npm run format:web
make check
```

The generated schema is derived from the backend OpenAPI document and
should not be edited manually. The transport uses same-origin cookies and
no-store fetches. Account changes, logout and 401 responses remove
authenticated UI state. Cross-tab session changes revalidate identity.
Project/date/question changes cancel outstanding query and preview fetches;
obsolete responses cannot reopen a drawer or overwrite the current context.

## Browser verification

The browser test harness serves the production build with a temporary
synthetic workbook snapshot and test-only credentials. It does not require
the participant files or real local credentials, and uses a test-only
sign-in rate limit to support several rapid test cases.

```sh
npx playwright install chromium
make test-e2e
```

Alternatively, on a machine with Chrome installed:

```sh
PLAYWRIGHT_CHANNEL=chrome make test-e2e
```

To exercise the actual participant workbook, start the packaged application
with `make build` and `make api`, then run the core browser workflows:

```sh
PLAYWRIGHT_CHANNEL=chrome \
PLAYWRIGHT_EXISTING_URL=http://127.0.0.1:8000 \
CONTINUUM_E2E_CREDENTIALS=data/raw/demo-credentials.json \
node_modules/.bin/playwright test --grep 'Staff resolves Atlas|Manager data|mobile evidence'
```

The official-data mode authenticates through the local API without tracing
password inputs. Its browser assertions use the actual source IDs, values
and role permissions. The synthetic suite additionally exercises sign-in
errors, session revocation, delayed responses, cross-tab logout, preview
closure, retry and mobile focus restoration.

Observed G4 verification: 9/9 fixture browser tests and 3/3 official-workbook
browser workflows passed. The packaged application and Vite development
proxy both passed same-origin session and query smoke tests. Backend
regressions remained green (80 automated tests, 14 practice cases, 144
historical/access cases and 260 authenticated API checks).
