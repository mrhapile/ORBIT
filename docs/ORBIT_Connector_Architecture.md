# ORBIT connector architecture

Existing OAuth adapters and transient Gmail search remain intact. Operational readers use the same session-bound grants through a separate read interface and explicitly consented retention path. Operational users authorize their own provider accounts; legacy and operational session namespaces are distinct.

## Implemented readers

- Gmail: exact selected user-created label, bounded message pagination, body text, thread ID, sender, receive timestamp, selected-label provenance and truncation flags.
- Slack: explicitly selected public channel, membership/privacy checks, bounded history pagination, message actor/timestamp and thread references. No direct-message or private-channel retrieval.
- Jira: configured cloud site and selected project, enhanced issue search, selected issue fields, bounded changelog and comments. Current status is retained as evidence rather than invented transition history.

Reads have fixed provider endpoints, TLS verification, no redirects, response/time limits, cancellation and session/source rechecks. Rate limits and missing permissions produce safe errors; scopes are not silently broadened. Existing configured provider scopes are preserved.

Retained records have source IDs, external IDs, content hashes and review classifications. Communications are not automatically promoted into observed operational events. Review proposals must cite an exact supporting text span, authorized case and approved activity vocabulary. Accepted reported/planned interpretations remain non-observed and cannot satisfy controls.

## Credential lifecycle

No provider refresh tokens are persisted. Authorizations remain interactive, process/session-bound and expire on disconnect/logout/restart. Durable source selection/history is separate from OAuth grants. No unattended synchronization is advertised.

Live operational reads were not run because authorized provider credentials were unavailable. Reader tests use isolated response fixtures; these are not live integration or extraction accuracy measurements. Google Drive and additional providers are deferred until the three primary readers have live authorization verification.

## Provider references

Implementation follows [Gmail message listing](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/list), [Slack history](https://docs.slack.dev/reference/methods/conversations.history/), [Slack retrieval guidance](https://docs.slack.dev/messaging/retrieving-messages), and [Jira Cloud REST v3](https://developer.atlassian.com/cloud/jira/platform/rest/v3/). Provider rate/access policies must be rechecked before an external deployment.
