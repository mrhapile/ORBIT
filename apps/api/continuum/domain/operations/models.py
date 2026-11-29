"""Validated, provider-independent operational contracts. No infrastructure dependencies."""

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator


def now() -> datetime:
    return datetime.now(UTC)


def identifier() -> str:
    return uuid4().hex


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True, allow_inf_nan=False)


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "administrator"
    MANAGER = "operations_manager"
    PROCESS = "process_owner"
    ANALYST = "analyst"
    MEMBER = "member"
    VIEWER = "viewer"


PERMISSIONS: dict[Role, frozenset[str]] = {
    Role.OWNER: frozenset(
        {
            "read",
            "settings",
            "members",
            "structure",
            "sop",
            "approve",
            "import",
            "sources",
            "analyze",
            "review",
            "resolve",
            "scenario",
        }
    ),
    Role.ADMIN: frozenset(
        {
            "read",
            "settings",
            "members",
            "structure",
            "sop",
            "approve",
            "import",
            "sources",
            "analyze",
            "review",
            "resolve",
            "scenario",
        }
    ),
    Role.MANAGER: frozenset(
        {
            "read",
            "structure",
            "sop",
            "approve",
            "import",
            "sources",
            "analyze",
            "review",
            "resolve",
            "scenario",
        }
    ),
    Role.PROCESS: frozenset({"read", "sop", "approve", "review", "resolve", "scenario"}),
    Role.ANALYST: frozenset({"read", "import", "analyze", "scenario"}),
    Role.MEMBER: frozenset({"read", "review"}),
    Role.VIEWER: frozenset({"read"}),
}


class Entity(Model):
    id: str = Field(default_factory=identifier)
    organization_id: str = ""
    created_at: datetime = Field(default_factory=now)


class Organization(Model):
    id: str = Field(default_factory=identifier)
    name: str = Field(min_length=1, max_length=150)
    timezone: str = "Asia/Kolkata"
    synthetic: bool = False

    @field_validator("timezone")
    @classmethod
    def timezone_exists(cls, value: str) -> str:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Unknown timezone") from exc
        return value


class Person(Entity):
    attributes: dict[str, JsonValue] = Field(default_factory=dict)
    name: str = Field(min_length=1, max_length=150)
    email: str | None = Field(default=None, max_length=254)
    user_id: str | None = None
    unit_ids: list[str] = Field(default_factory=list, max_length=100)
    role_ids: list[str] = Field(default_factory=list, max_length=100)
    external_id: str | None = None


class Unit(Entity):
    name: str = Field(min_length=1, max_length=150)
    kind: Literal["department", "team", "business_unit", "job_role"] = "team"
    parent_id: str | None = None


class Assignment(Entity):
    person_id: str
    scope_id: str
    activity_id: str | None = Field(default=None, min_length=1, max_length=100)
    relationship: Literal[
        "accountable",
        "process_owner",
        "responsible",
        "contributor",
        "approver",
        "decision_authority",
        "dependency_owner",
        "escalation",
        "resolution_owner",
        "reports_to",
        "functional_reporting",
        "coverage",
    ]
    valid_from: datetime
    valid_until: datetime | None = None
    source: str = "administrator"
    assigned_by: str = ""
    status: Literal["proposed", "approved", "revoked"] = "approved"
    delegate_of: str | None = None
    approval_limit: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    grantor_person_id: str | None = None
    accepted_at: datetime | None = None
    revoked_at: datetime | None = None

    @model_validator(mode="after")
    def valid_period(self) -> "Assignment":
        if self.valid_from.tzinfo is None or (
            self.valid_until is not None and self.valid_until.tzinfo is None
        ):
            raise ValueError("Assignment timestamps require timezone")
        if self.valid_until is not None and self.valid_until <= self.valid_from:
            raise ValueError("Assignment expiry must follow start")
        return self

    def effective(self, instant: datetime) -> bool:
        return (
            (
                self.status == "approved"
                or (
                    self.status == "revoked"
                    and self.revoked_at is not None
                    and instant < self.revoked_at
                )
            )
            and self.valid_from <= instant
            and (self.valid_until is None or instant < self.valid_until)
            and (
                self.delegate_of is None
                or (self.accepted_at is not None and self.accepted_at <= instant)
            )
        )


class Process(Entity):
    require_accountable: bool = True
    require_responsible: bool = True
    name: str = Field(min_length=1, max_length=150)
    objective: str = Field(default="", max_length=4000)


class Activity(Model):
    id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=150)
    required: bool = True
    control: bool = False
    approval: bool = False
    repeat_allowed: bool = False
    evidence_requirement: str = Field(default="recorded complete event", max_length=1000)
    sla_minutes: float | None = Field(default=None, gt=0)


