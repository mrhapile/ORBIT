"""Tenant-scoped operational use cases and conservative evidence access."""

import hashlib
import hmac
import json
import secrets
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from statistics import median
from typing import TypeVar, cast

from pydantic import JsonValue

from continuum.application.operations.ports import OperationsRepository
from continuum.application.sessions import InvalidCredentials, RateLimited, SlidingLimiter
from continuum.domain.identity import USERNAME_PATTERN, password_digest
from continuum.domain.operations.authority import (
    APPROVAL_RELATIONSHIPS,
    REPORTING_RELATIONSHIPS,
    effective_authority,
    within_authority,
)
from continuum.domain.operations.detectors import ownership_issues
from continuum.domain.operations.engine import aggregate, reconstruct, validate_sop
from continuum.domain.operations.models import (
    PERMISSIONS,
    SOP,
    Analysis,
    Assignment,
    CapacityAllocation,
    Case,
    Dataset,
    Entity,
    Event,
    EvidenceRecord,
    ExtractionProposal,
    Finding,
    Investigation,
    Organization,
    OwnershipAssessment,
    Person,
    Process,
    Record,
    Role,
    Scenario,
    Source,
    Target,
    Unit,
    identifier,
    now,
)

T = TypeVar("T", bound=Entity)
RESOURCE_TYPES: dict[str, type[Entity]] = {
    "evidence": EvidenceRecord,
    "reviews": ExtractionProposal,
    "people": Person,
    "units": Unit,
    "assignments": Assignment,
    "processes": Process,
    "sops": SOP,
    "sources": Source,
    "cases": Case,
    "events": Event,
    "analyses": Analysis,
    "findings": Finding,
    "investigations": Investigation,
    "targets": Target,
    "capacity": CapacityAllocation,
    "scenarios": Scenario,
}
WRITE_PERMISSION = {
    "people": "structure",
    "units": "structure",
    "assignments": "structure",
    "processes": "sop",
    "sops": "sop",
    "sources": "sources",
    "investigations": "resolve",
    "targets": "scenario",
    "capacity": "structure",
    "scenarios": "scenario",
}
CURRENT_FINDING_STATES = {"active", "under_investigation", "reopened", "stale"}


class Forbidden(Exception):
    """Access unavailable without revealing resource existence."""


class InputsChanged(ValueError):
    """Prepared work no longer matches the current organization revision."""


class LeaseLost(Exception):
    """A cancelled or expired attempt must discard its prepared work."""


def noop(_progress: int) -> None:
    """Synchronous CLI work needs no job heartbeat."""


def select_applicable_sop(
    sops: list[SOP], process_id: str, opened_at: datetime
) -> SOP | None:
    """Select the latest effective approved SOP covering case opening."""
    applicable = [
        s
        for s in sops
        if s.process_id == process_id
        and s.status in {"approved", "active", "superseded"}
        and s.effective_from is not None
        and s.effective_from <= opened_at
        and (s.effective_until is None or opened_at < s.effective_until)
        and s.approved_at is not None
    ]
    return max(
        applicable,
        key=lambda s: (cast(datetime, s.effective_from), s.version),
        default=None,
    )


@dataclass
class Publication:
    records: list[tuple[str, Entity, list[tuple[str, str]] | None]] = field(default_factory=list)
    keys: list[tuple[str, str, str, str, str]] = field(default_factory=list)
    sources: set[str] = field(default_factory=set)
    required_permissions: set[str] = field(default_factory=set)
    result: dict[str, JsonValue] = field(default_factory=dict)


@dataclass
class Visibility:
    sources: dict[str, bool] = field(default_factory=dict)
    cases: dict[str, bool] = field(default_factory=dict)
    case_event_sources: dict[str, set[str]] | None = None


