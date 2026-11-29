# ORBIT operational contracts

OpenAPI is the source of truth. Regenerate TypeScript with `make contracts`; verify with `make check-contracts`. All operational routes begin `/api/v1/operations`.

## HTTP interfaces

- `/session`: organizational login, inspection and logout using a separate HttpOnly signed cookie.
- `/organizations`: create/list accessible workspaces; organization-specific PUT updates settings.
- `/organizations/{org}/members`: administrator provisioning and membership changes. Only owners can manage owner/administrator authority; final-owner removal is rejected.
- `/organizations/{org}/workspace`: authorized, paginated resource pages plus metrics, permissions and administrator metadata in one response.
- `/organizations/{org}/resources/{kind}`: typed resource creation/listing; individual GET/PUT and governance version-history reads.
- `/organizations/{org}/sops/{id}/validate` and lifecycle actions: draft review, approval, activation, supersession, archival and new versions.
- `/organizations/{org}/sops/from-text`: numbered/bulleted text becomes an unapproved draft; human correction remains necessary.
- `/organizations/{org}/structure/import`: organization/ownership/SOP bundle; `dry_run` defaults true and rolls back all writes.
- `/organizations/{org}/imports/preview`, `/imports/file`, `/imports/{id}/confirm`: validate, preview, then queue atomic import.
- `/organizations/{org}/processes/{id}/analyze`, `/jobs/{id}`: durable analysis and processing status/cancellation.
- `/overview`, `/processes/{id}/metrics`, `/ownership/validation`, `/targets/{id}/assessment`, `/scenarios/{id}/evaluation`: scoped calculations.
- `/analyst/query`: allowlisted overview/case/ownership/finding operations, without arbitrary SQL or commands.
- `/connectors/{provider}` and `/organizations/{org}/sources/{id}/retrieve`: interactive authorization and explicitly consented evidence retention.
- `/reviews` and `/reviews/{id}/decision`: source-linked interpretation proposals and human review.

## Import contract

JSON contains `process_id`, `source_id`, `cases`, `events`, and optional `people`/`sops`. Staged event `case_ids` reference case external IDs; import converts them to internal IDs. Outer process/source selection owns the namespace. Imported SOPs must remain drafts. Employee/SOP changes require structure/SOP permissions in addition to import permission.

CSV supports explicit column mapping from canonical name to file header. Required fields: `case_id`, `opened_at`, `event_id`, `activity`, `step_instance`, `lifecycle`, `timestamp`; optional `case_status`, `actor_id`. XLSX reads Cases and Event_Log, optionally Employees and SOP. Naive timestamps require an explicit IANA timezone; ambiguous DST times require offsets. Private participant files were unavailable, so compatibility is schema/fixture tested rather than participant-pack verified.

Files are limited to 4 MiB, expanded XLSX content to 32 MiB, worksheets to 50,000 rows, and imports to bounded case/event counts. Exact duplicate replay is idempotent; conflicting external identifiers fail atomically. Rejected imports do not publish partial cases/events.

## Analytical semantics

Only verified observed events enter reconstructed metrics. Missing or unmatched timestamps remain unknown. Waiting is uncovered calendar time between valid intervals; overlap uses interval union. Elapsed distributions contain completed cases only; incomplete age uses the explicit cutoff. Equivalent starts do not establish order.

Controls use satisfied/violated/indeterminate evaluation. Absence is confirmed only for completed cases with declared complete logging; communications cannot declare such coverage. Alternatives require the configured route and authorization. Unsupported parallel alignment is review-required.

Analyst operations return classifications, authorized facts/calculations, citations and limitations. The initial interface selects analytical operations explicitly; unrestricted natural-language interpretation and external model extraction are not enabled.
