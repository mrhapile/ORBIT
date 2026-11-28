# G9 — Live connector authorization

Continuum's existing Excel ingestion continues to publish its validated read-only
snapshot. The new live connector boundary (`application/live_connectors.py`)
supports provider authorization separately from the workbook. Gmail and Slack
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
- The Gmail API profile request verifies authorization. No message body, attachment,
  search, background job, Gemini transfer or organizational evidence mutation occurs.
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

## Verification and next steps

`make check`, `make test`, `make check-contracts`, `make build`, `make test-e2e`.
The tests substitute a fake provider, not real Gmail credentials. Manual consent
requires the user's Google OAuth configuration above. G10 must design durable
encrypted storage, authorized synchronization, source ownership, revocation and
deletion, eligibility/provenance, deduplication, and evidence indexing. Emails must
never automatically become approved decisions or be visible to other local users.