class OperationsService:
    def __init__(self, repository: OperationsRepository, secret: bytes):
        if len(secret) < 32:
            raise ValueError("Operational session secret requires at least 32 bytes")
        self.repo = repository
        self.secret = secret
        self.login_limiter = SlidingLimiter(10, 60)
        self.global_login_limiter = SlidingLimiter(120, 60)
        self.request_limiter = SlidingLimiter(120, 60)
        self.dummy_salt = secrets.token_bytes(16)
        self.password_slots = threading.BoundedSemaphore(4)

    def provision(self, username: str, password: str) -> str:
        if not USERNAME_PATTERN.fullmatch(username) or not 12 <= len(password) <= 128:
            raise ValueError("Use a valid username and a password of 12–128 characters")
        salt = secrets.token_bytes(16)
        return self.repo.create_user(username, salt, password_digest(password, salt))

    def sign_in(self, username: str, password: str, remote: str) -> tuple[str, str, str]:
        self.login_limiter.check(remote)
        self.global_login_limiter.check("all")
        account = self.repo.user(username)
        if not self.password_slots.acquire(blocking=False):
            raise RateLimited()
        try:
            digest = password_digest(password, account[1] if account else self.dummy_salt)
        finally:
            self.password_slots.release()
        if account is None or not hmac.compare_digest(account[2], digest):
            raise InvalidCredentials()
        raw = secrets.token_urlsafe(32)
        signature = hmac.digest(self.secret, raw.encode(), "sha256").hex()
        token = f"{raw}.{signature}"
        self.repo.save_session(
            hashlib.sha256(token.encode()).hexdigest(), account[0], int(time.time()) + 3600
        )
        self.repo.audit(None, account[0], "session.started", None)
        return token, account[0], username

    def authenticate(self, token: str | None) -> tuple[str, str]:
        if token is None or len(token) != 108 or not token.isascii():
            raise InvalidCredentials()
        raw, _, signature = token.partition(".")
        if not hmac.compare_digest(
            hmac.digest(self.secret, raw.encode(), "sha256").hex(), signature
        ):
            raise InvalidCredentials()
        session = self.repo.session(hashlib.sha256(token.encode()).hexdigest(), int(time.time()))
        if session is None:
            raise InvalidCredentials()
        self.request_limiter.check(session[0])
        return session

    def sign_out(self, token: str) -> None:
        self.repo.revoke_session(hashlib.sha256(token.encode()).hexdigest())

    def authorize(self, org: str, user: str, permission: str = "read") -> Role:
        role = self.repo.role(org, user)
        if role is None or permission not in PERMISSIONS[role]:
            raise Forbidden()
        return role

    def organizations(self, user: str) -> list[Organization]:
        return self.repo.organizations(user)

    def create_organization(self, user: str, organization: Organization) -> Organization:
        organization.id = identifier()
        self.repo.create_organization(organization, user)
        return organization

    def source_allowed(self, org: str, user: str, source_id: str) -> bool:
        try:
            source = Source.model_validate(self.repo.get(org, "sources", source_id).data)
        except LookupError:
            return False
        return source.status == "active" and (
            not source.allowed_user_ids or user in source.allowed_user_ids
        )

    def visible(
        self, org: str, user: str, record: Record, visibility: Visibility | None = None
    ) -> bool:
        visibility = visibility or Visibility()

        def source_visible(source_id: str) -> bool:
            if source_id not in visibility.sources:
                visibility.sources[source_id] = self.source_allowed(org, user, source_id)
            return visibility.sources[source_id]

        def case_visible(case_id: str) -> bool:
            if case_id not in visibility.cases:
                try:
                    case = self.repo.get(org, "cases", case_id)
                    visibility.cases[case_id] = source_visible(str(case.data["source_id"]))
                except LookupError:
                    visibility.cases[case_id] = False
            return visibility.cases[case_id]

        data = record.data
        if record.kind == "imports":
            return data.get("submitted_by") == user and source_visible(str(data["source_id"]))
        if record.kind in {"cases", "events", "evidence", "reviews"}:
            if not source_visible(str(data["source_id"])):
                return False
            if record.kind == "events":
                return all(case_visible(case_id) for case_id in cast(list[str], data["case_ids"]))
            if record.kind == "reviews":
                candidate = cast(dict[str, JsonValue], data["candidate"])
                return all(
                    case_visible(case_id) for case_id in cast(list[str], candidate["case_ids"])
                )
            return True
        if record.kind in {"analyses", "findings"}:
            case_id = data.get("case_id")
            if not case_id:
                return data.get("kind") == "ownership" and not data.get("evidence_ids")
            if not case_visible(str(case_id)):
                return False
            if visibility.case_event_sources is None:
                index: dict[str, set[str]] = defaultdict(set)
                case_sources = {
                    case.id: str(case.data["source_id"])
                    for case in self.repo.list_records(org, "cases")
                }
                for event in self.repo.list_records(org, "events"):
                    # A multi-case event may reference cases with separate source grants.
                    related = cast(list[str], event.data.get("case_ids", []))
                    sources = {
                        str(event.data["source_id"]),
                        *(case_sources.get(case_ref, "") for case_ref in related),
                    }
                    for case_ref in related:
                        index[case_ref].update(sources)
                visibility.case_event_sources = index
            return all(
                source_visible(source)
                for source in visibility.case_event_sources.get(str(case_id), ())
            )
        if record.kind == "investigations":
            try:
                return self.visible(
                    org, user, self.repo.get(org, "findings", str(data["finding_id"])), visibility
                ) and all(
                    self.visible(org, user, self.repo.get(org, "events", str(event_id)), visibility)
                    for event_id in cast(list[str], data.get("evidence_ids", []))
                )
            except LookupError:
                return False
        if record.kind == "sources":
            return source_visible(record.id) or (
                self.repo.role(org, user) in {Role.OWNER, Role.ADMIN}
                and data.get("status") == "withdrawn"
            )
        return True

    def list_records(self, org: str, user: str, kind: str) -> list[Record]:
        self.authorize(org, user)
        if kind not in RESOURCE_TYPES and kind != "imports":
            raise LookupError("Resource unavailable")
        visibility = Visibility()
        return [
            r for r in self.repo.list_records(org, kind) if self.visible(org, user, r, visibility)
        ]

    def get(self, org: str, user: str, kind: str, record_id: str) -> Record:
        self.authorize(org, user)
        record = self.repo.get(org, kind, record_id)
        if not self.visible(org, user, record):
            raise LookupError("Record unavailable")
        return record

    def load(self, org: str, user: str, kind: str, record_id: str, model: type[T]) -> T:
        return model.model_validate(self.get(org, user, kind, record_id).data)

    def process_scope(self, org: str, user: str, process_id: str) -> None:
        if self.repo.role(org, user) != Role.PROCESS:
            return
        people = [Person.model_validate(r.data) for r in self.repo.list_records(org, "people")]
        person_ids = {p.id for p in people if p.user_id == user}
        assignments = self.assignments(org)
        instant = now()
        if not any(
            a.person_id in person_ids
            and a.scope_id == process_id
            and a.activity_id is None
            and a.relationship == "process_owner"
            and effective_authority(a, assignments, instant)
            for a in assignments.values()
        ):
            raise Forbidden()

    def assignments(self, org: str) -> dict[str, Assignment]:
        return {
            record.id: Assignment.model_validate(record.data)
            for record in self.repo.list_records(org, "assignments")
        }

    def save(
        self, org: str, user: str, kind: str, entity: Entity, *, updating: bool = False
    ) -> Entity:
        permission = WRITE_PERMISSION.get(kind)
        if permission is None:
            raise Forbidden()
        self.authorize(org, user, permission)
        with self.repo.transaction():
            self.authorize(org, user, permission)
            links: list[tuple[str, str]] = []
            entity.organization_id = org
            if not updating:
                entity.id = identifier()
                entity.created_at = now()
            else:
                prior = self.get(org, user, kind, entity.id)
                entity.created_at = Entity.model_validate(
                    {k: v for k, v in prior.data.items() if k in Entity.model_fields}
                ).created_at
            if isinstance(entity, Person):
                links.extend((value, "unit") for value in entity.unit_ids + entity.role_ids)
                for unit in entity.unit_ids + entity.role_ids:
                    self.get(org, user, "units", unit)
                if entity.user_id and entity.user_id not in {
                    m["user_id"] for m in self.repo.members(org)
                }:
                    raise ValueError("Person user must be an organization member")
            elif isinstance(entity, Unit):
                if entity.parent_id:
                    self.get(org, user, "units", entity.parent_id)
                    ancestor: str | None = entity.parent_id
                    seen = {entity.id}
                    while ancestor:
                        if ancestor in seen:
                            raise ValueError("Unit hierarchy cannot contain cycles")
                        seen.add(ancestor)
                        ancestor = Unit.model_validate(
                            self.repo.get(org, "units", ancestor).data
                        ).parent_id
                    links.append((entity.parent_id, "parent"))
            elif isinstance(entity, Process):
                if self.repo.role(org, user) == Role.PROCESS:
                    if not updating:
                        raise Forbidden()
                    self.process_scope(org, user, entity.id)
            elif isinstance(entity, Assignment):
                links = self.validate_assignment(org, user, entity, updating)
            elif isinstance(entity, (SOP, Target, Scenario)):
                self.get(org, user, "processes", entity.process_id)
                self.process_scope(org, user, entity.process_id)
                links.append((entity.process_id, "process"))
                if isinstance(entity, SOP):
                    if updating:
                        old = self.load(org, user, "sops", entity.id, SOP)
                        if old.status != "draft":
                            raise ValueError("Only drafts can be edited; create a new version")
                    if entity.status != "draft" or entity.approved_by or entity.approved_at:
                        raise ValueError("SOP approval requires the governance action")
                    versions = [
                        SOP.model_validate(r.data)
                        for r in self.repo.list_records(org, "sops")
                        if r.data.get("process_id") == entity.process_id and r.id != entity.id
                    ]
                    if not updating:
                        entity.version = max((v.version for v in versions), default=0) + 1
                if isinstance(entity, Target) and entity.owner_id:
                    self.get(org, user, "people", entity.owner_id)
                    links.append((entity.owner_id, "owner"))
                if isinstance(entity, Scenario):
                    if entity.status != "draft":
                        raise ValueError("Scenario governance is required for status changes")
                    if updating:
                        prior_scenario = self.load(org, user, "scenarios", entity.id, Scenario)
                        if prior_scenario.status != "draft":
                            raise ValueError("Create a new proposal to change a reviewed scenario")
                    if entity.resolution_owner_id:
                        self.get(org, user, "people", entity.resolution_owner_id)
                        links.append((entity.resolution_owner_id, "resolution_owner"))
                    if not self.scenario_procedures(org, user, entity):
                        raise ValueError("Select an activity in an approved procedure")
            elif isinstance(entity, CapacityAllocation):
                self.get(org, user, "processes", entity.process_id)
                self.get(org, user, "people", entity.person_id)
                for record in self.repo.list_records(org, "capacity"):
                    prior_allocation = CapacityAllocation.model_validate(record.data)
                    if (
                        prior_allocation.id != entity.id
                        and prior_allocation.person_id == entity.person_id
                        and prior_allocation.valid_from <= entity.valid_until
                        and entity.valid_from <= prior_allocation.valid_until
                    ):
                        raise ValueError("A person's availability allocations cannot overlap")
                links.extend([(entity.process_id, "process"), (entity.person_id, "person")])
            elif isinstance(entity, Source):
                if entity.provider != "manual" and entity.complete_logging:
                    raise ValueError(
                        "Connected communication sources cannot declare complete lifecycle coverage"
                    )
                if not entity.sharing_consent and set(entity.allowed_user_ids) - {user}:
                    raise ValueError("Sharing evidence requires explicit source consent")
                members = {m["user_id"] for m in self.repo.members(org)}
                if set(entity.allowed_user_ids) - members:
                    raise ValueError("Source grants must reference members")
                if updating:
                    old_source = self.load(org, user, "sources", entity.id, Source)
                    if old_source.status == "withdrawn":
                        raise ValueError("Withdrawn sources cannot be reactivated")
                if not entity.sharing_consent and not entity.allowed_user_ids:
                    entity.allowed_user_ids = [user]
            elif isinstance(entity, Investigation):
                finding = self.load(org, user, "findings", entity.finding_id, Finding)
                self.process_scope(org, user, finding.process_id)
                links.append((entity.finding_id, "finding"))
                if entity.resolution_owner_id:
                    self.get(org, user, "people", entity.resolution_owner_id)
                    links.append((entity.resolution_owner_id, "resolution_owner"))
                for evidence_id in entity.evidence_ids:
                    self.get(org, user, "events", evidence_id)
                    links.append((evidence_id, "evidence"))
                if updating:
                    prior_investigation = self.load(
                        org, user, "investigations", entity.id, Investigation
                    )
                    allowed = {
                        "open": {"under_review", "evidence_requested", "confirmed", "dismissed"},
                        "under_review": {
                            "evidence_requested",
                            "confirmed",
                            "dismissed",
                            "corrective_action_proposed",
                        },
                        "evidence_requested": {"under_review", "confirmed", "dismissed"},
                        "confirmed": {
                            "corrective_action_proposed",
                            "resolved",
                            "evidence_requested",
                        },
                        "corrective_action_proposed": {"resolved", "under_review"},
                        "resolved": {"reopened"},
                        "dismissed": {"reopened"},
                        "reopened": {
                            "under_review",
                            "evidence_requested",
                            "confirmed",
                            "dismissed",
                        },
                    }
                    if (
                        entity.status != prior_investigation.status
                        and entity.status not in allowed[prior_investigation.status]
                    ):
                        raise ValueError("Invalid investigation lifecycle transition")
                    if not entity.rationale.strip():
                        raise ValueError("Investigation changes require rationale")
                    if entity.finding_id != prior_investigation.finding_id:
                        raise ValueError("An investigation cannot change its finding")
                elif entity.status != "open":
                    raise ValueError("New investigations begin open")
            self.repo.put(org, kind, entity, user, links)
            if isinstance(entity, Investigation):
                lifecycle = {
                    "resolved": "resolved",
                    "dismissed": "dismissed",
                    "reopened": "reopened",
                }.get(entity.status, "under_investigation")
                finding.lifecycle = lifecycle  # type: ignore[assignment]
                self.repo.put(org, "findings", finding, user)
            if isinstance(entity, Source) and entity.status == "withdrawn":
                # All pending jobs in this organization are cancelled conservatively.
                self.repo.cancel_pending(org)
                self.repo.audit(org, user, "source.withdrawn", entity.id)
            return entity

    def validate_assignment(
        self, org: str, user: str, assignment: Assignment, updating: bool
    ) -> list[tuple[str, str]]:
        person = self.load(org, user, "people", assignment.person_id, Person)
        if assignment.relationship in REPORTING_RELATIONSHIPS:
            self.get(org, user, "people", assignment.scope_id)
            if assignment.scope_id == person.id or assignment.activity_id or assignment.delegate_of:
                raise ValueError("Reporting relationships require two distinct people")
        else:
            self.get(org, user, "processes", assignment.scope_id)
        if assignment.activity_id and not any(
            record.data.get("process_id") == assignment.scope_id
            and any(
                activity.id == assignment.activity_id
                for activity in SOP.model_validate(record.data).activities
            )
            for record in self.repo.list_records(org, "sops")
        ):
            raise ValueError("Select an activity defined in the scoped process")
        if assignment.approval_limit is not None and (
            not assignment.currency or assignment.relationship not in APPROVAL_RELATIONSHIPS
        ):
            raise ValueError("Monetary limits require approval authority and a currency")
        links = [(person.id, "person"), (assignment.scope_id, "scope")]
        assignment.assigned_by = user
        if updating:
            prior = self.load(org, user, "assignments", assignment.id, Assignment)
            if prior.delegate_of or assignment.delegate_of:
                raise ValueError("Use delegation decisions for an existing delegated assignment")
            if prior.status == "revoked" and assignment.status != "revoked":
                raise ValueError("Create a new assignment to restore revoked authority")
            assignment.revoked_at = prior.revoked_at
        else:
            assignment.revoked_at = None
        if assignment.status == "revoked" and assignment.revoked_at is None:
            assignment.revoked_at = now()
        assignment.grantor_person_id, assignment.accepted_at = None, None
        if assignment.delegate_of:
            registry = self.assignments(org)
            parent = registry.get(assignment.delegate_of)
            if parent is None:
                raise LookupError("Assignment unavailable")
            grantor = self.load(org, user, "people", parent.person_id, Person)
            if grantor.user_id != user:
                raise Forbidden()
            if (
                person.user_id is None
                or person.user_id == grantor.user_id
                or assignment.valid_until is None
                or not within_authority(assignment, parent)
                or not effective_authority(parent, registry, now())
            ):
                raise ValueError("Delegation requires a member and a narrower effective grant")
            assignment.status = "proposed"
            assignment.grantor_person_id = grantor.id
            links.extend([(parent.id, "delegation"), (grantor.id, "grantor")])
        return links

    def decide_delegation(
        self, org: str, user: str, assignment_id: str, action: str, rationale: str
    ) -> Assignment:
        with self.repo.transaction():
            assignment = self.load(org, user, "assignments", assignment_id, Assignment)
            if not assignment.delegate_of or not assignment.grantor_person_id:
                raise ValueError("Assignment has no recorded delegation grant")
            delegate = self.load(org, user, "people", assignment.person_id, Person)
            grantor = self.load(org, user, "people", assignment.grantor_person_id, Person)
            instant = now()
            if action == "accept" and assignment.status == "proposed":
                if delegate.user_id != user:
                    raise Forbidden()
                registry = self.assignments(org)
                parent = registry[assignment.delegate_of]
                if (
                    assignment.valid_until is None
                    or instant >= assignment.valid_until
                    or not effective_authority(parent, registry, instant)
                    or not within_authority(assignment, parent)
                ):
                    raise ValueError("Delegation has expired or its authority changed")
                assignment.status, assignment.accepted_at = "approved", instant
            elif action == "revoke" and assignment.status != "revoked":
                if user not in {delegate.user_id, grantor.user_id}:
                    self.authorize(org, user, "structure")
                assignment.status, assignment.revoked_at = "revoked", instant
            else:
                raise ValueError("Invalid delegation decision")
            self.repo.put(org, "assignments", assignment, user)
            self.repo.audit(org, user, f"delegation.{action}", assignment.id, {"reason": rationale})
            return assignment

    def sop_action(
        self,
        org: str,
        user: str,
        sop_id: str,
        action: str,
        rationale: str,
        effective_from: datetime | None = None,
        *,
        fixture_time: datetime | None = None,
    ) -> SOP:
        self.authorize(org, user, "sop")
        with self.repo.transaction():
            if fixture_time is not None and not any(
                organization.id == org and organization.synthetic
                for organization in self.organizations(user)
            ):
                raise Forbidden()
            instant = fixture_time or now()
            sop = self.load(org, user, "sops", sop_id, SOP)
            self.process_scope(org, user, sop.process_id)
            if action == "new-version":
                clone = sop.model_copy(deep=True)
                clone.status, clone.approved_by, clone.approved_at = "draft", None, None
                clone.effective_until = None
                return cast(SOP, self.save(org, user, "sops", clone))
            if action == "submit-review" and sop.status == "draft":
                issues = validate_sop(sop)
                if issues:
                    raise ValueError("; ".join(issues))
                owners = self.assignments(org)
                if not any(
                    a.scope_id == sop.process_id
                    and a.activity_id is None
                    and a.relationship == "accountable"
                    and effective_authority(a, owners, instant)
                    for a in owners.values()
                ):
                    raise ValueError("Effective accountable ownership is required")
                sop.status = "in_review"
            elif action == "approve" and sop.status == "in_review":
                self.authorize(org, user, "approve")
                people = {
                    r.id
                    for r in self.repo.list_records(org, "people")
                    if r.data.get("user_id") == user
                }
                assignments = self.assignments(org)
                if not any(
                    a.person_id in people
                    and a.scope_id == sop.process_id
                    and a.activity_id is None
                    and a.relationship in APPROVAL_RELATIONSHIPS
                    and a.approval_limit is None
                    and effective_authority(a, assignments, instant)
                    for a in assignments.values()
                ):
                    raise Forbidden()
                if not rationale.strip():
                    raise ValueError("Approval rationale is required")
                if effective_from is None or effective_from.tzinfo is None:
                    raise ValueError("An explicit timezone-aware effective date is required")
                sop.status, sop.approved_by, sop.approved_at = "approved", user, instant
                sop.effective_from, sop.rationale = effective_from, rationale
            elif action == "activate" and sop.status == "approved":
                if sop.effective_from is None or sop.effective_from > instant:
                    raise ValueError("Future-effective SOP cannot be activated")
                for record in self.repo.list_records(org, "sops"):
                    prior_sop = SOP.model_validate(record.data)
                    if (
                        prior_sop.process_id == sop.process_id
                        and prior_sop.status == "active"
                        and prior_sop.id != sop.id
                    ):
                        prior_sop.status = "superseded"
                        prior_sop.effective_until = sop.effective_from
                        self.repo.put(org, "sops", prior_sop, user)
                sop.status = "active"
            elif action == "supersede" and sop.status == "active":
                sop.status = "superseded"
                sop.effective_until = instant
            elif action == "archive" and sop.status in {"draft", "superseded"}:
                sop.status = "archived"
            else:
                raise ValueError("Invalid SOP lifecycle transition")
            self.repo.put(org, "sops", sop, user, [(sop.process_id, "process")])
            if action in {"approve", "activate"}:
                self._bind_unlinked_cases(org, user, sop.process_id)
            self.repo.audit(org, user, f"sop.{action}", sop.id, {"rationale": rationale})
            return sop

    def _bind_unlinked_cases(self, org: str, user: str, process_id: str) -> None:
        """Bind previously unlinked cases when a newly governed SOP covers their opening time."""
        sops = [
            SOP.model_validate(record.data)
            for record in self.repo.list_records(org, "sops")
            if record.data.get("process_id") == process_id
        ]
        for record in self.repo.list_records(org, "cases"):
            if record.data.get("process_id") != process_id or record.data.get("sop_id") is not None:
                continue
            case = Case.model_validate(record.data)
            selected = select_applicable_sop(sops, process_id, case.opened_at)
            if selected is None:
                continue
            case.sop_id = selected.id
            self.repo.put(
                org,
                "cases",
                case,
                user,
                [(case.source_id, "source"), (case.process_id, "process"), (selected.id, "sop")],
            )

    def preview_import(self, org: str, user: str, dataset: Dataset) -> Record:
        self.authorize(org, user, "import")
        source = self.load(org, user, "sources", dataset.source_id, Source)
        if not source.retention_consent:
            raise ValueError("Explicit retention consent is required")
        self.get(org, user, "processes", dataset.process_id)
        if dataset.people:
            self.authorize(org, user, "structure")
        if dataset.sops:
            self.authorize(org, user, "sop")
        if source.status != "active":
            raise LookupError("Source unavailable")
        imported_people = {p.external_id for p in dataset.people if p.external_id}
        if len(imported_people) != len(dataset.people):
            raise ValueError("Imported people require unique external IDs")
        keys = [case.external_id for case in dataset.cases]
        if len(set(keys)) != len(keys):
            raise ValueError("Conflicting duplicate case identifiers")
        event_ids: dict[str, str] = {}
        for event in dataset.events:
            digest = self.content_hash(
                event, {"id", "organization_id", "created_at", "observed_at", "source_version_id"}
            )
            if event.external_id in event_ids and event_ids[event.external_id] != digest:
                raise ValueError("Conflicting duplicate event identifiers")
            event_ids[event.external_id] = digest
            if set(event.case_ids) - set(keys):
                raise ValueError("Unresolved case reference")
            if event.actor_id and event.actor_id not in imported_people:
                self.get(org, user, "people", event.actor_id)
        preview = Entity(organization_id=org)
        record_data = dataset.model_dump(mode="json")
        record_data.update(preview.model_dump(mode="json"))
        record_data["status"] = "validated"
        record_data["submitted_by"] = user
        # Generic validated import records are immutable staging envelopes.
        envelope = ImportEnvelope.model_validate(record_data)
        self.repo.put(
            org, "imports", envelope, user, [(source.id, "source"), (dataset.process_id, "process")]
        )
        return self.repo.get(org, "imports", envelope.id)

    @staticmethod
    def content_hash(entity: Entity, exclude: set[str]) -> str:
        return hashlib.sha256(
            json.dumps(
                entity.model_dump(mode="json", exclude=exclude),
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()

    def confirm_import(self, org: str, user: str, import_id: str, token: str | None = None) -> str:
        self.authorize(org, user, "import")
        record = self.repo.get(org, "imports", import_id)
        if record.data.get("submitted_by") != user:
            raise Forbidden()
        if not self.source_allowed(org, user, str(record.data["source_id"])):
            raise LookupError("Source unavailable")
        return self.enqueue(org, user, "import", import_id, {"import_id": import_id}, token)

    def enqueue(
        self,
        org: str,
        user: str,
        kind: str,
        key: str,
        payload: dict[str, JsonValue],
        token: str | None,
    ) -> str:
        if token is not None:
            session_hash = hashlib.sha256(token.encode()).hexdigest()
            payload = {**payload, "session_hash": session_hash}
            key += f":{session_hash}"
        return self.repo.enqueue(org, user, kind, key, payload)

    def execute_import(self, org: str, user: str, import_id: str) -> dict[str, JsonValue]:
        revision = self.repo.publication_revision(org)
        plan = self.prepare_import(org, user, import_id)
        with self.repo.transaction():
            self.publish(org, user, "import", revision, plan)
        return plan.result

    def prepare_import(
        self, org: str, user: str, import_id: str, checkpoint: Callable[[int], None] = noop
    ) -> Publication:
        self.authorize(org, user, "import")
        plan = Publication()
        envelope = ImportEnvelope.model_validate(self.repo.get(org, "imports", import_id).data)
        if envelope.submitted_by != user:
            raise Forbidden()
        self.get(org, user, "processes", envelope.process_id)
        source = self.load(org, user, "sources", envelope.source_id, Source)
        if source.status != "active" or not source.retention_consent:
            raise Forbidden()
        plan.sources.add(source.id)
        actor_map: dict[str, str] = {}
        if envelope.people:
            self.authorize(org, user, "structure")
            plan.required_permissions.add("structure")
        for original_person in envelope.people:
            checkpoint(10)
            person = original_person.model_copy(deep=True)
            if not person.external_id or person.user_id:
                raise ValueError(
                    "Imported people require external ID and cannot provision application users"
                )
            person.organization_id, person.id = org, identifier()
            digest = self.content_hash(person, {"id", "organization_id", "created_at"})
            previous_person = self.repo.external(org, source.id, "people", person.external_id)
            if previous_person:
                if previous_person[1] != digest:
                    raise ValueError("Conflicting imported person ID")
                actor_map[person.external_id] = previous_person[0]
            else:
                units = person.unit_ids + person.role_ids
                for unit in units:
                    self.get(org, user, "units", unit)
                plan.records.append(("people", person, [(unit, "unit") for unit in units]))
                plan.keys.append((source.id, "people", person.external_id, person.id, digest))
                actor_map[person.external_id] = person.id
        sops = [
            SOP.model_validate(record.data)
            for record in self.repo.list_records(org, "sops")
            if record.data.get("process_id") == envelope.process_id
        ]
        version = max((sop.version for sop in sops), default=0)
        new_sop_keys: set[str] = set()
        for original_sop in envelope.sops:
            checkpoint(15)
            self.authorize(org, user, "sop")
            plan.required_permissions.add("sop")
            self.process_scope(org, user, envelope.process_id)
            imported_sop = original_sop.model_copy(deep=True)
            imported_sop.process_id = envelope.process_id
            if (
                imported_sop.status != "draft"
                or imported_sop.approved_by
                or imported_sop.approved_at
            ):
                raise ValueError("Imported procedures must start as drafts")
            sop_key = self.content_hash(
                imported_sop, {"id", "organization_id", "created_at", "version"}
            )
            if sop_key in new_sop_keys or self.repo.external(org, source.id, "sop_import", sop_key):
                continue
            new_sop_keys.add(sop_key)
            version += 1
            imported_sop.id, imported_sop.organization_id = identifier(), org
            imported_sop.version, imported_sop.created_at = version, now()
            plan.records.append(("sops", imported_sop, [(envelope.process_id, "process")]))
            plan.keys.append((source.id, "sop_import", sop_key, imported_sop.id, sop_key))
        case_map: dict[str, str] = {}
        imported_cases = imported_events = 0
        for index, original in enumerate(envelope.cases):
            checkpoint(20 + index * 25 // len(envelope.cases))
            case = original.model_copy(deep=True)
            case.source_id, case.process_id = source.id, envelope.process_id
            case.organization_id = org
            digest = self.content_hash(case, {"id", "organization_id", "created_at", "sop_id"})
            prior = self.repo.external(org, source.id, "cases", case.external_id)
            if prior:
                if prior[1] != digest:
                    raise ValueError("Conflicting duplicate case ID")
                case_map[case.external_id] = prior[0]
                continue
            selected = select_applicable_sop(sops, case.process_id, case.opened_at)
            case.sop_id = selected.id if selected else None
            case.id, case.created_at = identifier(), now()
            links = [(source.id, "source"), (case.process_id, "process")]
            if case.sop_id:
                links.append((case.sop_id, "sop"))
            plan.records.append(("cases", case, links))
            plan.keys.append((source.id, "cases", case.external_id, case.id, digest))
            case_map[case.external_id] = case.id
            imported_cases += 1
        new_events: dict[str, str] = {}
        for index, original_event in enumerate(envelope.events):
            checkpoint(45 + index * 45 // len(envelope.events))
            event = original_event.model_copy(deep=True)
            event.source_id, event.organization_id = source.id, org
            digest = self.content_hash(
                event,
                {"id", "organization_id", "created_at", "observed_at", "source_version_id"},
            )
            prior = self.repo.external(org, source.id, "events", event.external_id)
            if prior:
                if prior[1] != digest:
                    raise ValueError("Conflicting duplicate event ID")
                continue
            if event.external_id in new_events:
                if new_events[event.external_id] != digest:
                    raise ValueError("Conflicting duplicate event ID")
                continue
            new_events[event.external_id] = digest
            event.case_ids = list(dict.fromkeys(case_map[key] for key in event.case_ids))
            if event.actor_id in actor_map:
                event.actor_id = actor_map[event.actor_id]
            event.id, event.created_at = identifier(), now()
            event.source_version_id = digest
            links = [(source.id, "source")] + [(key, "case") for key in event.case_ids]
            if event.actor_id:
                links.append((event.actor_id, "actor"))
            plan.records.append(("events", event, links))
            plan.keys.append((source.id, "events", event.external_id, event.id, digest))
            imported_events += 1
        envelope.status = "imported"
        plan.records.append(("imports", envelope, None))
        plan.result = {"imported_cases": imported_cases, "imported_events": imported_events}
        return plan

    def analyze(
        self, org: str, user: str, process_id: str, cutoff: datetime
    ) -> dict[str, JsonValue]:
        revision = self.repo.publication_revision(org)
        plan = self.prepare_analysis(org, user, process_id, cutoff)
        with self.repo.transaction():
            self.publish(org, user, "analyze", revision, plan)
        return plan.result

    def prepare_analysis(
        self,
        org: str,
        user: str,
        process_id: str,
        cutoff: datetime,
        checkpoint: Callable[[int], None] = noop,
    ) -> Publication:
        self.authorize(org, user, "analyze")
        if cutoff.tzinfo is None:
            raise ValueError("Analysis cutoff requires timezone")
        self.get(org, user, "processes", process_id)
        cases = [
            Case.model_validate(r.data)
            for r in self.list_records(org, user, "cases")
            if r.data["process_id"] == process_id
            and Case.model_validate(r.data).opened_at <= cutoff
        ]
        plan = Publication()
        case_ids = {case.id for case in cases}
        case_sources = {
            case.id: str(case.data["source_id"]) for case in self.repo.list_records(org, "cases")
        }
        events_by_case: dict[str, list[Event]] = defaultdict(list)
        sources_by_case: dict[str, set[str]] = defaultdict(set)
        for record in self.repo.list_records(org, "events"):
            checkpoint(10)
            linked = case_ids.intersection(cast(list[str], record.data["case_ids"]))
            if linked:
                event = Event.model_validate(record.data)
                linked_sources = {case_sources.get(case_id, "") for case_id in event.case_ids}
                for case_id in linked:
                    events_by_case[case_id].append(event)
                    sources_by_case[case_id].update({event.source_id, *linked_sources})
        all_sources = self.repo.list_records(org, "sources")
        sources = {
            source.id: source
            for source in (Source.model_validate(record.data) for record in all_sources)
            if source.status == "active"
            and (not source.allowed_user_ids or user in source.allowed_user_ids)
        }
        assignments = [
            Assignment.model_validate(r.data) for r in self.repo.list_records(org, "assignments")
        ]
        process = self.load(org, user, "processes", process_id, Process)
        scope_is_current: dict[str | None, bool] = {}
        fresh_findings: dict[str, Finding] = {}
        try:
            prior_ownership = OwnershipAssessment.model_validate(
                self.repo.get(org, "ownership_assessments", process_id + "-ownership").data
            )
        except LookupError:
            prior_ownership = None
        current_ownership = prior_ownership is None or cutoff >= prior_ownership.cutoff
        if current_ownership:
            scope_is_current[None] = True
            assessment = OwnershipAssessment(
                id=process_id + "-ownership",
                organization_id=org,
                process_id=process_id,
                cutoff=cutoff,
            )
            plan.records.append(("ownership_assessments", assessment, [(process_id, "process")]))
        for issue in ownership_issues(process, assignments, cutoff) if current_ownership else []:
            fingerprint = hashlib.sha256(
                f"{org}:{process_id}:ownership-1:{issue}".encode()
            ).hexdigest()
            finding = Finding(
                id=fingerprint[:32],
                organization_id=org,
                process_id=process_id,
                kind="ownership",
                classification="investigation_required",
                description=issue,
                fingerprint=fingerprint,
                detector_version="ownership-1",
                uncertainty="Formal configuration only; no attribution of individual fault.",
                analysis_run_id=assessment.id,
                assessed_at=cutoff,
            )
            fresh_findings[finding.id] = finding
        latest_cutoff: dict[str, datetime] = {}
        for record in self.repo.list_records(org, "analyses"):
            case_id = str(record.data["case_id"])
            if case_id in case_ids:
                prior_cutoff = datetime.fromisoformat(str(record.data["cutoff"]))
                if case_id not in latest_cutoff or prior_cutoff > latest_cutoff[case_id]:
                    latest_cutoff[case_id] = prior_cutoff
        process_sops = [
            SOP.model_validate(r.data)
            for r in self.repo.list_records(org, "sops")
            if r.data.get("process_id") == process_id
        ]
        sops_by_id = {sop.id: sop for sop in process_sops}
        outputs: list[Analysis] = []
        for index, case in enumerate(cases):
            checkpoint(15 + index * 75 // len(cases))
            events = events_by_case[case.id]
            source_ids = {case.source_id, *sources_by_case[case.id]}
            if not source_ids.issubset(sources):
                continue
            plan.sources.update(source_ids)
            sop: SOP | None
            if case.sop_id:
                sop = sops_by_id.get(case.sop_id) or self.load(org, user, "sops", case.sop_id, SOP)
            else:
                sop = select_applicable_sop(process_sops, process_id, case.opened_at)
            source = sources[case.source_id]
            result = reconstruct(
                case,
                events,
                sop,
                assignments,
                cutoff=cutoff,
                complete_logging=source.complete_logging,
            )
            signature = hashlib.sha256(
                json.dumps(
                    result.model_dump(mode="json", exclude={"id", "created_at", "findings"}),
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            result.id = signature[:32]
            if cutoff >= latest_cutoff.get(case.id, cutoff):
                scope_is_current[case.id] = (
                    source.complete_logging
                    and result.completed
                    and result.conformance == "satisfied"
                )
                for finding in result.findings:
                    finding.analysis_run_id = result.id
                    finding.assessed_at = cutoff
                    fresh_findings[finding.id] = finding
            plan.records.append(("analyses", result, [(case.id, "case"), (process_id, "process")]))
            outputs.append(result)
        self.reconcile_findings(org, process_id, cutoff, scope_is_current, fresh_findings, plan)
        plan.result = aggregate(outputs)
        return plan

    def reconcile_findings(
        self,
        org: str,
        process_id: str,
        cutoff: datetime,
        evaluated: dict[str | None, bool],
        fresh: dict[str, Finding],
        plan: Publication,
    ) -> None:
        for record in self.repo.list_records(org, "findings"):
            if record.data.get("process_id") != process_id:
                continue
            prior = Finding.model_validate(record.data)
            if prior.case_id not in evaluated or (prior.assessed_at and prior.assessed_at > cutoff):
                fresh.pop(prior.id, None)
                continue
            current = fresh.get(prior.id)
            if current is not None:
                current.created_at = prior.created_at
                if prior.lifecycle in {"resolved", "superseded", "stale"}:
                    current.lifecycle = "reopened"
                else:
                    current.lifecycle = prior.lifecycle
                continue
            if prior.lifecycle in {"resolved", "superseded", "dismissed"}:
                continue
            prior.lifecycle = "resolved" if evaluated[prior.case_id] else "stale"
            prior.assessed_at = cutoff
            plan.records.append(("findings", prior, None))
        for finding in fresh.values():
            links = [(process_id, "process")]
            if finding.case_id:
                links.append((finding.case_id, "case"))
            links.extend((event_id, "evidence") for event_id in finding.evidence_ids)
            plan.records.append(("findings", finding, links))

    def publish(
        self, org: str, user: str, permission: str, revision: int, plan: Publication
    ) -> None:
        self.authorize(org, user, permission)
        for required in plan.required_permissions:
            self.authorize(org, user, required)
        if self.repo.publication_revision(org) != revision:
            raise InputsChanged("Operational records changed during processing")
        if any(not self.source_allowed(org, user, source) for source in plan.sources):
            raise Forbidden()
        for kind, entity, links in plan.records:
            self.repo.put(org, kind, entity, user, links)
        for source, kind, key, record_id, digest in plan.keys:
            self.repo.bind_external(org, source, kind, key, record_id, digest)

    def current_analyses(
        self, org: str, user: str, process_id: str | None = None
    ) -> list[Analysis]:
        latest: dict[str, Analysis] = {}
        for record in self.list_records(org, user, "analyses"):
            item = Analysis.model_validate(record.data)
            if process_id is not None and item.process_id != process_id:
                continue
            prior = latest.get(item.case_id)
            if prior is None or (item.cutoff, item.created_at) > (prior.cutoff, prior.created_at):
                latest[item.case_id] = item
        return list(latest.values())

    def metrics(self, org: str, user: str, process_id: str | None = None) -> dict[str, JsonValue]:
        result = aggregate(self.current_analyses(org, user, process_id))
        lifecycle = [
            str(record.data.get("lifecycle", "active"))
            for record in self.list_records(org, user, "findings")
            if process_id is None or record.data.get("process_id") == process_id
        ]
        current = sum(state in CURRENT_FINDING_STATES for state in lifecycle)
        result["current_findings"] = current
        result["historical_findings"] = len(lifecycle) - current
        return result

    def scenario_procedures(self, org: str, user: str, scenario: Scenario) -> dict[str, SOP]:
        return {
            sop.id: sop
            for sop in (SOP.model_validate(r.data) for r in self.list_records(org, user, "sops"))
            if sop.process_id == scenario.process_id
            and sop.approved_at is not None
            and sop.status in {"approved", "active", "superseded", "archived"}
            and any(activity.id == scenario.activity for activity in sop.activities)
        }

    def evaluate_scenario(self, org: str, user: str, scenario_id: str) -> dict[str, JsonValue]:
        scenario = self.load(org, user, "scenarios", scenario_id, Scenario)
        analyses = self.current_analyses(org, user, scenario.process_id)
        procedures = self.scenario_procedures(org, user, scenario)
        eligible = [
            a
            for a in analyses
            if a.sop_id in procedures
            and a.completed
            and not a.parallel
            and any(i.activity == scenario.activity for i in a.instances)
        ]
        waiting = sum(
            sum(
                gap
                for i, gap in zip(
                    [i for i in a.instances if i.processing_minutes is not None],
                    a.waiting_minutes,
                    strict=False,
                )
                if i.activity == scenario.activity
            )
            for a in eligible
        )
        if not procedures:
            status, assessment = "unsupported", "unsupported_assessment"
        elif not eligible:
            status, assessment = "insufficient_data", "insufficient_information"
        else:
            status = "estimated"
            if any(a.conformance == "violated" for a in eligible):
                assessment = "potential_conflict"
            elif any(
                a.conformance != "satisfied"
                or any(
                    activity.control or activity.approval or activity.sla_minutes is not None
                    for activity in procedures[str(a.sop_id)].activities
                )
                for a in eligible
            ):
                assessment = "insufficient_information"
            else:
                assessment = "verified_within_modeled_constraints"
        return {
            "status": status,
            "process_id": scenario.process_id,
            "applicable_sop_ids": cast(JsonValue, sorted(procedures)),
            "approval_requirements": (
                "Review the evidence, document the decision and assign a measurement owner."
            ),
            "baseline_cases": len(analyses),
            "eligible_cases": len(eligible),
            "baseline_waiting_minutes": waiting if eligible else None,
            "conditional_waiting_reduction_minutes": (
                waiting * scenario.reduction_fraction if eligible else None
            ),
            "assumptions": scenario.assumptions,
            "control_assessment": assessment,
            "limitations": [
                "The estimate holds the observed route and activities fixed.",
                "Approval authority, control timing and downstream capacity require review.",
                "The estimate measures case waiting time only and excludes overlapping activities.",
            ],
        }

    def assess_target(self, org: str, user: str, target_id: str) -> dict[str, JsonValue]:
        target = self.load(org, user, "targets", target_id, Target)
        analyses = self.current_analyses(org, user, target.process_id)
        cases = {
            r.id: Case.model_validate(r.data)
            for r in self.list_records(org, user, "cases")
            if r.data.get("process_id") == target.process_id
        }
        sops = {
            r.id: SOP.model_validate(r.data)
            for r in self.list_records(org, user, "sops")
            if r.data.get("process_id") == target.process_id
        }
        completions = [
            (max(i.complete for i in a.instances if i.complete is not None), a)
            for a in analyses
            if a.completed and a.case_id in cases
        ]
        period = target.period_end - target.period_start

        def measure(start: datetime, end: datetime) -> tuple[float | None, int]:
            sample = [analysis for instant, analysis in completions if start <= instant < end]
            if target.metric == "completed_cases":
                return float(len(sample)), len(sample)
            if target.metric == "throughput":
                return len(sample) / (period.total_seconds() / 86400), len(sample)
            if target.metric in {"accepted_deliverables", "defect_free_completion"}:
                flag = "accepted" if target.metric == "accepted_deliverables" else "defect_free"
                labels = [
                    cases[a.case_id].attributes.get(flag)
                    for a in sample
                    if isinstance(cases[a.case_id].attributes.get(flag), bool)
                ]
                return (
                    float(sum(value is True for value in labels)) if labels else None,
                    len(labels),
                )
            if target.metric == "median_cycle_minutes":
                elapsed = [a.elapsed_minutes for a in sample if a.elapsed_minutes is not None]
                return median(elapsed) if elapsed else None, len(elapsed)
            if target.metric == "sla_achievement":
                sample = [
                    a
                    for a in sample
                    if a.sop_id in sops
                    and any(
                        activity.sla_minutes is not None and activity.id in a.sequence
                        for activity in sops[str(a.sop_id)].activities
                    )
                ]
                failing = sum(any(finding.kind == "sla" for finding in a.findings) for a in sample)
                return (
                    100 * (len(sample) - failing) / len(sample) if sample else None,
                    len(sample),
                )
            sample = [a for a in sample if a.sop_id is not None]
            reworked = sum(any(finding.kind == "rework" for finding in a.findings) for a in sample)
            return (100 * reworked / len(sample) if sample else None, len(sample))

        actual, actual_count = measure(target.period_start, target.period_end)
        windows = [
            measure(
                target.period_start - period * (index + 1), target.period_start - period * index
            )
            for index in range(3)
        ]
        historical = [metric for metric, count in windows if metric is not None and count > 0]
        adequate = len(historical) == 3 and sum(count for _, count in windows) >= 5
        available = self.planned_capacity(org, user, target)
        range_estimate: list[float] | None = None
        if (
            adequate
            and available is not None
            and target.effort_minutes_per_case is not None
            and target.metric in {"completed_cases", "throughput"}
        ):
            maximum = float(available // target.effort_minutes_per_case)
            if target.metric == "throughput":
                maximum /= period.total_seconds() / 86400
            range_estimate = [min(min(historical), maximum), min(max(historical), maximum)]
        lower_is_better = target.metric in {"rework_rate", "median_cycle_minutes"}
        comparison = (
            None
            if actual is None
            else (actual - target.value if lower_is_better else target.value - actual)
        )
        return {
            "metric": target.metric,
            "target": target.value,
            "actual": actual,
            "sample_size": actual_count,
            "historical_sample_size": sum(count for _, count in windows),
            "status": "estimated" if range_estimate is not None else "insufficient_data",
            "achievable_range": cast(JsonValue, range_estimate),
            "historical_median": median(historical) if adequate else None,
            "historical_range": [min(historical), max(historical)] if adequate else None,
            "available_capacity_minutes": available,
            "effort_minutes_per_case": target.effort_minutes_per_case,
            "planning_gap": target.value - range_estimate[1] if range_estimate else None,
            "execution_gap": comparison,
            "assumptions": target.assumptions,
            "limitations": [
                "Capacity ranges require three evidenced periods and explicit effort per case.",
                "Calendar capacity treats staff with matching skills as interchangeable.",
                "Accepted and defect-free counts require explicit boolean case attributes.",
            ],
        }

    def planned_capacity(self, org: str, user: str, target: Target) -> int | None:
        start, end = target.period_start.date(), target.period_end.date()
        if start == end or (end - start).days > 366:
            return None
        allocations = [
            allocation
            for allocation in (
                CapacityAllocation.model_validate(r.data)
                for r in self.list_records(org, user, "capacity")
            )
            if allocation.process_id == target.process_id
            and (target.required_skill is None or target.required_skill in allocation.skills)
        ]
        minutes = 0
        for offset in range((end - start).days):
            day = start + timedelta(days=offset)
            covering = [a for a in allocations if a.valid_from <= day <= a.valid_until]
            if not covering:
                return None
            minutes += sum(
                a.daily_minutes - a.occupied_minutes_per_day
                for a in covering
                if day.weekday() in a.working_weekdays and day not in a.absences
            )
        return minutes

    def analyst(
        self, org: str, user: str, operation: str, resource_id: str | None
    ) -> dict[str, JsonValue]:
        self.authorize(org, user)
        if operation == "overview":
            return {
                "classification": "calculated",
                "answer": "Authorized operational overview",
                "metrics": self.metrics(org, user),
                "citations": [],
                "limitations": ["Only currently authorized evidence is included."],
            }
        if operation == "case" and resource_id:
            case = self.get(org, user, "cases", resource_id)
            analyses = [a for a in self.current_analyses(org, user) if a.case_id == resource_id]
            return {
                "classification": "observed",
                "answer": f"Case {case.data['external_id']}",
                "facts": case.data,
                "metrics": analyses[0].model_dump(mode="json") if analyses else None,
                "citations": [
                    r.id
                    for r in self.list_records(org, user, "events")
                    if resource_id in cast(list[str], r.data["case_ids"])
                ],
                "limitations": [
                    "Recorded participation does not establish responsibility or cause."
                ],
            }
        if operation == "ownership" and resource_id:
            self.get(org, user, "processes", resource_id)
            assignments = self.assignments(org)
            instant = now()
            return {
                "classification": "configured",
                "answer": "Recorded effective ownership",
                "facts": [
                    assignment.model_dump(mode="json")
                    for assignment in assignments.values()
                    if assignment.scope_id == resource_id
                    and effective_authority(assignment, assignments, instant)
                ],
                "citations": [],
                "limitations": ["Formal assignments are separate from observed actors."],
            }
        if operation == "finding" and resource_id:
            finding = self.load(org, user, "findings", resource_id, Finding)
            return {
                "classification": finding.classification,
                "answer": finding.description,
                "lifecycle": finding.lifecycle,
                "facts": finding.model_dump(mode="json"),
                "citations": cast(JsonValue, finding.evidence_ids),
                "limitations": [finding.uncertainty] if finding.uncertainty else [],
            }
        raise ValueError(
            "Unsupported analyst operation; choose overview, case, ownership or finding"
        )

    def ask(
        self, org: str, user: str, question: str, process_id: str | None
    ) -> dict[str, JsonValue]:
        self.authorize(org, user)
        if process_id:
            self.get(org, user, "processes", process_id)
        words = question.casefold()
        if any(term in words for term in ("who owns", "who is responsible", "ownership")):
            if process_id is None:
                return {
                    "answer": "Select a process to see its effective responsibilities.",
                    "classification": "insufficient_data",
                    "citations": [],
                }
            return self.analyst(org, user, "ownership", process_id)
        if any(
            term in words for term in ("taking longer", "bottleneck", "waiting", "approval delay")
        ):
            stages = cast(
                list[dict[str, JsonValue]], self.metrics(org, user, process_id)["stage_waiting"]
            )
            if not stages:
                return {
                    "answer": "No completed sequential cases are available for stage waiting.",
                    "classification": "insufficient_data",
                    "citations": [],
                }
            activity = stages[0]["activity"]
            total = cast(float, stages[0]["total_waiting_minutes"])
            waits = sorted(
                (
                    (gap, instance.evidence_ids)
                    for analysis in self.current_analyses(org, user, process_id)
                    if analysis.completed and not analysis.parallel
                    for instance, gap in zip(
                        [i for i in analysis.instances if i.processing_minutes is not None],
                        analysis.waiting_minutes,
                        strict=False,
                    )
                    if instance.activity == activity and gap > 0 and instance.evidence_ids
                ),
                key=lambda sample: sample[0],
                reverse=True,
            )
            return {
                "answer": (
                    f"The largest accumulated wait is before {activity}, "
                    f"with {total:g} minutes across eligible cases."
                ),
                "classification": "calculated",
                "facts": cast(JsonValue, stages[:5]),
                "citations": list(dict.fromkeys(evidence[0] for _, evidence in waits[:3])),
                "limitations": [
                    "Measured waits do not identify which resource or dependency caused them."
                ],
            }
        finding_terms = {
            "missing": {"missing_control", "missing_activity"},
            "repeated approval": {"repeated_approval"},
            "rework": {"rework"},
        }
        finding_types = next(
            (kinds for term, kinds in finding_terms.items() if term in words), None
        )
        historical = "resolved" in words
        if (
            finding_types is not None
            or historical
            or any(
                term in words for term in ("problem", "finding", "violation", "evidence", "improve")
            )
        ):
            findings = [
                finding
                for finding in (
                    Finding.model_validate(r.data) for r in self.list_records(org, user, "findings")
                )
                if (not process_id or finding.process_id == process_id)
                and (finding_types is None or finding.kind in finding_types)
                and (
                    finding.lifecycle == "resolved"
                    if historical
                    else finding.lifecycle in CURRENT_FINDING_STATES
                )
            ]
            findings.sort(
                key=lambda finding: {"high": 0, "warning": 1, "info": 2}[finding.severity]
            )
            scope = "resolved" if historical else "current"
            return {
                "answer": f"{len(findings)} {scope} matching findings.",
                "classification": "calculated",
                "facts": [
                    {
                        "description": finding.description,
                        "classification": finding.classification,
                        "lifecycle": finding.lifecycle,
                        "case_id": finding.case_id,
                    }
                    for finding in findings[:10]
                ],
                "citations": cast(
                    JsonValue,
                    list(
                        dict.fromkeys(
                            evidence_id
                            for finding in findings[:10]
                            for evidence_id in finding.evidence_ids
                        )
                    )[:25],
                ),
                "limitations": [
                    "Findings describe evidence and rules. Causes require investigation."
                ],
            }
        if "target" in words or "achievable" in words:
            targets = [
                r
                for r in self.list_records(org, user, "targets")
                if process_id is None or r.data.get("process_id") == process_id
            ]
            return {
                "answer": (
                    f"Assessments for {min(len(targets), 5)} configured targets."
                    if targets
                    else "No target has been configured for this scope."
                ),
                "classification": "calculated" if targets else "insufficient_data",
                "facts": [
                    {**self.assess_target(org, user, target.id), "name": target.data["name"]}
                    for target in targets[:5]
                ],
                "citations": [],
            }
        if any(term in words for term in ("overview", "performance", "summarize")):
            return {
                "answer": "Authorized operational overview",
                "classification": "calculated",
                "metrics": self.metrics(org, user, process_id),
                "citations": [],
            }
        return {
            "answer": "Ask about waiting, missing controls, ownership, targets or resolved issues.",
            "classification": "unsupported_question",
            "citations": [],
        }

    def retain_evidence(
        self,
        org: str,
        user: str,
        source_id: str,
        records: tuple[EvidenceRecord, ...],
        limited: bool,
    ) -> dict[str, JsonValue]:
        with self.repo.transaction():
            self.authorize(org, user, "sources")
            source = self.load(org, user, "sources", source_id, Source)
            if source.status != "active" or not source.retention_consent:
                raise Forbidden()
            retained = 0
            for record in records:
                record.organization_id, record.source_id = org, source.id
                key = f"{record.external_id}:{record.content_hash}"
                if self.repo.external(org, source.id, "evidence", key):
                    continue
                record.id = identifier()
                self.repo.put(org, "evidence", record, user, [(source.id, "source")])
                self.repo.bind_external(
                    org, source.id, "evidence", key, record.id, record.content_hash
                )
                retained += 1
            self.repo.audit(
                org, user, "source.imported", source.id, {"retained": retained, "limited": limited}
            )
            return {
                "retained_records": retained,
                "limited": limited,
                "limitations": ["Communications remain evidence, not verified operational events."],
            }

    def propose(self, org: str, user: str, proposal: ExtractionProposal) -> ExtractionProposal:
        self.authorize(org, user, "review")
        evidence = self.load(org, user, "evidence", proposal.evidence_id, EvidenceRecord)
        if proposal.supporting_span not in evidence.content:
            raise ValueError("Supporting span must occur in the source content")
        if proposal.status != "pending" or proposal.reviewed_by or proposal.reviewed_at:
            raise ValueError("New extraction proposals require review")
        # Content extraction cannot create observed transactions.
        if proposal.candidate.evidence_class == "observed":
            raise ValueError("Communication extraction cannot establish observed transactions")
        proposal.organization_id, proposal.source_id, proposal.id = (
            org,
            evidence.source_id,
            identifier(),
        )
        for case_id in proposal.candidate.case_ids:
            case = self.load(org, user, "cases", case_id, Case)
            if case.sop_id is None:
                raise ValueError(
                    "Link the case to an approved activity vocabulary before extraction"
                )
            sop = self.load(org, user, "sops", case.sop_id, SOP)
            if proposal.candidate.activity not in {activity.id for activity in sop.activities}:
                raise ValueError("Candidate activity is outside the approved vocabulary")
        if proposal.candidate.actor_id:
            self.get(org, user, "people", proposal.candidate.actor_id)
        proposal.candidate.source_id = evidence.source_id
        proposal.candidate.verification_status = "pending"
        self.repo.put(
            org,
            "reviews",
            proposal,
            user,
            [(evidence.id, "evidence"), (evidence.source_id, "source")],
        )
        return proposal

    def review(
        self, org: str, user: str, proposal_id: str, accept: bool, rationale: str
    ) -> ExtractionProposal:
        self.authorize(org, user, "review")
        with self.repo.transaction():
            proposal = self.load(org, user, "reviews", proposal_id, ExtractionProposal)
            if proposal.status != "pending" or not rationale.strip():
                raise ValueError("A pending proposal and review rationale are required")
            proposal.status = "accepted" if accept else "rejected"
            proposal.reviewed_by, proposal.reviewed_at, proposal.rationale = user, now(), rationale
            if accept:
                event = proposal.candidate.model_copy(deep=True)
                event.id, event.organization_id = identifier(), org
                event.verification_status = "verified"
                event.source_version_id = proposal.evidence_id
                event.source_record = proposal.supporting_span
                self.repo.put(
                    org,
                    "events",
                    event,
                    user,
                    [(proposal.evidence_id, "evidence"), (proposal.source_id, "source")]
                    + [(case_id, "case") for case_id in event.case_ids],
                )
            self.repo.put(org, "reviews", proposal, user)
            return proposal

    def work_once(self, worker: str) -> bool:
        # Fence each attempt even when the same named worker restarts.
        attempt = f"{worker}:{identifier()}"
        job = self.repo.claim(attempt, int(time.time()))
        if job is None:
            return False
        org, user, job_id = str(job["organization_id"]), str(job["user_id"]), str(job["id"])
        payload = cast(dict[str, JsonValue], job["payload"])
        permission = "analyze" if job["type"] == "analysis" else "import"
        last_heartbeat = 0.0

        def check_authorization() -> None:
            self.authorize(org, user, permission)
            session_hash = payload.get("session_hash")
            if isinstance(session_hash, str):
                session = self.repo.session(session_hash, int(time.time()))
                if session is None or session[0] != user:
                    raise Forbidden()

        def checkpoint(progress: int, *, force: bool = False) -> None:
            nonlocal last_heartbeat
            tick = time.monotonic()
            if force or tick - last_heartbeat >= 0.25:
                if not self.repo.renew(org, job_id, attempt, int(time.time()), progress):
                    raise LeaseLost()
                check_authorization()
                last_heartbeat = tick

        try:
            checkpoint(1, force=True)
            revision = self.repo.publication_revision(org)
            if job["type"] == "import":
                plan = self.prepare_import(org, user, str(payload["import_id"]), checkpoint)
            elif job["type"] == "analysis":
                plan = self.prepare_analysis(
                    org,
                    user,
                    str(payload["process_id"]),
                    datetime.fromisoformat(str(payload["cutoff"])),
                    checkpoint,
                )
            else:
                raise ValueError("Unsupported job type")
            checkpoint(95, force=True)
            # Cancellation and publication are serialized here. Whichever commits first wins.
            with self.repo.transaction():
                checkpoint(95, force=True)
                self.publish(org, user, permission, revision, plan)
                self.repo.finish(org, job_id, attempt, plan.result, None)
        except LeaseLost:
            return True
        except InputsChanged:
            self.repo.retry(org, job_id, attempt, int(time.time()))
        except (ValueError, LookupError, Forbidden):
            self.repo.finish(
                org, job_id, attempt, None, "Job input or authorization is no longer valid."
            )
        except Exception:
            self.repo.retry(org, job_id, attempt, int(time.time()))
        return True


class ImportEnvelope(Entity):
    people: list[Person] = []
    sops: list[SOP] = []
    process_id: str
    source_id: str
    timezone: str | None = None
    cases: list[Case]
    events: list[Event]
    status: str = "validated"
    submitted_by: str
