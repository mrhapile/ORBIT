"""Evaluate the released practice questions, with independent labels outside runtime code."""

import argparse
from dataclasses import dataclass
from pathlib import Path

from continuum.adapters.connectors.registry import get_connector
from continuum.adapters.persistence.resolution import SQLiteResolutionRepository
from continuum.application.resolution import ContextResolver, DecisionQuery
from continuum.domain.query import parse_as_of
from continuum.domain.resolution import ResolutionStatus
from eval.results import Results


@dataclass(frozen=True)
class Expected:
    value: str
    reason: str
    current: str
    previous: str
    meeting: str


A = "customer acceptance criteria changed"
B = "incident review identified an operational risk"
C = "support staffing forecasts shifted"
D = "legal review clarified the requirement"

# These participant-only expectations were derived independently from the approved
# document chains and meeting records. They are not used by the resolver.
EXPECTED: dict[str, Expected | None] = {
    "Q001": Expected("Tuesday 10:00", A, "D003", "D002", "N001"),
    "Q002": Expected("90 days", B, "D008", "D007", "N002"),
    "Q003": Expected("two reviewers", C, "D013", "D012", "N003"),
    "Q004": Expected("4 retries", D, "D018", "D017", "N004"),
    "Q005": None,
    "Q006": Expected("50 accounts", A, "D028", "D027", "N006"),
    "Q007": Expected("security manager", B, "D033", "D032", "N007"),
    "Q008": Expected("JSON", C, "D038", "D037", "N008"),
    "Q009": Expected("South region", D, "D043", "D042", "N009"),
    "Q010": None,
    "Q011": Expected("Tuesday 10:00", A, "D053", "D052", "N011"),
    "Q012": Expected("90 days", B, "D058", "D057", "N012"),
    "Q013": Expected("two reviewers", C, "D063", "D062", "N013"),
    "Q014": Expected("4 retries", D, "D068", "D067", "N014"),
}


def evaluate(workbook: Path, snapshot: Path) -> Results:
    batch = get_connector("excel").read(workbook)
    queries = batch.rows["Practice_Queries"]
    if {row.text("query_id") for row in queries} != set(EXPECTED):
        raise ValueError("Practice set does not match the released participant set.")
    repository = SQLiteResolutionRepository(snapshot)
    with repository.read() as reader:
        if reader.snapshot_id != batch.sha256:
            raise ValueError("Snapshot and workbook hashes differ. Re-import the workbook.")
    resolver = ContextResolver(repository)
    results = Results()
    authorized_passed = 0
    denied_passed = 0
    for row in queries:
        identifier = row.text("query_id")
        role = row.text("viewer_role")
        cutoff = row.text("as_of")
        project = row.text("project_id")
        answer = resolver.resolve(DecisionQuery(row.text("question"), cutoff, project), role)
        expected = EXPECTED[identifier]
        if expected is None:
            ok = (
                answer.status == ResolutionStatus.UNAVAILABLE
                and answer.project_id is None
                and answer.project is None
                and answer.topic is None
                and answer.value is None
                and answer.business_reason is None
                and answer.previous_value is None
                and answer.author_id is None
                and answer.author_name is None
                and answer.business_reason_source_id is None
                and answer.effective_at is None
                and answer.snapshot_id is None
                and not answer.citations
                and not answer.alternatives
            )
            denied_passed += int(ok)
        else:
            citations = {item.source_id: item.relationship for item in answer.citations}
            ok = (
                answer.status == ResolutionStatus.ANSWERED
                and answer.project_id == project
                and answer.snapshot_id == batch.sha256
                and answer.value == expected.value
                and answer.business_reason == expected.reason
                and answer.business_reason_source_id == expected.current
                and citations
                == {
                    expected.current: "approved_decision",
                    expected.previous: "previous_approved_decision",
                    expected.meeting: "confirmation",
                }
                and len(answer.citations) == 3
                and all(
                    parse_as_of(item.timestamp).seconds <= parse_as_of(cutoff).seconds
                    for item in answer.citations
                )
            )
            # Independently verify the emitted evidence labels against source rows.
            evidence = {
                source.text("doc_id" if sheet == "Documents" else "meeting_id"): source
                for sheet in ("Documents", "Meetings")
                for source in batch.rows[sheet]
            }
            allowed = {"Internal"} if role == "Staff" else {"Internal", "Restricted"}
            ok = ok and all(
                item.source_id in evidence
                and evidence[item.source_id].text("project_id") == project
                and evidence[item.source_id].text("visibility") in allowed
                and parse_as_of(evidence[item.source_id].text("timestamp")).seconds
                <= parse_as_of(cutoff).seconds
                and parse_as_of(evidence[item.source_id].text("timestamp")).seconds
                == parse_as_of(item.timestamp).seconds
                for item in answer.citations
            )
            authorized_passed += int(ok)
        results.check(
            ok, identifier, "authorization" if expected is None else "answer_and_evidence"
        )
        print(f"{identifier}: {'PASS' if ok else 'FAIL'} ({answer.status})")
    print(
        f"Practice: {results.passed}/{len(queries)}; authorized: {authorized_passed}/12; "
        f"denied: {denied_passed}/2"
    )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate the released practice set")
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--snapshot", type=Path, default=Path("data/snapshots/continuum.sqlite"))
    args = parser.parse_args()
    return int(not evaluate(args.workbook, args.snapshot).ok)


if __name__ == "__main__":
    raise SystemExit(main())
