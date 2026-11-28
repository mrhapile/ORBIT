# Continuum — G6 benchmark and evaluation report

- INNOVEDAM 2026 · PS-01 — The Missing Context
- Evaluation date: 28 November 2026
- Gate: **PASS (local participant-workbook evaluation)**

## Executive summary

Continuum correctly resolved all 14 released practice questions, including
both required refusals, and passed the expanded validation across every
released project, every viewer role and the historical decision boundaries.
The integrated workbook benchmark passed 678 of 678 compound checks. The
application additionally passed 87 Python tests, 14 fixture-backed browser
tests, five workbook-backed browser tests, static analysis, OpenAPI contract
verification and the production frontend build.

These are observed results on the released participant dataset and purpose-built
fixtures. They are not an official jury score or a claim of universal accuracy
on unseen questions. No incorrect authority, future-evidence or unauthorized
disclosure was observed in the exercised cases.

## 1. Data and reproducibility

| Input | Observed count |
|---|---:|
| Projects | 20 |
| People | 30 |
| Documents | 100 |
| Messages | 500 |
| Tasks | 50 |
| Meetings | 20 |
| Access rules | 3 |
| Practice questions | 14 |

The benchmark uses the actual `PS01_Missing_Context.xlsx`, not a substitute
fixture. All eight sheets are validated by the existing ingestion pipeline.
The SQLite snapshot is checked for consistency and its manifest must identify
the same workbook. Expected values derive from approved decision chains,
meeting records and the workbook access policy. No expected answer table is
used by runtime query resolution; participant oracles reside under `eval/`.

The recorded run started from G5 commit `234122c` with the pending G6 changes
in the working tree. Python 3.14.5, Darwin arm64, in-process FastAPI ASGI
transport and installed Chrome were used. The benchmark records the exact
code fingerprint so this pre-commit result can be distinguished from a clean
release run. Repeat the benchmark from the final G6 commit.

| Provenance | SHA-256 |
|---|---|
| Workbook | `43709d0442837785516b370bfe1bdb85c5325e53909cb5757bc765c1a6f4a132` |
| SQLite snapshot bytes | `172d4fdbd28148ebde33cb90542ab973e887bb6e3e38852896e51df2889849e9` |
| Evaluated code/config | `442650df4790d81886ac5b795103dd2035ac44cd29b0a1194868d79b3683f905` |

Recorded at 17:24:41 IST; the timestamped local artifacts are
`eval/results/benchmark-20261128T115441147768Z.json` and its Markdown companion.
Generated artifacts are deliberately ignored by Git. The checked-in runner
regenerates them with per-check results and measured latency.

## 2. Workbook benchmark outcomes

| Suite | Passed / total | What is independently checked |
|---|---:|---|
| Official practice | 14/14 | Exact released questions, projects, roles, dates, approved value, rationale, evidence and refusal fields |
| Historical and access | 144/144 | Six temporal points per project and 24 denied role/project combinations |
| Authenticated API | 320/320 | Three logins, 60 role/project × five surfaces, three project listings and 14 exact practice API requests |
| Additional variants | 80/80 | Inferred project, alias/case variations, UTC boundary, old decision, unsupported topic and conflicting project IDs |
| Historical explorer API | 120/120 | Catalog, timeline and graph immediately before and at the revision for all 20 projects |
| **Total** | **678/678** | All expected suite counts present; zero failed checks |

Each row in a suite is a compound pass/fail check. For example, a practice
answer passes only when the answer and all its required evidence conditions
pass together. The suites intentionally repeat some underlying behavior at
different application boundaries; counts must not be presented as 678 unique
queries or independent observations.

### Official practice questions

| Outcome | Cases | Passed |
|---|---|---:|
| Authorized approved result | Q001–Q004, Q006–Q009, Q011–Q014 | 12/12 |
| Expected unavailable response | Q005, Q010 | 2/2 |

Each authorized practice case requires the expected current value and recorded
business reason, exact current/previous/confirmation citation identities and
relationship labels, and matching source timestamps. Every citation must
belong to the requested project, be visible to the viewer and be available
at the cutoff. Refusals must not expose the requested value, project metadata,
reason, author, previous value, snapshot or citations. No practice labels were
disputed or adjusted in this run.

### Role and temporal coverage

| Role | Projects accessible after the released revisions | Denied |
|---|---:|---:|
| Staff | 16 | 4 |
| Manager | 20 | 0 |
| External | 0 | 20 |

