# G9 — Live connector authorization

Continuum's existing Excel ingestion continues to publish its validated read-only
snapshot. The new live connector boundary (`application/live_connectors.py`)
supports provider authorization separately from the workbook. Gmail is the first
adapter. No live records have been imported into decision resolution yet.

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

## Verification and next steps

`make check`, `make test`, `make check-contracts`, `make build`, `make test-e2e`.
The tests substitute a fake provider, not real Gmail credentials. Manual consent
requires the user's Google OAuth configuration above. G10 must design durable
encrypted storage, authorized synchronization, source ownership, revocation and
deletion, eligibility/provenance, deduplication, and evidence indexing. Emails must
never automatically become approved decisions or be visible to other local users.
