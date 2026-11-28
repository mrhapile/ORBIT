# G9 — Live connector authorization

Continuum's existing Excel ingestion continues to publish its validated read-only
snapshot. The new live connector boundary (`application/live_connectors.py`)
supports provider authorization separately from the workbook. Gmail, Slack and Jira
are supported authorization pilots. No live records have been imported into
decision resolution yet.

## Configure Gmail for local testing

1. In [Google Cloud Console](https://console.cloud.google.com/), choose or create a
   project dedicated to the demo. Enable the Gmail API.
2. Configure Google Auth Platform consent in testing mode. Add your own test
   account to the test user list. Do not use real organizational mail for a demo.
3. Create an OAuth client of type **Web application**. Register exactly
   `http://127.0.0.1:8000/api/v1/connectors/gmail/callback` as its authorized redirect URI.
4. Add the following to the existing ignored `.env.local`, retaining your current
   authentication and Gemini settings. Never commit the secret.

   ```dotenv
   CONTINUUM_GOOGLE_CLIENT_ID=<client-id>
   CONTINUUM_GOOGLE_CLIENT_SECRET=<client-secret>
   CONTINUUM_GOOGLE_REDIRECT_URI=http://127.0.0.1:8000/api/v1/connectors/gmail/callback
   ```

5. Ensure `CONTINUUM_ALLOWED_ORIGINS` contains `http://127.0.0.1:8000`.
   Build (`make build`), restart the API (`make api`), and open that exact origin.
6. Sign in as Staff or Manager, open Connectors, and select Connect Gmail. Google
   will ask for read-only Gmail consent; select your test user. On return, confirm
   the connected mailbox address. Disconnect to clear the local grant, or sign out.

See Google's [web-server OAuth documentation](https://developers.google.com/identity/protocols/oauth2/web-server)
and [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes).
Gmail read-only is a restricted scope. Public production distribution can require
Google verification and a security assessment; the testing configuration is not
approval to deploy unrestricted access to arbitrary accounts.

## Boundaries and current limitations

- The existing session remains `HttpOnly`, `SameSite=Strict`. A five-minute,
  callback-path-only `SameSite=Lax` transaction cookie, random state and S256 PKCE
  establish the separate handoff. Authorization is consumed once and bound to the
  original still-active session. Staff and Manager roles may connect; External may not.
- Tokens are held in bounded process memory, not sent to the frontend, stored in
  SQLite, persisted in environment files, or logged. Only account status and the
  Gmail profile email are exposed to the owning authenticated session.
- A sign-out, replacement login or explicit disconnect discards the local grant
  and cancels pending authorization. Disconnect does not revoke Google's account-wide
  authorization; use Google Account's third-party connections settings for that.
- Access expires at provider token expiry (at most one hour), session expiry or
  server restart. There is no offline access or refresh token request. This is a
  single-process prototype, not a durable multi-worker credential vault.
- G9 authorization only verifies account identity. G10 adds an explicit transient
  Gmail search described below; no background job, Gemini transfer or organizational
  evidence mutation occurs.
- For a hosted demo, use HTTPS, secure cookies and the exact hosted callback URI;
  add the deployed origin to allowed origins and supply credentials as protected secrets.
  Do not enable raw HTTP access logs containing callback query parameters.

## Configure Slack for local testing

Use a dedicated **test** workspace and a newly created Slack app, not your real
organization's data or an existing production integration.

1. Visit [Slack app management](https://api.slack.com/apps), choose Create New App
   → From scratch, name it `Continuum Local`, and select the test workspace.
2. Open **OAuth & Permissions**. Enable PKCE for the dedicated test app. Slack
   treats this as a one-way public-client configuration, so do not enable it on
   an existing production app without reviewing the implications.
3. Add the redirect URL `http://localhost:8000/api/v1/connectors/slack/callback`.
   Slack's PKCE localhost exception is intentional; `127.0.0.1` is not the
   supported local redirect in this adapter. Otherwise use HTTPS.
4. Under **User Token Scopes**, add only `channels:read` and `channels:history`.
   Do not add bot scopes, write scopes, private channel scopes or direct message
   scopes. No Slack client secret is required by this PKCE flow.
5. In **Basic Information → App Credentials**, copy the Client ID. Append to your
   ignored `.env.local`:

   ```dotenv
   CONTINUUM_SLACK_CLIENT_ID=<slack-client-id>
   CONTINUUM_SLACK_REDIRECT_URI=http://localhost:8000/api/v1/connectors/slack/callback
   ```

6. Add `http://localhost:8000` to `CONTINUUM_ALLOWED_ORIGINS` without removing
   your existing allowed local origin. To test Gmail and Slack in a single
   session, also register `http://localhost:8000/api/v1/connectors/gmail/callback`
   with Google and set `CONTINUUM_GOOGLE_REDIRECT_URI` to that exact URI.
   Otherwise test the providers separately from their configured origins.
7. Run `make build`, restart `make api`, and open `http://localhost:8000`.
   Sign in as Staff or Manager. Open Connectors and click Connect Slack, then
   approve in your test workspace. If workspace approval is required, ask the
   workspace administrator; do not bypass approval.
8. Verify that your Slack user and workspace name appear. Disconnect Slack and
   verify that a connected Gmail account remains unaffected. Sign out to clear
   all connection grants.

The adapter performs `oauth.v2.access` with S256 PKCE and validates the returned
user token using `auth.test`. It rejects extra scopes, bot or org-wide grants,
and mismatching workspace/user IDs. No messages are read. Refresh tokens, if
returned, are discarded; local access expires within one hour or on sign-out.
Google and Slack transaction cookies and grants are independently isolated.
See [Slack PKCE](https://docs.slack.dev/authentication/using-pkce/),
[installation OAuth](https://docs.slack.dev/authentication/installing-with-oauth/),
and [auth.test](https://docs.slack.dev/reference/methods/auth.test/).

## Configure Jira Cloud for local testing

Use a dedicated Jira Cloud test site with fictional projects and issues. This
adapter deliberately pins one configured `https://<site>.atlassian.net` origin;
it never selects a different site automatically, even if a token grants access
to multiple Atlassian sites. Jira Data Center is not supported in this pilot.

1. Create or select a Jira Cloud test site in your Atlassian account. Note its
   origin, e.g. `https://continuum-demo.atlassian.net` (without a Jira path).
2. Open the [Atlassian developer console](https://developer.atlassian.com/console/myapps/),
   choose Create → OAuth 2.0 integration, and name it `Continuum Local`.
3. In **Permissions**, add the Jira API and configure the classic scopes
   `read:jira-user` and `read:jira-work` only. Do not add write, manage or offline scopes.
4. In **Authorization**, configure OAuth 2.0 (3LO) with callback
   `http://localhost:8000/api/v1/connectors/jira/callback`. If your console requires
   HTTPS, use a dedicated HTTPS test deployment and configure its exact callback
   and allowed origin instead. Do not expose your development server publicly.
5. In **Settings**, copy the Client ID and Secret. Append these to your ignored
   `.env.local` (replace placeholders):

   ```dotenv
   CONTINUUM_JIRA_CLIENT_ID=<atlassian-oauth-client-id>
   CONTINUUM_JIRA_CLIENT_SECRET=<private-client-secret>
   CONTINUUM_JIRA_REDIRECT_URI=http://localhost:8000/api/v1/connectors/jira/callback
   CONTINUUM_JIRA_SITE_URL=https://your-test-site.atlassian.net
   ```

6. Confirm the callback origin is in `CONTINUUM_ALLOWED_ORIGINS`. Run `make build`,
   restart `make api`, and use that exact browser origin. Sign in as Staff or Manager,
   open Connectors and click Connect Jira. Grant access to the configured test site.
   If the app is not shared, use its owner account for this test; do not bypass
   Atlassian administrator or consent restrictions.
7. Confirm the connected display name and site name. Disconnect Jira, verify the
   Gmail and Slack connection states remain unchanged, then sign out to clear all grants.

Jira uses Atlassian's documented confidential server-side 3LO code exchange with
the client secret, plus our shared random state and transaction cookie. The adapter
discovers authorized resources, requires the configured site to be uniquely
authorized with exactly the read-only scopes, and calls `/rest/api/3/myself` using
its validated cloud ID at `api.atlassian.com`. The site URL returned by Atlassian is
never used as a request destination. No issues or comments are read, no extra scopes
are accepted, and no tokens are sent to the browser.
[Atlassian 3LO guide](https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/),
[Jira scopes](https://developer.atlassian.com/cloud/jira/platform/scopes-for-oauth-2-3LO-and-forge-apps/).

## Verification and next steps

`make check`, `make test`, `make check-contracts`, `make build`, `make test-e2e`.
The tests substitute fake providers, not real account credentials. Manual consent
requires each provider's configuration above. G10 must design durable
encrypted storage, authorized synchronization, source ownership, revocation and
deletion, eligibility/provenance, deduplication, and evidence indexing. Emails must
never automatically become approved decisions or be visible to other local users.

## G10 checkpoint 1 — Gmail evidence retrieval

The live Gmail pilot now supports an explicit **Sync & search** action. This is
a bounded, fresh-read evidence lookup, not a persistent mailbox export or an
automatic ingestion into the decision ledger. A transient lexical index is
constructed for each request and discarded after the response. No content is
stored on disk, shared between sessions, logged, or sent to Gemini.

### Manual test (dedicated Gmail test account)

1. In Gmail, create a user label named `Continuum Demo`. Send or receive a few
   fictional messages, for example `Release schedule` with the body `The release
   was postponed to Thursday because an additional review was requested.` Apply
   the label to those messages only. Gmail's own UI handles creating test messages;
   Continuum only requests read access.
2. Run `make build` and `make api`. Sign in at the configured callback origin,
   open Connectors and connect Gmail. Under **Search labelled email**, enter the
   exact label and `Why was the release postponed?`. Leave Received by blank to
   use the current time, or choose a historical cutoff in your browser's timezone.
3. Confirm the fresh-read checkbox and select **Sync & search**. Verify the returned
   message subject, excerpt, source ID, received time, and unapproved-evidence label.
4. Search with a cutoff before the test message was received: it must not appear.
   Search an unrelated keyword: no matching evidence should appear. Remove the label
   from a message, then search again: it must not appear. Try a non-existent or
   system label: search must fail without reading messages.
5. Clear results, disconnect or sign out. A different Staff/Manager session must
   never see the earlier results. External accounts cannot use connectors at all.

### Bounds and limitations

- The server resolves the exact user-created label, reads at most 20 message IDs
  from the first page, verifies label membership, and skips drafts/spam/trash,
  deleted, malformed, oversized or non-plaintext records. MIME traversal and
  message size are capped; attachments are not fetched separately or interpreted.
- The timestamp is Gmail's `internalDate`. Current label membership is not a
  reconstruction of historical mailbox membership. The receive-time cutoff is
  applied to the bounded sample; this is not a complete historical search.
- Results are at most ten ranked excerpts, with a truncation indicator and exact
  source IDs; search uses lexical term overlap, not a generated answer. No email is
  promoted to approved decision evidence. Browser results clear after two minutes,
  navigation/disconnect or sign-out. Every search requires renewed consent.
- Six requests/minute per session, two concurrent reads process-wide and a bounded
  per-read deadline prevent unbounded provider calls. A changed connection or
  revocation discards a late response. Provider failures return safe codes only.
- The use of authorized Google information follows the [Google Workspace User Data
  Policy](https://developers.google.com/workspace/workspace-api-user-data-developer-policy),
  including Limited Use requirements. Public/production usage needs the appropriate
  provider verification and security review. Do not import real organizational
  records into this shared demo account.

Next G10 checkpoints: explicitly selected Slack public channels and Jira test
projects, then a separate connected-evidence conversational experience. Durable
storage, periodic jobs and retention policies require a reviewed production design;
they are intentionally not part of this first checkpoint.
