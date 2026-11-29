# ORBIT security model and limitations

## Enforced boundaries

- Signed opaque organizational cookies are separate from legacy cookies. Only token hashes, expiry and revocation are persisted. Existing salted PBKDF2 verification is reused; session secrets remain outside the database.
- Organization membership and application permissions are checked server-side. Records, links, external keys and jobs are tenant-scoped. Direct foreign-tenant IDs do not bypass repository constraints.
- Application owner/administrator status does not grant business approval authority. SOP approval requires a current explicit organizational authority assignment mapped to the authenticated user.
- Process-owner mutations require an effective assignment for that process. Final-owner removal and administrator escalation by non-owners are rejected.
- Private sources require explicit user grants. Sharing and retention are separate consents. Sources cannot be reactivated after withdrawal. Source withdrawal cancels pending organization jobs conservatively and hides dependent execution results, findings, investigations, analyst responses and metrics.
- Derived case assessments are omitted if supporting event sources are inaccessible. Removing citations alone is not considered redaction.
- Imports are bounded; XLSX expansion and timestamp ambiguity are checked. Conflicting replay rejects the transaction. Imported people do not become application accounts.
- Reviewed communication interpretations cannot become observed facts. External source-content processing is disabled; no model can run SQL, filesystem commands or mutations.
- Same-origin mutation checks, secure/SameSite/HttpOnly cookie configuration, content-free telemetry, bounded bodies and request/login limits remain active.
- SQLite files and generated credentials use restrictive local permissions. Backups contain sensitive data and require the same handling as the database.

## Permission defaults

Owners/administrators manage workspace configuration and membership; only owners manage owner/administrator roles. Operations managers manage operational structure/workflows/sources. Process owners govern assigned processes. Analysts import/analyze and model scenarios. Members review authorized interpretations. Viewers read authorized records. Detailed capability sets are declared in `domain/operations/models.py` and exposed by the permissions endpoint.

## Remaining limitations

This is a local/single-instance implementation, not enterprise certification. Database encryption at rest, SSO/MFA, email invitation/recovery, regulated retention/deletion schedules, malware scanning, multi-instance rate limiting, extensive penetration testing and managed disaster recovery are not provided. Source withdrawal restricts access immediately but does not physically purge historical encrypted/unencrypted backup copies; administrators must apply deployment retention policies.

Configured approval-limit metadata is retained; a comprehensive rule language, conditional financial approvals and organizational resource optimization remain limited. No surveillance, individual productivity ranking, intent inference or automated disciplinary recommendations are implemented.
