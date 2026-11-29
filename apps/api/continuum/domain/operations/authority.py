"""Evaluate recorded assignments without allowing a delegation to expand authority."""

from datetime import datetime

from continuum.domain.operations.models import Assignment

APPROVAL_RELATIONSHIPS = frozenset({"approver", "decision_authority"})
REPORTING_RELATIONSHIPS = frozenset({"reports_to", "functional_reporting"})


def within_authority(delegate: Assignment, parent: Assignment) -> bool:
    return (
        delegate.scope_id == parent.scope_id
        and delegate.relationship == parent.relationship
        and (parent.activity_id is None or parent.activity_id == delegate.activity_id)
        and delegate.valid_from >= parent.valid_from
        and (
            parent.valid_until is None
            or (delegate.valid_until is not None and delegate.valid_until <= parent.valid_until)
        )
        and (
            parent.approval_limit is None
            or (
                delegate.approval_limit is not None
                and delegate.approval_limit <= parent.approval_limit
                and delegate.currency == parent.currency
            )
        )
    )


def effective_authority(
    assignment: Assignment, registry: dict[str, Assignment], instant: datetime
) -> bool:
    visited: set[str] = set()
    current = assignment
    while current.effective(instant) and current.id not in visited:
        if current.delegate_of is None:
            return True
        visited.add(current.id)
        parent = registry.get(current.delegate_of)
        if (
            parent is None
            or current.grantor_person_id != parent.person_id
            or not within_authority(current, parent)
        ):
            return False
        current = parent
    return False
