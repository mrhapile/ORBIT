"""Deterministic lifecycle reconstruction and conservative conformance evaluation."""

import hashlib
from collections import Counter, defaultdict
from datetime import datetime
from statistics import median

from pydantic import JsonValue

from continuum.domain.operations.models import (
    SOP,
    Analysis,
    Assignment,
    Case,
    Event,
    Finding,
    Instance,
)


def validate_sop(sop: SOP) -> list[str]:
    issues: list[str] = []
    ids = [activity.id for activity in sop.activities]
    known = set(ids)
    if len(known) != len(ids):
        issues.append("Duplicate activity identifiers")
    if not sop.trigger.strip() or not sop.completion.strip():
        issues.append("Start and completion conditions are required")
    if not sop.route and not sop.precedence:
        issues.append("A route or precedence constraints are required")
    referenced = set(sop.route)
    for before, after in sop.precedence + sop.separation_of_duties:
        referenced.update((before, after))
        if before == after:
            issues.append("Self-referential constraint requires review")
    for alternative in sop.alternatives:
        referenced.update(alternative.route)
        controls = {a.id for a in sop.activities if a.control}
        if not controls.issubset(alternative.route):
            issues.append(f"Alternative {alternative.name} omits mandatory controls")
    if referenced - known:
        issues.append("Invalid activity reference")
    if sop.route and any(a.required and a.id not in sop.route for a in sop.activities):
        issues.append("Required activity unreachable from standard route")
    counts = Counter(sop.route)
    for activity in sop.activities:
        if counts[activity.id] > 1 and not activity.repeat_allowed:
            issues.append(f"Unconfigured repetition: {activity.id}")
        if activity.control and not activity.evidence_requirement.strip():
            issues.append(f"Missing evidence requirement: {activity.id}")
    return issues


def minutes(start: datetime, end: datetime) -> float:
    return (end - start).total_seconds() / 60


