# G2 Context Resolution Engine

The G2 resolver is a trusted local application service. HTTP query exposure
is scheduled for G3, once the server can independently establish identity and
viewer role. The CLI role flag is an explicit local evaluation input.

## Local query

Generate a snapshot using the G1 ingestion runbook. From the repository root:

```sh
.venv/bin/python tools/resolve/main.py \
  'What is the approved release window for Atlas checkout, and why did it change?' \
  --project P001 --viewer-role Staff --as-of '2026-08-08T10:00:00+05:30'
```

The expected answer is Tuesday 10:00 with D003 and D002; N001 is unavailable
at this cutoff. At 11:00 IST the meeting becomes eligible. Before 09:00 on
August 8 the value is Friday 18:00 with D002.

The project may be specified by stable ID or exact normalized name, or inferred
from one visible project mention in the question. A supported topic can be
specified with `--topic`. The resolver recognizes the ten released decision
topics and reviewed aliases. Ambiguous or unsupported wording is returned as
clarification or insufficient evidence.

The request accepts workbook-style local IST dates with seconds or ISO instants
with an explicit offset. It rejects date-only, relative and ambiguous naive ISO
timestamps. All as-of values and citations are normalized to IST.

## Selection and evidence

A query uses one read-only transaction and verifies the snapshot before reading.
The repository loads only authorized project metadata and scoped approved
evidence. The trusted chain selector also sees the minimum version metadata
required to detect a current restricted revision. Hidden heads receive a
generic unavailable response instead of a stale visible predecessor.

The current head is the approved eligible version that is not superseded by
another approved eligible version. Multiple heads remain ambiguous even if
one is newer. Drafts and unapproved alternatives never become canonical.

The response distinguishes the business reason from the selection explanation.
It cites the active decision, accessible immediate predecessor and eligible
meeting confirmations. Meeting context may supply a missing rationale when
its exact confirmation template is recognized and all parsed reasons agree.
An unapproved alternative in that template is presented separately and has
no effect on selection. The source of the reason is explicitly identified.

The access policy is read from the imported workbook. Project discovery
requires dated authorized evidence at the requested instant. The source lacks
historical role changes and task status timestamps. Do not use future records
or undated tasks as evidence of earlier decisions.

If a visible revision has a restricted predecessor, its prior value and
rationale are withheld. A subsequent source-preview implementation must
also account for mixed-sensitivity text. G2 never returns raw evidence excerpts.

## Verification

```sh
make check
make test
.venv/bin/python eval/verify_practice.py \
  ../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx
.venv/bin/python eval/verify_history.py \
  ../INNOVEDAM_2026_Participant_Pack/PS01_Missing_Context.xlsx
```

The participant evaluation script checks the source hash, each independently
derived practice answer and rationale, expected citations, visibility,
timestamp eligibility and two denial cases. The labels are separate from runtime
code. Unit and integration tests cover historical boundaries, alternate
wording, hidden heads, multiple approved heads, ambiguous requests, invalid
time inputs, missing rationale and atomic snapshot replacement.

The released workbook contains no unresolved multiple-approved-head case;
those scenarios use independently generated test fixtures.

The historical sweep tests six timestamps per project and all External
denials, plus Staff denials for all four Restricted projects. It uses
independent expected old/new values and reason labels. The observed local
G2 evaluation passed 14/14 practice cases and 144/144 historical and access
cases.
