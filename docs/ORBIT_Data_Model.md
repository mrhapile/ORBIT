# ORBIT data model

## Relational foundation

| Table | Responsibility |
|---|---|
| schema_versions | Applied operational migration versions |
| users | Durable identities and salted PBKDF2 password digests |
| sessions | Hashes of signed session tokens, expiry and revocation |
| organizations | Workspace configuration and display timezone |
| memberships | Organization-scoped application roles |
| records | Typed operational documents with tenant/kind indexes and revisions |
| record_links | Composite tenant-aware foreign keys between operational entities |
| external_keys | Organization/source/kind/external-ID namespace and replay hashes |
| record_versions | Immutable prior document revisions |
| audit_events | Actor, action, record reference, timestamp and safe mutation metadata |
| jobs | Tenant-owned processing, leases, attempts, scheduling and outcomes |

`records` currently supports people, units/job roles, processes, assignments, SOPs, sources, cases, events, analysis results, findings, investigations, targets, scenarios, import staging, retained evidence and extraction proposals.

People, authenticated users, job roles, application roles and provider identities remain separate. Explicit person/user mapping requires an existing workspace member. Imported people cannot provision accounts. Imported actor IDs are scoped to their source; names are not identity merge keys.

Assignments retain validity periods, recording metadata, approval status, delegation references and optional approval limits. The organizational model supports multiple unit memberships and reporting/functional relationships. Formal authority is not inferred from activity frequency.

Events can reference multiple cases. Lifecycle pairing uses case identity and step instance, preserving repeated activities. Evidence classifications and verification states are independent. Original row content, content hashes and source references remain available.

SOP approval, activation and supersession are audited. Active versions are immutable; edits require a new draft. Case imports bind a historically applicable approved version and never silently rebind old cases.

Generic object-to-object business relationships, rich resource calendars and universal process execution semantics are not implemented. Domain records can be extended without modifying the immutable decision snapshot.
