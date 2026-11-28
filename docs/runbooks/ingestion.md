# G1 ingestion runbook

## Run

From the repository root, install dependencies with `make bootstrap`, then run:

```sh
make ingest WORKBOOK="/absolute/path/to/PS01_Missing_Context.xlsx"
make check
make test
```

For a separate output, use:

```sh
.venv/bin/python tools/ingest/main.py /path/to/workbook.xlsx --output /path/to/snapshot.sqlite
```

The published database is a local generated artifact. Do not commit the source
workbook or snapshot. No benchmark question text is stored in the runtime
database.

## Source validation

The connector requires the eight data sheets and Readme; headers may be
reordered, but missing, duplicate or unknown headers fail the contract. Unknown
columns require a reviewed schema update. Cell literals, source counts, IDs,
foreign keys, visibility, dates and decision predecessor links must validate.
The source parser accepts the observed approval and revision templates. An
unrecognized approved body blocks publication so the decision ledger cannot
silently omit an authority record.

Source timestamps are interpreted as local IST and stored as UTC seconds along
with their original strings. Task due dates remain dates; task status is a
snapshot, not historical evidence. Text-derived references and confirmations
are distinguished from structured relationships.

Limits: 10 MiB compressed input, 50 MiB expanded ZIP entries, 10,000 rows per
data sheet and 64 columns. Formula cells are rejected and external links are
not resolved.

## Verification and recovery

The released workbook should produce 30 people, 20 projects, 100 documents,
500 messages, 50 tasks and 20 meetings. The manifest also records 14 practice
queries and three access roles. Expected derived counts are 40 approved
versions, 20 supersessions, 50 task references and 1,482 total graph edges.

An import is published only after database integrity, foreign keys and manifest
counts verify. The staging file is created beside the target so the final
replacement is atomic. On import failure retain the last valid file and correct
the reported worksheet/row/field before retrying. Repeat imports of the same
source produce identical logical database contents.

Readiness checks the configured snapshot in read-only mode and returns 503 if
it is unavailable or incompatible. Liveness remains independent.
