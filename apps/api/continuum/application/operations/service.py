"""Tenant-scoped operational use cases and conservative evidence access."""

import hashlib
import hmac
import json
import secrets
import threading
import time
from datetime import datetime
from typing import TypeVar, cast

from pydantic import JsonValue

from continuum.application.operations.ports import OperationsRepository
from continuum.application.sessions import InvalidCredentials, RateLimited, SlidingLimiter
from continuum.domain.identity import USERNAME_PATTERN, password_digest
from continuum.domain.operations.detectors import ownership_issues
from continuum.domain.operations.engine import aggregate, reconstruct, validate_sop
from continuum.domain.operations.models import (
    PERMISSIONS,
    SOP,
    Analysis,
    Assignment,
    Case,
    Dataset,
    Entity,
    Event,
    EvidenceRecord,
    ExtractionProposal,
    Finding,
    Investigation,
    Organization,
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
    "scenarios": "scenario",
}


class Forbidden(Exception):
    """Access unavailable without revealing resource existence."""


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

    def visible(self, org: str, user: str, record: Record) -> bool:
        data = record.data
        if record.kind == "imports":
            return data.get("submitted_by") == user and self.source_allowed(
                org, user, str(data["source_id"])
            )
        if record.kind in {"cases", "events", "evidence", "reviews"}:
            return self.source_allowed(org, user, str(data["source_id"]))
        if record.kind in {"analyses", "findings"}:
            case_id = data.get("case_id")
            if not case_id:
                return data.get("kind") == "ownership" and not data.get("evidence_ids")
            try:
                case_record = self.repo.get(org, "cases", str(case_id))
            except LookupError:
                return False
            if not self.visible(org, user, case_record):
                return False
            for event in self.repo.list_records(org, "events"):
                if str(case_id) in cast(list[str], event.data.get("case_ids", [])):
                    if not self.visible(org, user, event):
                        return False
            return True
        if record.kind == "investigations":
            try:
                return self.visible(
                    org, user, self.repo.get(org, "findings", str(data["finding_id"]))
                )
            except LookupError:
                return False
        if record.kind == "sources":
            return self.source_allowed(org, user, record.id) or (
                self.repo.role(org, user) in {Role.OWNER, Role.ADMIN}
                and data.get("status") == "withdrawn"
            )
        return True

    def list_records(self, org: str, user: str, kind: str) -> list[Record]:
        self.authorize(org, user)
        if kind not in RESOURCE_TYPES and kind != "imports":
            raise LookupError("Resource unavailable")
        return [r for r in self.repo.list_records(org, kind) if self.visible(org, user, r)]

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
        if not any(
            a.person_id in person_ids
            and a.scope_id == process_id
            and a.relationship == "process_owner"
            and a.effective(now())
            for a in (
                Assignment.model_validate(r.data)
                for r in self.repo.list_records(org, "assignments")
            )
        ):
            raise Forbidden()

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
                self.get(org, user, "people", entity.person_id)
                links.append((entity.person_id, "person"))
                # Activity authority is scoped to its containing process.
                if entity.relationship in {"reports_to", "functional_reporting"}:
                    self.get(org, user, "people", entity.scope_id)
                else:
                    self.get(org, user, "processes", entity.scope_id)
                links.append((entity.scope_id, "scope"))
                entity.assigned_by = user
                if entity.delegate_of:
                    parent = self.load(org, user, "assignments", entity.delegate_of, Assignment)
                    if (
                        parent.scope_id != entity.scope_id
                        or parent.relationship != entity.relationship
                    ):
                        raise ValueError("Delegation must preserve scope and authority type")
                    if parent.status != "approved" or entity.valid_from < parent.valid_from:
                        raise ValueError("Delegation cannot exceed the original authority period")
                    if parent.valid_until and (
                        not entity.valid_until or entity.valid_until > parent.valid_until
                    ):
                        raise ValueError("Delegation cannot outlive original authority")
                    if parent.approval_limit is not None and (
                        entity.approval_limit is None
                        or entity.approval_limit > parent.approval_limit
                    ):
                        raise ValueError("Delegation cannot expand the approval limit")
                    links.append((entity.delegate_of, "delegation"))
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
                if isinstance(entity, Scenario) and entity.status != "draft":
                    raise ValueError("Scenario governance is required for status changes")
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
                elif entity.status != "open":
                    raise ValueError("New investigations begin open")
            self.repo.put(org, kind, entity, user, links)
            if isinstance(entity, Source) and entity.status == "withdrawn":
                # All pending jobs in this organization are cancelled conservatively.
                self.repo.cancel_pending(org)
                self.repo.audit(org, user, "source.withdrawn", entity.id)
            return entity

    def sop_action(
        self,
        org: str,
        user: str,
        sop_id: str,
        action: str,
        rationale: str,
        effective_from: datetime | None = None,
    ) -> SOP:
        self.authorize(org, user, "sop")
        with self.repo.transaction():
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
                owners = [
                    Assignment.model_validate(r.data)
                    for r in self.repo.list_records(org, "assignments")
                ]
                if not any(
                    a.scope_id == sop.process_id
                    and a.relationship == "accountable"
                    and a.effective(now())
                    for a in owners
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
                assignments = [
                    Assignment.model_validate(r.data)
                    for r in self.repo.list_records(org, "assignments")
                ]
                if not any(
                    a.person_id in people
                    and a.scope_id == sop.process_id
                    and a.relationship in {"approver", "decision_authority"}
                    and a.effective(now())
                    for a in assignments
                ):
                    raise Forbidden()
                if not rationale.strip():
                    raise ValueError("Approval rationale is required")
                if effective_from is None or effective_from.tzinfo is None:
                    raise ValueError("An explicit timezone-aware effective date is required")
                sop.status, sop.approved_by, sop.approved_at = "approved", user, now()
                sop.effective_from, sop.rationale = effective_from, rationale
            elif action == "activate" and sop.status == "approved":
                if sop.effective_from is None or sop.effective_from > now():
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
                sop.effective_until = now()
            elif action == "archive" and sop.status in {"draft", "superseded"}:
                sop.status = "archived"
            else:
                raise ValueError("Invalid SOP lifecycle transition")
            self.repo.put(org, "sops", sop, user, [(sop.process_id, "process")])
            self.repo.audit(org, user, f"sop.{action}", sop.id, {"rationale": rationale})
            return sop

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

    def confirm_import(self, org: str, user: str, import_id: str) -> str:
        self.authorize(org, user, "import")
        record = self.repo.get(org, "imports", import_id)
        if record.data.get("submitted_by") != user:
            raise Forbidden()
        if not self.source_allowed(org, user, str(record.data["source_id"])):
            raise LookupError("Source unavailable")
        return self.repo.enqueue(org, user, "import", import_id, {"import_id": import_id})

    def execute_import(self, org: str, user: str, import_id: str) -> dict[str, JsonValue]:
        with self.repo.transaction():
            self.authorize(org, user, "import")
            envelope = ImportEnvelope.model_validate(self.repo.get(org, "imports", import_id).data)
            source = self.load(org, user, "sources", envelope.source_id, Source)
            if source.status != "active" or not source.retention_consent:
                raise Forbidden()
            actor_map: dict[str, str] = {}
            if envelope.people:
                self.authorize(org, user, "structure")
            for original_person in envelope.people:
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
                    self.repo.put(org, "people", person, user)
                    self.repo.bind_external(
                        org, source.id, "people", person.external_id, person.id, digest
                    )
                    actor_map[person.external_id] = person.id
            for original_sop in envelope.sops:
                self.authorize(org, user, "sop")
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
                if not self.repo.external(org, source.id, "sop_import", sop_key):
                    saved = self.save(org, user, "sops", imported_sop)
                    self.repo.bind_external(
                        org, source.id, "sop_import", sop_key, saved.id, sop_key
                    )
            case_map: dict[str, str] = {}
            imported_cases = imported_events = 0
            sops = [SOP.model_validate(r.data) for r in self.repo.list_records(org, "sops")]
            for original in envelope.cases:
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
                applicable = [
                    s
                    for s in sops
                    if s.process_id == case.process_id
                    and s.status in {"approved", "active", "superseded"}
                    and s.effective_from is not None
                    and s.effective_from <= case.opened_at
                    and (s.effective_until is None or case.opened_at < s.effective_until)
                    and s.approved_at is not None
                    and s.approved_at <= case.opened_at
                ]
                selected = max(
                    applicable,
                    key=lambda s: (cast(datetime, s.effective_from), s.version),
                    default=None,
                )
                case.sop_id = selected.id if selected else None
                case.id, case.created_at = identifier(), now()
                links = [(source.id, "source"), (case.process_id, "process")]
                if case.sop_id:
                    links.append((case.sop_id, "sop"))
                self.repo.put(org, "cases", case, user, links)
                self.repo.bind_external(org, source.id, "cases", case.external_id, case.id, digest)
                case_map[case.external_id] = case.id
                imported_cases += 1
            for original_event in envelope.events:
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
                event.case_ids = [case_map[key] for key in event.case_ids]
                if event.actor_id in actor_map:
                    event.actor_id = actor_map[event.actor_id]
                event.id, event.created_at = identifier(), now()
                event.source_version_id = digest
                links = [(source.id, "source")] + [(key, "case") for key in event.case_ids]
                if event.actor_id:
                    links.append((event.actor_id, "actor"))
                self.repo.put(org, "events", event, user, links)
                self.repo.bind_external(
                    org, source.id, "events", event.external_id, event.id, digest
                )
                imported_events += 1
            envelope.status = "imported"
            self.repo.put(org, "imports", envelope, user)
            return {"imported_cases": imported_cases, "imported_events": imported_events}

    def analyze(
        self, org: str, user: str, process_id: str, cutoff: datetime
    ) -> dict[str, JsonValue]:
        self.authorize(org, user, "analyze")
        if cutoff.tzinfo is None:
            raise ValueError("Analysis cutoff requires timezone")
        self.get(org, user, "processes", process_id)
        with self.repo.transaction():
            self.authorize(org, user, "analyze")
            cases = [
                Case.model_validate(r.data)
                for r in self.list_records(org, user, "cases")
                if r.data["process_id"] == process_id
                and Case.model_validate(r.data).opened_at <= cutoff
            ]
            events = [Event.model_validate(r.data) for r in self.list_records(org, user, "events")]
            assignments = [
                Assignment.model_validate(r.data)
                for r in self.repo.list_records(org, "assignments")
            ]
            process = self.load(org, user, "processes", process_id, Process)
            for issue in ownership_issues(process, assignments, cutoff):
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
                )
                self.repo.put(org, "findings", finding, user, [(process_id, "process")])
            outputs: list[Analysis] = []
            for case in cases:
                # Omit the entire conclusion if any supporting event source is hidden.
                if not self.visible(
                    org, user, Record(id=case.id, kind="analyses", data={"case_id": case.id})
                ):
                    continue
                sop = self.load(org, user, "sops", case.sop_id, SOP) if case.sop_id else None
                source = self.load(org, user, "sources", case.source_id, Source)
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
                for finding in result.findings:
                    finding.analysis_run_id = result.id
                    self.repo.put(
                        org,
                        "findings",
                        finding,
                        user,
                        [(case.id, "case")] + [(e, "evidence") for e in finding.evidence_ids],
                    )
                self.repo.put(
                    org, "analyses", result, user, [(case.id, "case"), (process_id, "process")]
                )
                outputs.append(result)
            return aggregate(outputs)

    def current_analyses(
        self, org: str, user: str, process_id: str | None = None
    ) -> list[Analysis]:
        latest: dict[str, Analysis] = {}
        for record in self.list_records(org, user, "analyses"):
            item = Analysis.model_validate(record.data)
            if process_id is not None and item.process_id != process_id:
                continue
            prior = latest.get(item.case_id)
            if prior is None or item.created_at > prior.created_at:
                latest[item.case_id] = item
        return list(latest.values())

    def metrics(self, org: str, user: str, process_id: str | None = None) -> dict[str, JsonValue]:
        return aggregate(self.current_analyses(org, user, process_id))

    def evaluate_scenario(self, org: str, user: str, scenario_id: str) -> dict[str, JsonValue]:
        scenario = self.load(org, user, "scenarios", scenario_id, Scenario)
        analyses = self.current_analyses(org, user, scenario.process_id)
        eligible = [
            a
            for a in analyses
            if a.completed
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
        return {
            "eligible_cases": len(eligible),
            "baseline_waiting_minutes": waiting,
            "conditional_waiting_reduction_minutes": waiting * scenario.reduction_fraction,
            "assumptions": scenario.assumptions,
            "preserved_controls": True,
            "limitations": [
                "Conditional aggregate case waiting time, not labor or financial savings.",
                "No guaranteed throughput improvement; overlapping cases excluded.",
            ],
        }

    def assess_target(self, org: str, user: str, target_id: str) -> dict[str, JsonValue]:
        target = self.load(org, user, "targets", target_id, Target)
        analyses = self.current_analyses(org, user, target.process_id)
        completions = [
            max(i.complete for i in a.instances if i.complete is not None)
            for a in analyses
            if a.completed
        ]
        actual = sum(target.period_start <= instant < target.period_end for instant in completions)
        period = target.period_end - target.period_start
        historical = [
            sum(
                target.period_start - period * (index + 1)
                <= instant
                < target.period_start - period * index
                for instant in completions
            )
            for index in range(3)
        ]
        # Zero-count windows without any observed cases are not evidence of zero throughput.
        earliest = min(
            (
                Case.model_validate(r.data).opened_at
                for r in self.list_records(org, user, "cases")
                if r.data.get("process_id") == target.process_id
            ),
            default=None,
        )
        adequate = (
            earliest is not None
            and earliest <= target.period_start - period * 3
            and len(completions) >= 5
        )
        return {
            "target": target.value,
            "actual": actual,
            "sample_size": len(completions),
            "status": "estimated" if adequate else "insufficient_data",
            "achievable_range": [min(historical), max(historical)] if adequate else None,
            "historical_median": sorted(historical)[1] if adequate else None,
            "assumptions": target.assumptions,
            "limitations": [
                "Empirical comparable-period estimate; resource/calendar effects are not modeled."
            ],
        }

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
            return {
                "classification": "configured",
                "answer": "Recorded effective ownership",
                "facts": [
                    r.data
                    for r in self.list_records(org, user, "assignments")
                    if r.data["scope_id"] == resource_id
                    and Assignment.model_validate(r.data).effective(now())
                ],
                "citations": [],
                "limitations": ["Formal assignments are separate from observed actors."],
            }
        if operation == "finding" and resource_id:
            finding = self.load(org, user, "findings", resource_id, Finding)
            return {
                "classification": finding.classification,
                "answer": finding.description,
                "facts": finding.model_dump(mode="json"),
                "citations": cast(JsonValue, finding.evidence_ids),
                "limitations": [finding.uncertainty] if finding.uncertainty else [],
            }
        raise ValueError(
            "Unsupported analyst operation; choose overview, case, ownership or finding"
        )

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
        job = self.repo.claim(worker, int(time.time()))
        if job is None:
            return False
        org, user, job_id = str(job["organization_id"]), str(job["user_id"]), str(job["id"])
        payload = cast(dict[str, JsonValue], job["payload"])
        try:
            # Acquisition and publication are protected by the same transaction as authorization.
            with self.repo.transaction():
                current_job = self.repo.job(org, job_id)
                if current_job["status"] != "running" or current_job["lease_owner"] != worker:
                    return True
                if job["type"] == "import":
                    result = self.execute_import(org, user, str(payload["import_id"]))
                elif job["type"] == "analysis":
                    result = self.analyze(
                        org,
                        user,
                        str(payload["process_id"]),
                        datetime.fromisoformat(str(payload["cutoff"])),
                    )
                else:
                    raise ValueError("Unsupported job type")
                self.authorize(org, user)
                self.repo.finish(org, job_id, worker, result, None)
        except (ValueError, LookupError, Forbidden):
            self.repo.finish(
                org, job_id, worker, None, "Job input or authorization is no longer valid."
            )
        except Exception:
            self.repo.retry(org, job_id, worker, int(time.time()))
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
