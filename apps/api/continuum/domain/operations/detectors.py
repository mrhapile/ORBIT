"""Versioned deterministic organization detectors over explicit configuration only."""

from dataclasses import dataclass
from datetime import datetime

from continuum.domain.operations.models import Assignment, Process


@dataclass(frozen=True)
class Detector:
    identifier: str
    version: str
    required_inputs: tuple[str, ...]
    limitation: str


DETECTORS = (
    Detector(
        "ownership_coverage",
        "1",
        ("process", "effective assignments"),
        "Formal assignments only; observed participation does not establish authority.",
    ),
    Detector(
        "lifecycle_conformance",
        "1",
        ("case", "events", "approved SOP", "completeness"),
        "Sequential routes and explicit precedence; "
        "unsupported parallel alignment requires review.",
    ),
)


def ownership_issues(
    process: Process, assignments: list[Assignment], instant: datetime
) -> list[str]:
    active = [a for a in assignments if a.scope_id == process.id and a.effective(instant)]
    issues = []
    if process.require_accountable:
        accountable = [a for a in active if a.relationship == "accountable"]
        if not accountable:
            issues.append("Missing accountable owner")
        elif len({a.person_id for a in accountable}) > 1:
            issues.append("Conflicting active accountable owners")
    if process.require_responsible and not any(a.relationship == "responsible" for a in active):
        issues.append("Missing responsible executor")
    if not any(a.relationship == "resolution_owner" for a in active):
        issues.append("Resolution ownership is not defined")
    for assignment in assignments:
        if assignment.scope_id == process.id and assignment.delegate_of and assignment.valid_until:
            if assignment.valid_until <= instant and assignment.status != "revoked":
                issues.append("Expired delegation requires coverage review")
    return issues
