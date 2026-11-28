"""Independent temporal checks across every released project, including restricted ones."""

import argparse
from datetime import datetime, timedelta
from pathlib import Path

from continuum.adapters.connectors.registry import get_connector
from continuum.adapters.persistence.resolution import SQLiteResolutionRepository
from continuum.application.resolution import ContextResolver, DecisionQuery
from continuum.domain.query import parse_as_of
from continuum.domain.resolution import ResolutionStatus
from eval.results import Results

# Participant-only oracle. Dates and evidence IDs are read from the source.
TOPICS = (
    ("release window", "Friday 18:00", "Tuesday 10:00", "customer acceptance criteria changed"),
    ("retention period", "30 days", "90 days", "incident review identified an operational risk"),
    ("review requirement", "one reviewer", "two reviewers", "support staffing forecasts shifted"),
    ("retry limit", "2 retries", "4 retries", "legal review clarified the requirement"),
    (
        "support coverage",
        "business hours",
        "24-hour coverage",
        "pilot feedback exposed capacity limits",
    ),
    ("pilot size", "20 accounts", "50 accounts", "customer acceptance criteria changed"),
    (
        "approval owner",
        "team lead",
        "security manager",
        "incident review identified an operational risk",
    ),
    ("export format", "CSV", "JSON", "support staffing forecasts shifted"),
    ("rollout region", "West region", "South region", "legal review clarified the requirement"),
    (
        "fallback policy",
        "manual review",
        "read-only mode",
        "pilot feedback exposed capacity limits",
    ),
)


def shifted(timestamp: str, seconds: int) -> str:
    instant = datetime.fromisoformat(parse_as_of(timestamp).normalized)
    return (instant + timedelta(seconds=seconds)).isoformat()


def evaluate(workbook: Path, snapshot: Path) -> Results:
    batch = get_connector("excel").read(workbook)
    if {row.text("project_id") for row in batch.rows["Projects"]} != {
        f"P{number:03d}" for number in range(1, 21)
    }:
        raise ValueError("Project set does not match the released participant set.")
    repository = SQLiteResolutionRepository(snapshot)
    with repository.read() as reader:
        if reader.snapshot_id != batch.sha256:
            raise ValueError("Snapshot and workbook hashes differ. Re-import the workbook.")
    resolver = ContextResolver(repository)
    results = Results()
    for number, project in enumerate(
        sorted(batch.rows["Projects"], key=lambda row: row.text("project_id"))
    ):
        project_id = project.text("project_id")
        topic, old, new, reason = TOPICS[number % len(TOPICS)]
        documents = {
            row.text("title"): row
            for row in batch.rows["Documents"]
            if row.text("project_id") == project_id
        }
        initial = documents["Decision record v1"]
        revision = documents["Decision record v2"]
        meeting = next(
            row for row in batch.rows["Meetings"] if row.text("project_id") == project_id
        )
        role = "Manager" if revision.text("visibility") == "Restricted" else "Staff"
        initial_time = initial.text("timestamp")
        revision_time = revision.text("timestamp")
        meeting_time = meeting.text("timestamp")
        first_id = initial.text("doc_id")
        latest_id = revision.text("doc_id")
        meeting_id = meeting.text("meeting_id")
        question = f"What is the approved {topic} for {project.text('project')}?"
        cases = (
            ("before initial", shifted(initial_time, -1), ResolutionStatus.INSUFFICIENT, None, ()),
            ("at initial", initial_time, ResolutionStatus.PARTIAL, old, (first_id,)),
            (
                "before revision",
                shifted(revision_time, -1),
                ResolutionStatus.PARTIAL,
                old,
                (first_id,),
            ),
            ("at revision", revision_time, ResolutionStatus.ANSWERED, new, (latest_id, first_id)),
            (
                "at meeting",
                meeting_time,
                ResolutionStatus.ANSWERED,
                new,
                (latest_id, first_id, meeting_id),
            ),
            (
                "after alternatives",
                "2026-11-28 12:00:00",
                ResolutionStatus.ANSWERED,
                new,
                (latest_id, first_id, meeting_id),
            ),
        )
        failures = []
        for label, cutoff, status, value, sources in cases:
            answer = resolver.resolve(DecisionQuery(question, cutoff, project_id), role)
            ok = (
                answer.status == status
                and answer.value == value
                and tuple(item.source_id for item in answer.citations) == sources
                and answer.business_reason
                == (reason if status == ResolutionStatus.ANSWERED else None)
                and answer.previous_value == (old if status == ResolutionStatus.ANSWERED else None)
                and all(
                    parse_as_of(item.timestamp).seconds <= parse_as_of(cutoff).seconds
                    for item in answer.citations
                )
            )
            results.check(ok, f"{project_id}: {label}", "temporal_authority")
            if not ok:
                failures.append(label)
        denied_roles = ("External", "Staff") if role == "Manager" else ("External",)
        for denied in denied_roles:
            answer = resolver.resolve(
                DecisionQuery(question, "2026-11-28 12:00:00", project_id), denied
            )
            ok = (
                answer.status == ResolutionStatus.UNAVAILABLE
                and answer.value is None
                and answer.project_id is None
                and answer.topic is None
                and answer.business_reason is None
                and answer.snapshot_id is None
                and not answer.citations
                and not answer.alternatives
            )
            results.check(ok, f"{project_id}: {denied} denial", "authorization")
            if not ok:
                failures.append(f"{denied} denial")
        print(f"{project_id}: {'PASS' if not failures else 'FAIL ' + ', '.join(failures)}")
    print(f"Historical and access checks: {results.passed}/{results.total}")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify historical decision chains for all projects"
    )
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--snapshot", type=Path, default=Path("data/snapshots/continuum.sqlite"))
    args = parser.parse_args()
    return int(not evaluate(args.workbook, args.snapshot).ok)


if __name__ == "__main__":
    raise SystemExit(main())
