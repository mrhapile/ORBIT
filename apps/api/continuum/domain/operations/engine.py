"""Deterministic lifecycle reconstruction and conservative conformance evaluation."""

import hashlib
from collections import Counter, defaultdict
from datetime import UTC, datetime
from math import ceil
from statistics import median

from pydantic import JsonValue

from continuum.domain.operations.authority import APPROVAL_RELATIONSHIPS, effective_authority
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
    successors: dict[str, set[str]] = defaultdict(set)
    incoming: Counter[str] = Counter()
    for before, after in sop.precedence:
        if after not in successors[before]:
            successors[before].add(after)
            incoming[after] += 1
    pending = [node for node in referenced if not incoming[node]]
    visited = 0
    while pending:
        node = pending.pop()
        visited += 1
        for after in successors[node]:
            incoming[after] -= 1
            if incoming[after] == 0:
                pending.append(after)
    if visited < len(referenced):
        issues.append("Strict precedence constraints contain a cycle")
    for alternative in sop.alternatives:
        referenced.update(alternative.route)
        controls = {a.id for a in sop.activities if a.control}
        if not controls.issubset(alternative.route):
            issues.append(f"Alternative {alternative.name} omits mandatory controls")
        alternative_counts = Counter(alternative.route)
        for activity in sop.activities:
            if alternative_counts[activity.id] > 1 and not activity.repeat_allowed:
                issues.append(f"Unconfigured repetition in alternative: {activity.id}")
    if referenced - known:
        issues.append("Invalid activity reference")
    alternative_steps = {step for alt in sop.alternatives for step in alt.route}
    if sop.route and any(
        (a.control and a.id not in sop.route)
        or (a.required and a.id not in sop.route and a.id not in alternative_steps)
        for a in sop.activities
    ):
        issues.append("Required activity unreachable from standard route")
    counts = Counter(sop.route)
    for activity in sop.activities:
        if counts[activity.id] > 1 and not activity.repeat_allowed:
            issues.append(f"Unconfigured repetition: {activity.id}")
        if activity.control and not activity.evidence_requirement.strip():
            issues.append(f"Missing evidence requirement: {activity.id}")
    return issues


def matches_route(sequence: list[str], route: list[str], sop: SOP) -> bool:
    """Allow omitted optional steps and consecutive repeats only when configured."""
    if sequence == route:
        return True
    activities = {activity.id: activity for activity in sop.activities}
    reachable = {0}
    for activity_id in route:
        activity = activities.get(activity_id)
        if activity is None:
            return False
        following = set(reachable) if not activity.required and not activity.control else set()
        for cursor in reachable:
            while cursor < len(sequence) and sequence[cursor] == activity_id:
                cursor += 1
                following.add(cursor)
                if not activity.repeat_allowed:
                    break
        if not following:
            return False
        reachable = following
    return len(sequence) in reachable