class Alternative(Model):
    name: str
    route: list[str] = Field(min_length=1, max_length=200)
    authorization: str = Field(min_length=1, max_length=200)


class SOP(Entity):
    process_id: str
    name: str = Field(min_length=1, max_length=150)
    version: int = Field(default=1, ge=1)
    status: Literal["draft", "in_review", "approved", "active", "superseded", "archived"] = "draft"
    effective_from: datetime | None = None
    effective_until: datetime | None = None
    trigger: str = Field(default="Case opened", max_length=2000)
    completion: str = Field(default="Case recorded complete", max_length=2000)
    activities: list[Activity] = Field(min_length=1, max_length=200)
    route: list[str] = Field(default_factory=list, max_length=500)
    precedence: list[tuple[str, str]] = Field(default_factory=list, max_length=500)
    alternatives: list[Alternative] = Field(default_factory=list, max_length=100)
    separation_of_duties: list[tuple[str, str]] = Field(default_factory=list, max_length=100)
    approved_by: str | None = None
    approved_at: datetime | None = None
    rationale: str = Field(default="", max_length=4000)
    document: str = Field(default="", max_length=30000)

    @field_validator("effective_from", "effective_until")
    @classmethod
    def aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("Effective timestamp requires timezone")
        return value


class Source(Entity):
    name: str = Field(min_length=1, max_length=150)
    provider: Literal["manual", "gmail", "slack", "jira"] = "manual"
    selected_resource: str = Field(default="", max_length=1000)
    status: Literal["active", "withdrawn"] = "active"
    allowed_user_ids: list[str] = Field(default_factory=list, max_length=500)
    complete_logging: bool = False
    retention_consent: bool = False
    sharing_consent: bool = False
    ai_consent: bool = False


class Case(Entity):
    source_id: str
    external_id: str = Field(min_length=1, max_length=150)
    process_id: str
    sop_id: str | None = None
    opened_at: datetime
    status: Literal["open", "complete"] = "open"
    authorization: str | None = None
    attributes: dict[str, JsonValue] = Field(default_factory=dict)

    @field_validator("opened_at")
    @classmethod
    def aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("Case timestamp requires timezone")
        return value


class Event(Entity):
    source_id: str
    external_id: str = Field(min_length=1, max_length=150)
    case_ids: list[str] = Field(min_length=1, max_length=100)
    activity: str = Field(min_length=1, max_length=150)
    step_instance: str = Field(min_length=1, max_length=150)
    lifecycle: Literal["start", "complete"]
    occurred_at: datetime | None = None
    observed_at: datetime = Field(default_factory=now)
    provider_recorded_at: datetime | None = None
    original_timezone: str | None = None
    precision: Literal["second", "minute", "day", "unknown"] = "second"
    actor_id: str | None = None
    evidence_class: Literal[
        "observed", "reported", "planned", "requested", "inferred", "unknown"
    ] = "observed"
    verification_status: Literal["verified", "pending", "rejected"] = "verified"
    source_version_id: str = ""
    source_record: str = Field(default="", max_length=10000)
    attributes: dict[str, JsonValue] = Field(default_factory=dict)

    @field_validator("occurred_at", "observed_at", "provider_recorded_at")
    @classmethod
    def aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("Event timestamp requires timezone")
        return value


class Instance(Model):
    step_instance: str
    activity: str
    start: datetime | None = None
    complete: datetime | None = None
    actor_id: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    processing_minutes: float | None = None


class Finding(Entity):
    process_id: str
    case_id: str | None = None
    sop_id: str | None = None
    kind: str
    classification: Literal[
        "confirmed_violation",
        "confirmed_delay",
        "authorized_deviation",
        "evidence_gap",
        "conflicting_evidence",
        "potential_inefficiency",
        "improvement_opportunity",
        "investigation_required",
        "unsupported_assessment",
    ]
    severity: Literal["info", "warning", "high"] = "warning"
    description: str
    expected: str = ""
    observed: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    uncertainty: str = ""
    next_action: str = "Review the supporting evidence and applicable procedure."
    detector_version: str = "orbit-1"
    analysis_run_id: str = ""
    fingerprint: str = ""
    lifecycle: Literal[
        "active", "under_investigation", "resolved", "superseded", "dismissed", "reopened", "stale"
    ] = "active"
    assessed_at: datetime | None = None


class OwnershipAssessment(Entity):
    process_id: str
    cutoff: datetime