def reconstruct(
    case: Case,
    events: list[Event],
    sop: SOP | None,
    assignments: list[Assignment],
    *,
    cutoff: datetime,
    complete_logging: bool,
) -> Analysis:
    warnings: list[str] = []
    findings: list[Finding] = []
    instances: list[Instance] = []
    groups: dict[str, list[Event]] = defaultdict(list)
    seen: dict[str, Event] = {}
    conflicting_ids: set[str] = set()
    for event in events:
        if case.id not in event.case_ids:
            continue
        previous = seen.get(event.id)
        if previous is not None and previous.model_dump_json() != event.model_dump_json():
            conflicting_ids.add(event.id)
        else:
            seen[event.id] = event
    relevant = [event for key, event in seen.items() if key not in conflicting_ids]
    uncertain = bool(conflicting_ids)
    if conflicting_ids:
        warnings.append("Conflicting duplicate event identifiers excluded")
    for event in relevant:
        if event.occurred_at is None:
            warnings.append(f"Missing event timestamp: {event.id}")
            uncertain = True
            continue
        if event.occurred_at > cutoff:
            continue
        if event.evidence_class != "observed" or event.verification_status != "verified":
            uncertain = True
            continue
        groups[event.step_instance].append(event)

    def emit(
        kind: str,
        classification: str,
        description: str,
        evidence: list[str],
        *,
        expected: str = "",
        uncertainty: str = "",
    ) -> None:
        finding = Finding(
            organization_id=case.organization_id,
            process_id=case.process_id,
            case_id=case.id,
            sop_id=sop.id if sop else None,
            kind=kind,
            classification=classification,  # type: ignore[arg-type]
            description=description,
            evidence_ids=evidence,
            expected=expected,
            uncertainty=uncertainty,
        )
        finding.fingerprint = hashlib.sha256(
            f"{case.organization_id}:{case.id}:{finding.detector_version}:{kind}:{description}".encode()
        ).hexdigest()
        finding.id = finding.fingerprint[:32]
        findings.append(finding)

    for step, records in sorted(groups.items()):
        starts = [e for e in records if e.lifecycle == "start"]
        ends = [e for e in records if e.lifecycle == "complete"]
        if len(starts) > 1 or len(ends) > 1 or len({e.activity for e in records}) != 1:
            warnings.append(f"Conflicting lifecycle records: {step}")
            emit(
                "lifecycle_conflict",
                "conflicting_evidence",
                f"Conflicting lifecycle: {step}",
                [e.id for e in records],
            )
            continue
        start = starts[0].occurred_at if starts else None
        end = ends[0].occurred_at if ends else None
        if start is not None and end is not None and end < start:
            warnings.append(f"Negative duration: {step}")
            emit(
                "invalid_duration",
                "conflicting_evidence",
                f"Negative duration: {step}",
                [e.id for e in records],
            )
            continue
        if start is None or end is None:
            warnings.append(f"Unmatched lifecycle: {step}")
        instances.append(
            Instance(
                step_instance=step,
                activity=records[0].activity,
                start=start,
                complete=end,
                actor_id=(ends[0].actor_id if ends else records[0].actor_id),
                evidence_ids=[e.id for e in records],
                processing_minutes=minutes(start, end)
                if start is not None and end is not None
                else None,
            )
        )
    instances.sort(key=lambda i: (i.start or i.complete or cutoff, i.step_instance))
    valid = [i for i in instances if i.start is not None and i.complete is not None]
    sequence = [i.activity for i in instances]
    start_times = [i.start for i in instances if i.start is not None]
    if len(start_times) != len(set(start_times)):
        warnings.append("Equivalent start timestamps: ordering is uncertain")
    intervals = sorted(
        (i.start, i.complete) for i in valid if i.start is not None and i.complete is not None
    )
    union = 0.0
    parallel = False
    waiting: list[float] = []
    waiting_activities: list[str] = []
    cursor = case.opened_at
    for item in valid:
        assert item.start is not None and item.complete is not None
        if item.start < case.opened_at:
            warnings.append(f"Activity precedes case opening: {item.step_instance}")
        gap = max(0.0, minutes(cursor, item.start))
        waiting.append(gap)
        waiting_activities.append(item.activity)
        if item.start < cursor and cursor != case.opened_at:
            parallel = True
        cursor = max(cursor, item.complete)
    if intervals:
        low, high = intervals[0]
        for start, end in intervals[1:]:
            if start < high:
                parallel = True
            if start <= high:
                high = max(high, end)
            else:
                union += minutes(low, high)
                low, high = start, end
        union += minutes(low, high)
    completed = (
        case.status == "complete"
        and bool(valid)
        and len(valid) == len(instances)
        and not warnings
        and not uncertain
    )
    evidence = [e.id for e in relevant if e.occurred_at is not None and e.occurred_at <= cutoff]
    if uncertain:
        warnings.append("Unverified, non-observed or undated evidence excluded from metrics")
    if sop is not None:
        defined = {a.id: a for a in sop.activities}
        present = {i.activity for i in valid}
        confident_absence = completed and complete_logging and not uncertain
        for activity in sop.activities:
            if activity.required and activity.id not in present:
                emit(
                    "missing_control" if activity.control else "missing_activity",
                    "confirmed_violation" if confident_absence else "evidence_gap",
                    f"Required activity has no verified completion: {activity.name}",
                    evidence,
                    expected=activity.evidence_requirement,
                    uncertainty=""
                    if confident_absence
                    else "Incomplete case or observation coverage",
                )
            repeated = [i for i in valid if i.activity == activity.id]
            if len(repeated) > 1 and not activity.repeat_allowed:
                emit(
                    "repeated_approval" if activity.approval else "rework",
                    "confirmed_violation",
                    f"Unconfigured repetition: {activity.name}",
                    [eid for i in repeated for eid in i.evidence_ids],
                )
            for instance in repeated:
                if activity.sla_minutes is not None and instance.processing_minutes is not None:
                    if instance.processing_minutes > activity.sla_minutes:
                        emit(
                            "sla",
                            "confirmed_delay",
                            f"Activity exceeds SLA: {activity.name}",
                            instance.evidence_ids,
                            expected=f"≤ {activity.sla_minutes} minutes",
                        )
                if activity.approval and instance.complete is not None:
                    authority = [
                        a
                        for a in assignments
                        if a.person_id == instance.actor_id
                        and a.scope_id in {sop.process_id, activity.id}
                        and a.relationship in {"approver", "decision_authority"}
                        and a.effective(instance.complete)
                    ]
                    if not authority:
                        configured = any(
                            a.scope_id in {sop.process_id, activity.id}
                            and a.relationship in {"approver", "decision_authority"}
                            for a in assignments
                        )
                        emit(
                            "approval_authority",
                            "confirmed_violation"
                            if configured and instance.actor_id
                            else "investigation_required",
                            f"No effective recorded approval authority: {activity.name}",
                            instance.evidence_ids,
                            uncertainty="Recorded participation does not establish authority",
                        )
        for unexpected_activity in set(sequence) - defined.keys():
            emit(
                "unexpected_activity",
                "confirmed_violation",
                f"Activity outside approved definition: {unexpected_activity}",
                evidence,
            )
        if completed and sop.route and sequence != sop.route:
            authorized = any(
                sequence == alt.route and case.authorization == alt.authorization
                for alt in sop.alternatives
            )
            if parallel:
                emit("route", "unsupported_assessment", "Parallel route requires review", evidence)
            else:
                emit(
                    "route",
                    "authorized_deviation" if authorized else "confirmed_violation",
                    "Approved alternative route"
                    if authorized
                    else "Route differs from approved paths",
                    evidence,
                )
        for before, after in sop.precedence:
            first = [i for i in valid if i.activity == before]
            second = [i for i in valid if i.activity == after]
            if first and second:
                end = max(i.complete for i in first if i.complete is not None)
                start = min(i.start for i in second if i.start is not None)
                if end >= start:
                    emit(
                        "precedence",
                        "evidence_gap" if end == start else "confirmed_violation",
                        f"Precedence requires review: {before} before {after}",
                        evidence,
                        uncertainty="Equivalent timestamps do not establish strict ordering"
                        if end == start
                        else "",
                    )
        for left, right in sop.separation_of_duties:
            actors_a = {i.actor_id for i in valid if i.activity == left and i.actor_id}
            actors_b = {i.actor_id for i in valid if i.activity == right and i.actor_id}
            if actors_a & actors_b:
                emit(
                    "separation_of_duties",
                    "confirmed_violation",
                    f"Same actor performed separated duties: {left}, {right}",
                    evidence,
                )
    conformance = "unassessed"
    if sop is not None:
        if any(f.classification == "confirmed_violation" for f in findings):
            conformance = "violated"
        elif (
            warnings
            or not completed
            or any(
                f.classification
                in {
                    "evidence_gap",
                    "investigation_required",
                    "conflicting_evidence",
                    "unsupported_assessment",
                }
                for f in findings
            )
        ):
            conformance = "indeterminate"
        else:
            conformance = "satisfied"
    longest = max(waiting) if waiting else None
    return Analysis(
        organization_id=case.organization_id,
        process_id=case.process_id,
        case_id=case.id,
        sop_id=sop.id if sop else None,
        cutoff=cutoff,
        instances=instances,
        sequence=sequence,
        waiting_minutes=waiting,
        total_waiting_minutes=sum(waiting),
        processing_minutes=sum(i.processing_minutes or 0 for i in valid),
        processing_union_minutes=union,
        elapsed_minutes=minutes(case.opened_at, cursor) if completed else None,
        observed_age_minutes=None if completed else max(0, minutes(case.opened_at, cutoff)),
        longest_waiting_minutes=longest,
        waiting_before=waiting_activities[waiting.index(longest)] if longest is not None else None,
        completed=completed,
        parallel=parallel,
        warnings=warnings,
        findings=findings,
        conformance=conformance,  # type: ignore[arg-type]
    )


