# G5 — Organizational memory explorers

## Workflows

Sign in, select a project and IST cutoff, and choose a workspace view. The project
and cutoff are shared across Ask, Decision Explorer, Time Machine and Knowledge Graph.

- Decision Explorer: review approved values and recorded rationale, filter by topic
  or value, open the approved source, or jump to the topic's Time Machine.
- Time Machine: inspect historical and active versions, use the revision slider to
  choose an earlier timestamp, open sources and load additional history pages.
  The slider only contains versions visible at the current cutoff; select a later
  date explicitly to explore newer revisions.
- Knowledge Graph: select nodes, filter record types, search identifiers and labels,
  inspect connections and open the source supporting a relationship. The graph may
  contain drafts and messages; graph membership is not an approval. The decision
  catalog and timeline establish authority. A keyboard-accessible relationship list
  accompanies the map. Undated tasks are excluded from historical graph views.

## Authorization and lifecycle

The catalog uses the existing decision resolver's version-selection rules, never
promotes a stale visible approval when the head is inaccessible, and redacts
rationale referencing an inaccessible predecessor. Unresolved competing approvals
expose no single approved value. All reads use server-assigned roles. The client
validates project, cutoff and snapshot context, and does not render edges whose
endpoints or supporting records are missing. Preview requests use the same
context as the originating view. Project, cutoff, view and topic changes clear
obsolete evidence; unmounting cancels outstanding requests. Login and logout do
not retain account-specific view data.

## Verification

- `make check`, `make test`, `make check-contracts`
- `make verify-api WORKBOOK=<path>`: 320 authenticated checks over all 20 projects
  and three roles, including the catalog.
- `make verify-practice WORKBOOK=<path>`: 14 released cases.
- `make verify-history WORKBOOK=<path>`: 144 historical/access checks.
- `PLAYWRIGHT_CHANNEL=chrome make test-e2e`: 12 fixture-backed browser checks,
  including historical navigation, graph filters and mobile overflow.
- Run the G5 browser subset against the workbook-backed local server with the
  existing local credential configuration (see the frontend runbook).

G6 will consolidate reproducible evaluation evidence and expand the final
benchmark/report, including performance and remaining device/edge-case coverage.