class Analysis(Entity):
    process_id: str
    case_id: str
    sop_id: str | None
    cutoff: datetime
    instances: list[Instance]
    sequence: list[str]
    waiting_minutes: list[float]
    total_waiting_minutes: float
    processing_minutes: float
    processing_union_minutes: float
    elapsed_minutes: float | None
    observed_age_minutes: float | None
    longest_waiting_minutes: float | None
    waiting_before: str | None
    completed: bool
    parallel: bool
    warnings: list[str]
    findings: list[Finding]
    conformance: Literal["satisfied", "violated", "indeterminate", "unassessed"]


class Investigation(Entity):
    finding_id: str
    status: Literal[
        "open",
        "under_review",
        "evidence_requested",
        "confirmed",
        "dismissed",
        "corrective_action_proposed",
        "resolved",
        "reopened",
    ] = "open"
    resolution_owner_id: str | None = None
    rationale: str = Field(default="", max_length=4000)
    hypotheses: list[str] = Field(default_factory=list, max_length=100)
    corrective_action: str = Field(default="", max_length=4000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)


class Target(Entity):
    process_id: str
    name: str = Field(min_length=1, max_length=150)
    metric: Literal[
        "completed_cases",
        "accepted_deliverables",
        "sla_achievement",
        "throughput",
        "defect_free_completion",
        "rework_rate",
        "median_cycle_minutes",
    ] = "completed_cases"
    value: float = Field(gt=0)
    period_start: datetime
    period_end: datetime
    owner_id: str | None = None
    assumptions: str = Field(default="", max_length=4000)
    required_skill: str | None = Field(default=None, max_length=100)
    effort_minutes_per_case: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def period(self) -> "Target":
        if self.period_start.tzinfo is None or self.period_end.tzinfo is None:
            raise ValueError("Target timestamps require timezone")
        if self.period_end <= self.period_start:
            raise ValueError("Target end must follow start")
        if self.metric in {"sla_achievement", "rework_rate"} and self.value > 100:
            raise ValueError("Rate targets are percentages between 0 and 100")
        return self


class CapacityAllocation(Entity):
    process_id: str
    person_id: str
    valid_from: date
    valid_until: date
    working_weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4], max_length=7)
    daily_minutes: int = Field(gt=0, le=1440)
    occupied_minutes_per_day: int = Field(default=0, ge=0)
    absences: list[date] = Field(default_factory=list, max_length=366)
    skills: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def valid_availability(self) -> "CapacityAllocation":
        if self.valid_until < self.valid_from:
            raise ValueError("Availability end must follow its start")
        if self.occupied_minutes_per_day > self.daily_minutes:
            raise ValueError("Committed workload exceeds availability")
        if not self.working_weekdays or set(self.working_weekdays) - set(range(7)):
            raise ValueError("Choose working weekdays from Monday through Sunday")
        return self


class Scenario(Entity):
    process_id: str
    name: str = Field(min_length=1, max_length=150)
    activity: str = Field(min_length=1, max_length=150)
    reduction_fraction: float = Field(ge=0, le=1)
    assumptions: str = Field(min_length=1, max_length=4000)
    status: Literal["draft", "reviewed", "approved", "rejected"] = "draft"
    resolution_owner_id: str | None = None
    measure_from: datetime | None = None
    measure_until: datetime | None = None

    @model_validator(mode="after")
    def measurement_period(self) -> "Scenario":
        if self.measure_from is None and self.measure_until is None:
            return self
        if (
            self.measure_from is None
            or self.measure_until is None
            or self.measure_from.tzinfo is None
            or self.measure_until.tzinfo is None
            or self.measure_until <= self.measure_from
        ):
            raise ValueError("Provide a bounded, timezone-aware measurement window")
        return self


class Dataset(Model):
    people: list[Person] = Field(default_factory=list, max_length=10000)
    sops: list[SOP] = Field(default_factory=list, max_length=100)
    process_id: str
    source_id: str
    timezone: str | None = None
    cases: list[Case] = Field(max_length=10000)
    events: list[Event] = Field(max_length=50000)


class Record(Model):
    id: str
    kind: str
    data: dict[str, JsonValue]


class Page(Model):
    items: list[Record]
    total: int
    limit: int
    offset: int


class EvidenceRecord(Entity):
    source_id: str
    external_id: str = Field(min_length=1, max_length=200)
    title: str = Field(max_length=500)
    content: str = Field(max_length=10000)
    occurred_at: datetime | None = None
    content_hash: str = ""
    evidence_class: Literal[
        "observed", "reported", "planned", "requested", "inferred", "unknown"
    ] = "unknown"
    metadata: dict[str, JsonValue] = Field(default_factory=dict)


class ExtractionProposal(Entity):
    evidence_id: str
    source_id: str
    candidate: Event
    status: Literal["pending", "accepted", "rejected"] = "pending"
    supporting_span: str = Field(min_length=1, max_length=4000)
    rationale: str = Field(default="", max_length=4000)
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