The authenticated matrix exercises query, source, history, decision catalog
and graph for every role/project pair. It requires consistent generic denial
for forbidden surfaces. The historical API suite compares the visible graph
node set with timestamped workbook evidence and associated people; each edge
must have visible endpoints and supporting evidence. Undated task records
are intentionally excluded rather than assigned fabricated historical dates.

For example, Atlas's approved release window switches from Friday 18:00 to
Tuesday 10:00 exactly at 09:00 IST on 8 August. The meeting confirmation
becomes eligible at 11:00, while drafts and unapproved suggestions cannot
replace the approved decision. The direct resolver suite checks six points
in every project's chain, including before the first approval, the exact
revision, confirmation and the later unapproved alternatives.

## 3. Regression and failure-path validation

| Verification | Result |
|---|---|
| Python unit/integration tests | 87/87 |
| Fixture-backed browser scenarios | 14/14 |
| Workbook-backed browser scenarios | 5/5 |
| Ruff, mypy, TypeScript, Prettier | Pass |
| Generated API contract unchanged | Pass |
| Production frontend build | Pass |

Regression fixtures exercise separate cases such as mixed visibility, hidden
successors and predecessors, conflicting independent approved heads,
cross-project/future references, malformed inputs, session expiry, request
limits and snapshot replacement. They supplement the released workbook, which
does not represent every possible organizational edge case.

The browser checks include source preview and keyboard focus, chronological
navigation, graph filtering, mobile reflow, service retry, invalid contracts,
sign-out across tabs and protection against stale asynchronous responses. The
two new G6 scenarios verify role switching while viewing restricted explorer
data and a delayed graph response after moving the historical cutoff.

## 4. Measured efficiency

| Authenticated query cohort | Samples | Median (ms) | p95 (ms) | Max (ms) |
|---|---:|---:|---:|---:|
| Allowed | 36 | 3.816 | 4.777 | 14.396 |
| Denied | 24 | 2.841 | 3.573 | 7.016 |

These are sequential `POST /api/v1/query` calls from the authenticated
role/project matrix, timed with a monotonic high-resolution clock from request
dispatch until the response is returned. Median is the middle sample (or
average of the middle two); p95 uses nearest rank. No separate warm-up was
performed. Authentication is established before timing, so login, live network,
browser render, hosted cold start, concurrency and container startup are not
included. These measurements do not establish the G7 packaged p95 target.

The production build emits approximately 287.45 kB JavaScript (87.59 kB gzip)
and 29.20 kB CSS (6.67 kB gzip), excluding self-hosted fonts. No external AI
inference or paid API is required for the deterministic supported query types.

## 5. Evidence mapped to the challenge rubric

| Rubric dimension | Evidence for the jury |
|---|---|
| Correctness (3 marks) | 12 authorized practice results and the all-project decision matrix |
| Evidence and rationale (2 marks) | Exact citation and reason checks, source preview fidelity, graph evidence links |
| Conflict and time (2 marks) | Historical boundaries, competing-approval fixtures, catalog/timeline/graph consistency |
| Authorization and uncertainty (2 marks) | Two practice refusals, all-role matrix, clarification/unsupported variants and role-switch browser scenarios |
| Efficiency and usable evidence (1 mark) | Measured local request latency, production bundle, accessible graph relationship list and source previews |

The rubric is a guide to evidence presentation. Only judges can award marks.

## 6. Limitations and remaining gates

- The resolver supports the reviewed decision topic vocabulary and documented
  aliases; arbitrary open-domain organizational questions are not validated.
- Original records are a frozen participant snapshot, not live connector feeds.
- Historical tasks without availability timestamps are conservatively excluded.
- The benchmark does not predict the outcome of the unseen jury case. That case
  should be answered using the regular app without consulting an answer key.
- Device/browser coverage is representative, not exhaustive. The full Docker
  runtime, packaged warm/cold latency, memory, concurrency, restart and offline
  behavior remain G7 work. Hosted smoke tests remain G8 work.
- G6 records results on the local environment; the updated CI matrix and
  container availability are not asserted by this report.

## 7. Reproduce the evaluation

Follow the [evaluation runbook](runbooks/evaluation.md) to provision local demo
accounts safely, import the separately supplied official workbook and run:

```sh
make benchmark WORKBOOK="../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx"
make check
make test
make check-contracts
make build
make test-e2e
```

The benchmark exits nonzero if a check fails or an expected suite is incomplete,
and it refuses to attest to a run if the snapshot or code changes during it.
The timestamped JSON report preserves individual check identifiers and outcomes
without exporting participant question text, response bodies or credentials.

**Recommendation:** Commit G6, rerun the benchmark from the clean commit, then
proceed to G7 to validate a reproducible, offline-capable release.
