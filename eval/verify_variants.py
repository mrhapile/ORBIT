"""Independent participant-workbook variants, separate from official practice rows."""

from datetime import UTC, datetime
from pathlib import Path

from continuum.adapters.connectors.registry import get_connector
from continuum.adapters.persistence.resolution import SQLiteResolutionRepository
from continuum.application.resolution import ContextResolver, DecisionQuery
from continuum.domain.query import parse_as_of
from continuum.domain.resolution import ResolutionStatus
from eval.results import Results
from eval.verify_history import TOPICS, shifted

# Deliberately authored here, not imported from the runtime alias dictionary.
ALIASES = (
    "deployment window",
    "data retention",
    "reviewer count",
    "maximum retries",
    "support hours",
    "pilot cohort",
    "approval authority",
    "file format",
    "deployment region",
    "fallback strategy",
)


def evaluate(workbook: Path, snapshot: Path) -> Results:
    batch = get_connector("excel").read(workbook)
    repository = SQLiteResolutionRepository(snapshot)
    with repository.read() as reader:
        if reader.snapshot_id != batch.sha256:
            raise ValueError("Snapshot and workbook hashes differ. Re-import the workbook.")
    resolver = ContextResolver(repository)
    results = Results()
    projects = sorted(batch.rows["Projects"], key=lambda row: row.text("project_id"))
    for index, project in enumerate(projects):
        project_id = project.text("project_id")
        name = project.text("project")
        topic, old, new, reason = TOPICS[index % len(TOPICS)]
        alias = ALIASES[index % len(ALIASES)]
        docs = {
            row.text("title"): row
            for row in batch.rows["Documents"]
            if row.text("project_id") == project_id
        }
        initial, revision = docs["Decision record v1"], docs["Decision record v2"]
        revision_time = revision.text("timestamp")
        utc_time = (
            datetime.fromisoformat(parse_as_of(revision_time).normalized)
            .astimezone(UTC)
            .isoformat()
        )
        role = "Manager" if revision.text("visibility") == "Restricted" else "Staff"
        question = f"For {name}, what was the {alias.upper()}?"
        current = resolver.resolve(DecisionQuery(question, utc_time), role)
        results.check(
            current.status == ResolutionStatus.ANSWERED
            and current.value == new
            and current.project_id == project_id
            and current.topic == topic
            and current.business_reason == reason
            and current.previous_value == old
            and tuple(c.source_id for c in current.citations)
            == (revision.text("doc_id"), initial.text("doc_id")),
            f"{project_id} inferred project, alias and UTC cutoff",
            "answer_and_evidence",
        )
        historical = resolver.resolve(DecisionQuery(question, shifted(revision_time, -1)), role)
        results.check(
            historical.status == ResolutionStatus.PARTIAL
            and historical.value == old
            and tuple(c.source_id for c in historical.citations) == (initial.text("doc_id"),),
            f"{project_id} alias before revision",
            "temporal_authority",
        )
        unknown = resolver.resolve(
            DecisionQuery("What is the approved office temperature?", revision_time, project_id),
            role,
        )
        results.check(
            unknown.status == ResolutionStatus.INSUFFICIENT
            and unknown.value is None
            and not unknown.citations,
            f"{project_id} unsupported topic",
            "uncertainty",
        )
        conflict = resolver.resolve(
            DecisionQuery(f"What is the {topic} for P999?", revision_time, project_id), role
        )
        results.check(
            conflict.status == ResolutionStatus.CLARIFY
            and conflict.value is None
            and not conflict.citations,
            f"{project_id} conflicting project identifiers",
            "uncertainty",
        )
    return results