def aggregate(analyses: list[Analysis]) -> dict[str, JsonValue]:
    elapsed = sorted(a.elapsed_minutes for a in analyses if a.elapsed_minutes is not None)
    variants: dict[tuple[str, ...], list[Analysis]] = defaultdict(list)
    transitions: Counter[tuple[str, str]] = Counter()
    for analysis in analyses:
        variants[tuple(analysis.sequence)].append(analysis)
        if not any("Equivalent" in warning for warning in analysis.warnings):
            transitions.update(zip(analysis.sequence, analysis.sequence[1:], strict=False))
    return {
        "case_count": len(analyses),
        "completed_cases": len(elapsed),
        "completion_rate": len(elapsed) / len(analyses) if analyses else None,
        "median_elapsed_minutes": median(elapsed) if elapsed else None,
        "p90_elapsed_minutes": elapsed[min(len(elapsed) - 1, int(len(elapsed) * 0.9))]
        if elapsed
        else None,
        "total_waiting_minutes": sum(a.total_waiting_minutes for a in analyses),
        "variants": [
            {
                "sequence": list(route),
                "count": len(items),
                "percentage": len(items) / len(analyses) * 100,
                "completed": sum(a.completed for a in items),
            }
            for route, items in sorted(variants.items())
        ],
        "directly_follows": [
            {"from": left, "to": right, "count": count}
            for (left, right), count in sorted(transitions.items())
        ],
        "limitations": [
            "Calendar elapsed time is not active labor.",
            "Observed transitions do not establish causality.",
            "Parallel critical-path attribution requires modeled dependencies.",
        ],
    }
