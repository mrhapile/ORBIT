# G6 — Reproduce the benchmark and regression evidence

## Prerequisites

- Checkout the checkpoint commit and use the repository's Python and Node setup.
- Obtain the official participant `PS01_Missing_Context.xlsx` separately. Do not
  commit participant files or credentials. The workbook SHA-256 must match the
  snapshot manifest.
- Use the existing local demo configuration, or provision it once with
  `make provision-demo` if both `.env.local` and the ignored credentials file
  are absent. Do not overwrite existing account configuration.

```sh
make bootstrap
make ingest WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
make provision-demo  # only if no local demo configuration exists
make benchmark WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
```

The benchmark reads a validated SQLite snapshot and runs the actual resolver
and authenticated FastAPI app in-process. It does not run a separate server,
change production permissions, or use any hosted account. Reports are stored
as timestamped `eval/results/benchmark-*.json` and `*.md` files; a new run never
overwrites an earlier run. JSON includes each check's identifier, outcome,
coverage dimension, latency statistics and provenance (Git baseline, code
fingerprint, workbook hash, SQLite file hash, environment). No raw response
body, query text, password or session cookie is exported. The gate rejects
failed checks or missing expected suite counts. A setup error or a changed
snapshot/code during evaluation also exits nonzero.

For custom local paths:

```sh
.venv/bin/python -m eval.benchmark /path/to/PS01_Missing_Context.xlsx \
  --snapshot data/snapshots/continuum.sqlite \
  --credentials data/raw/demo-credentials.json --env-file .env.local \
  --output eval/results
```

## Full regression gate

```sh
make check
make test
make check-contracts
make build
npx playwright install chromium
make test-e2e
```

To exercise the built frontend against actual workbook data, start `make api`
in one terminal and run the following in another (the server must use the same
local credential configuration). Real credential mode disables automatic traces.

```sh
PLAYWRIGHT_EXISTING_URL=http://127.0.0.1:8000 \
CONTINUUM_E2E_CREDENTIALS=data/raw/demo-credentials.json \
node_modules/.bin/playwright test --grep 'G[56]'
```

For installed Google Chrome, set `PLAYWRIGHT_CHANNEL=chrome`. Stop the local
server after the run. Tests using deliberate fixture failures are covered by
the full synthetic suite, not counted as workbook observations.

## Interpreting results

The five workbook suites overlap. Their 678 checks comprise 14 exact practice
rows, 144 historical/access comparisons, 320 authenticated API checks, 80
independent query variants and 120 historical explorer API checks. Do not call
these 678 unique questions or official jury test cases. Measured latency uses
60 sequential authenticated ASGI query requests; median and nearest-rank p95
are reported by allowed/denied cohort. It excludes login, network, browser and
container costs. G7 must measure the packaged application separately.

When a check fails, preserve the report, inspect the corresponding workbook
record and date/visibility rule, repair the runtime or correct a documented
label only with evidence, then rerun the entire benchmark and regression gate.
Do not add the expected labels to `apps/api` or `apps/web`. For an unseen jury
case, run the normal application against the authorized dataset and record
its actual response; do not use the participant benchmark as an answer key.