def _expected_route(sop: SOP, case: Case, sequence: list[str]) -> list[str]:
    """Select the standard or authorized alternative route expected for a case."""
    if not sop.alternatives or not sop.route:
        return sop.route
    standard_set = set(sop.route)
    seq_set = set(sequence)
    authorized_alts = [alt for alt in sop.alternatives if case.authorization == alt.authorization]
    for alt in authorized_alts:
        if matches_route(sequence, alt.route, sop):
            return alt.route
    for alt in authorized_alts:
        alt_set = set(alt.route)
        if seq_set & (alt_set - standard_set):
            return alt.route
        if case.status == "open" and seq_set and seq_set.issubset(alt_set) and not (
            seq_set & (standard_set - alt_set)
        ):
            return alt.route
    return sop.route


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
        authority_registry = {assignment.id: assignment for assignment in assignments}
        confident_absence = completed and complete_logging and not uncertain
        expected_route = _expected_route(sop, case, sequence)
        required_on_route = (
            set(expected_route) if expected_route else {a.id for a in sop.activities}
        )
        for activity in sop.activities:
            if (
                activity.control or (activity.required and activity.id in required_on_route)
            ) and activity.id not in present:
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
                    scoped = [
                        a
                        for a in assignments
                        if a.scope_id == sop.process_id
                        and a.activity_id in {None, activity.id}
                        and a.relationship in APPROVAL_RELATIONSHIPS
                    ]
                    effective = [
                        a
                        for a in scoped
                        if a.person_id == instance.actor_id
                        and effective_authority(a, authority_registry, instance.complete)
                    ]
                    amount = case.attributes.get("approval_amount")
                    currency = case.attributes.get("currency")
                    known_amount = (
                        isinstance(amount, (int, float))
                        and not isinstance(amount, bool)
                        and amount >= 0
                    )
                    if not any(
                        a.approval_limit is None
                        or (
                            known_amount
                            and isinstance(amount, (int, float))
                            and isinstance(currency, str)
                            and currency == a.currency
                            and amount <= a.approval_limit
                        )
                        for a in effective
                    ):
                        incomplete_limit = bool(effective) and (
                            not known_amount
                            or not isinstance(currency, str)
                            or any(a.currency is None for a in effective)
                        )
                        emit(
                            "approval_authority",
                            "confirmed_violation"
                            if scoped and instance.actor_id and not incomplete_limit
                            else "investigation_required",
                            f"No effective recorded approval authority: {activity.name}",
                            instance.evidence_ids,
                            uncertainty=(
                                "Approval amount or currency is unknown"
                                if incomplete_limit
                                else "Recorded participation does not establish authority"
                            ),
                        )
        for unexpected_activity in set(sequence) - defined.keys():
            emit(
                "unexpected_activity",
                "confirmed_violation",
                f"Activity outside approved definition: {unexpected_activity}",
                evidence,
            )
        if completed and sop.route and not matches_route(sequence, sop.route, sop):
            authorized = any(
                matches_route(sequence, alt.route, sop) and case.authorization == alt.authorization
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


def p90(values: list[float]) -> float | None:
    return sorted(values)[ceil(len(values) * 0.9) - 1] if values else None


def aggregate(analyses: list[Analysis]) -> dict[str, JsonValue]:
    elapsed = sorted(a.elapsed_minutes for a in analyses if a.elapsed_minutes is not None)
    waiting = [a.total_waiting_minutes for a in analyses if a.completed]
    ages = [a.observed_age_minutes for a in analyses if a.observed_age_minutes is not None]
    variants: dict[tuple[str, ...], list[Analysis]] = defaultdict(list)
    transitions: Counter[tuple[str, str]] = Counter()
    affected: dict[str, set[str]] = defaultdict(set)
    stage_cases: dict[str, set[str]] = defaultdict(set)
    stage_waits: dict[str, list[float]] = defaultdict(list)
    completion_days: Counter[str] = Counter()
    counts: Counter[str] = Counter()
    finding_cases: dict[str, set[str]] = defaultdict(set)
    for analysis in analyses:
        variants[tuple(analysis.sequence)].append(analysis)
        if not any("Equivalent" in warning for warning in analysis.warnings):
            transitions.update(zip(analysis.sequence, analysis.sequence[1:], strict=False))
        counts["with_data_warnings"] += bool(analysis.warnings)
        counts[analysis.conformance] += 1
        for finding in analysis.findings:
            finding_cases[finding.kind].add(analysis.case_id)
        if analysis.completed:
            finish = max(i.complete for i in analysis.instances if i.complete is not None)
            completion_days[finish.astimezone(UTC).date().isoformat()] += 1
        if analysis.completed and not analysis.parallel:
            paired = [i for i in analysis.instances if i.processing_minutes is not None]
            for instance, gap in zip(paired, analysis.waiting_minutes, strict=True):
                activity = instance.activity
                stage_cases[activity].add(analysis.case_id)
                stage_waits[activity].append(gap)
                if gap > 0:
                    affected[activity].add(analysis.case_id)
    stage_rows: list[dict[str, JsonValue]] = [
        {
            "activity": activity,
            "observations": len(gaps),
            "eligible_cases": len(stage_cases[activity]),
            "affected_cases": len(affected[activity]),
            "affected_proportion": len(affected[activity]) / len(stage_cases[activity]),
            "total_waiting_minutes": sum(gaps),
            "median_waiting_minutes": median(gaps),
            "p90_waiting_minutes": p90(gaps),
        }
        for activity, gaps in sorted(stage_waits.items(), key=lambda item: (-sum(item[1]), item[0]))
    ]
    return {
        "case_count": len(analyses),
        "completed_cases": len(elapsed),
        "completion_rate": len(elapsed) / len(analyses) if analyses else None,
        "median_elapsed_minutes": median(elapsed) if elapsed else None,
        "p90_elapsed_minutes": p90(elapsed),
        "incomplete_cases": len(analyses) - len(elapsed),
        "median_case_age_minutes": median(ages) if ages else None,
        "p90_case_age_minutes": p90(ages),
        "median_total_waiting_minutes": median(waiting) if waiting else None,
        "p90_total_waiting_minutes": p90(waiting),
        "total_waiting_minutes": sum(a.total_waiting_minutes for a in analyses),
        "throughput_by_utc_day": dict(completion_days),
        "stage_waiting": list(stage_rows),
        "data_quality": dict(counts),
        "cases_by_finding_type": {kind: len(cases) for kind, cases in finding_cases.items()},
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
            "Stage waiting uses complete sequential cases. More data is needed to assess capacity.",
        ],
    }
