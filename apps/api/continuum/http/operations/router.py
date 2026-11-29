"""Authenticated operational APIs; legacy HTTP contracts remain unchanged."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import Field, JsonValue, SecretStr

from continuum.application.live_connectors import ConnectorError, ConnectorService
from continuum.application.operations.connector_ports import OperationalReader
from continuum.application.operations.importing import FileImport, decode_file
from continuum.application.operations.service import (
    RESOURCE_TYPES,
    Forbidden,
    OperationsService,
)
from continuum.application.sessions import InvalidCredentials, RateLimited
from continuum.domain.operations.detectors import DETECTORS, ownership_issues
from continuum.domain.operations.engine import validate_sop
from continuum.domain.operations.models import (
    PERMISSIONS,
    SOP,
    Assignment,
    CapacityAllocation,
    Dataset,
    ExtractionProposal,
    Investigation,
    Model,
    Organization,
    Page,
    Person,
    Process,
    Record,
    Role,
    Scenario,
    Source,
    Target,
    Unit,
    now,
)
from continuum.http.connectors import Provider, callback_path, connection_origin, transaction_cookie

router = APIRouter(prefix="/operations", tags=["operations"])
COOKIE = "orbit_session"


@dataclass(frozen=True)
class OperationsHTTPSettings:
    secret: bytes
    origins: frozenset[str]
    secure_cookie: bool = True


def service(request: Request) -> OperationsService:
    result = cast(OperationsService | None, getattr(request.app.state, "operations", None))
    if result is None:
        raise HTTPException(503, "Operational workspace is not configured.")
    return result


def origin(request: Request) -> OperationsHTTPSettings:
    config = cast(OperationsHTTPSettings, request.app.state.operations_http)
    supplied = request.headers.get("origin")
    if (
        request.method not in {"GET", "HEAD"} or supplied is not None
    ) and supplied not in config.origins:
        raise HTTPException(403, "Request origin is not allowed.")
    return config


def actor(request: Request, ops: Annotated[OperationsService, Depends(service)]) -> str:
    origin(request)
    try:
        return ops.authenticate(request.cookies.get(COOKIE))[0]
    except InvalidCredentials as exc:
        raise HTTPException(401, "Authentication required.") from exc
    except RateLimited as exc:
        raise HTTPException(429, "Too many requests.", headers={"Retry-After": "60"}) from exc


Ops = Annotated[OperationsService, Depends(service)]
User = Annotated[str, Depends(actor)]


class Credentials(Model):
    username: str = Field(min_length=1, max_length=32)
    password: SecretStr = Field(min_length=1, max_length=128)


class OperationalSession(Model):
    user_id: str
    username: str
    organizations: list[Organization]


@router.post("/session", response_model=OperationalSession)
def login(
    payload: Credentials, request: Request, response: Response, ops: Ops
) -> OperationalSession:
    config = origin(request)
    try:
        token, user, username = ops.sign_in(
            payload.username,
            payload.password.get_secret_value(),
            request.client.host if request.client else "unknown",
        )
    except InvalidCredentials as exc:
        raise HTTPException(401, "Invalid credentials.") from exc
    except RateLimited as exc:
        raise HTTPException(429, "Too many requests.", headers={"Retry-After": "60"}) from exc
    prior = request.cookies.get(COOKIE)
    if prior:
        ops.sign_out(prior)
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        secure=config.secure_cookie,
        samesite="strict",
        max_age=3600,
        path="/api/v1/operations",
    )
    return OperationalSession(
        user_id=user, username=username, organizations=ops.organizations(user)
    )


@router.get("/session", response_model=OperationalSession)
def session(request: Request, user: User, ops: Ops) -> OperationalSession:
    _, username = ops.authenticate(request.cookies.get(COOKIE))
    return OperationalSession(
        user_id=user, username=username, organizations=ops.organizations(user)
    )


@router.delete("/session", status_code=204)
def logout(request: Request, user: User, ops: Ops) -> Response:
    config = origin(request)
    ops.sign_out(request.cookies[COOKIE])
    request.app.state.connectors.disconnect("orbit:" + request.cookies[COOKIE])
    response = Response(status_code=204)
    response.delete_cookie(
        COOKIE,
        path="/api/v1/operations",
        secure=config.secure_cookie,
        httponly=True,
        samesite="strict",
    )
    return response


@router.get("/ready")
def ready(ops: Ops) -> dict[str, str]:
    return {"status": "ready", "storage": "transactional_sqlite"}


@router.get("/organizations", response_model=list[Organization])
def organizations(user: User, ops: Ops) -> list[Organization]:
    return ops.organizations(user)


@router.post("/organizations", response_model=Organization, status_code=201)
def organization(payload: Organization, user: User, ops: Ops) -> Organization:
    return ops.create_organization(user, payload)


@router.put("/organizations/{org}", response_model=Organization)
def update_organization(org: str, payload: Organization, user: User, ops: Ops) -> Organization:
    ops.authorize(org, user, "settings")
    payload.id = org
    ops.repo.update_organization(payload, user)
    return payload


@router.get("/organizations/{org}/resources/{kind}/{record_id}/versions")
def record_versions(
    org: str, kind: str, record_id: str, user: User, ops: Ops
) -> list[dict[str, JsonValue]]:
    ops.get(org, user, kind, record_id)
    if kind not in {"sops", "assignments", "targets", "scenarios", "investigations", "findings"}:
        raise ValueError("Version history is available for governance records")
    return ops.repo.history(org, record_id)


class TextProcedure(Model):
    process_id: str
    name: str = Field(min_length=1, max_length=150)
    document: str = Field(min_length=1, max_length=30000)


@router.post("/organizations/{org}/sops/from-text", response_model=SOP)
def procedure_from_text(org: str, payload: TextProcedure, user: User, ops: Ops) -> SOP:
    import re

    from continuum.domain.operations.models import Activity

    lines = [
        re.sub(r"^\s*(?:[-*]|\d+[.)])\s+", "", line).strip()
        for line in payload.document.splitlines()
        if re.match(r"^\s*(?:[-*]|\d+[.)])\s+", line)
    ]
    if not lines or len(lines) > 200:
        raise ValueError("Provide 1–200 numbered or bulleted activity lines for draft extraction")
    activities = [
        Activity(id=f"step-{index + 1}", name=line[:150]) for index, line in enumerate(lines)
    ]
    sop = SOP(
        process_id=payload.process_id,
        name=payload.name,
        document=payload.document,
        activities=activities,
        route=[activity.id for activity in activities],
    )
    return cast(SOP, ops.save(org, user, "sops", sop))


class StructureBundle(Model):
    units: list[Unit] = Field(default_factory=list, max_length=200)
    people: list[Person] = Field(default_factory=list, max_length=1000)
    processes: list[Process] = Field(default_factory=list, max_length=200)
    assignments: list[Assignment] = Field(default_factory=list, max_length=1000)
    sops: list[SOP] = Field(default_factory=list, max_length=200)
    dry_run: bool = True


@router.post("/organizations/{org}/structure/import")
def structure_import(
    org: str, payload: StructureBundle, user: User, ops: Ops
) -> dict[str, JsonValue]:
    ops.authorize(org, user, "structure")

    class PreviewRollback(Exception):
        pass

    ids: dict[str, str] = {}
    original_ids = [
        item.id
        for group in (
            payload.units,
            payload.people,
            payload.processes,
            payload.assignments,
            payload.sops,
        )
        for item in group
    ]
    if len(original_ids) != len(set(original_ids)):
        raise ValueError("Bundle identifiers must be unique")
    try:
        with ops.repo.transaction():
            pending = list(payload.units)
            while pending:
                ready = [
                    unit
                    for unit in pending
                    if not unit.parent_id
                    or unit.parent_id in ids
                    or unit.parent_id not in original_ids
                ]
                if not ready:
                    raise ValueError("Unresolved or cyclic unit parent references")
                for unit in ready:
                    old = unit.id
                    if unit.parent_id:
                        unit.parent_id = ids.get(unit.parent_id, unit.parent_id)
                    ids[old] = ops.save(org, user, "units", unit).id
                    pending.remove(unit)
            for process in payload.processes:
                old = process.id
                ids[old] = ops.save(org, user, "processes", process).id
            for person in payload.people:
                old = person.id
                person.unit_ids = [ids.get(value, value) for value in person.unit_ids]
                person.role_ids = [ids.get(value, value) for value in person.role_ids]
                ids[old] = ops.save(org, user, "people", person).id
            for assignment in payload.assignments:
                old = assignment.id
                assignment.person_id = ids.get(assignment.person_id, assignment.person_id)
                assignment.scope_id = ids.get(assignment.scope_id, assignment.scope_id)
                ids[old] = ops.save(org, user, "assignments", assignment).id
            for sop in payload.sops:
                old = sop.id
                sop.process_id = ids.get(sop.process_id, sop.process_id)
                ids[old] = ops.save(org, user, "sops", sop).id
            if payload.dry_run:
                raise PreviewRollback()
    except PreviewRollback:
        return {"status": "validated", "records": len(ids), "persisted": False}
    return {
        "status": "imported",
        "records": len(ids),
        "persisted": True,
        "identifier_mapping": cast(JsonValue, ids),
    }


class Membership(Model):
    username: str = Field(min_length=1, max_length=32)
    role: Role | None = Role.VIEWER
    password: SecretStr | None = Field(default=None, min_length=12, max_length=128)


@router.get("/organizations/{org}/members")
def members(org: str, user: User, ops: Ops) -> list[dict[str, str]]:
    ops.authorize(org, user, "members")
    return ops.repo.members(org)


@router.post("/organizations/{org}/members")
def member(org: str, payload: Membership, user: User, ops: Ops) -> dict[str, str | None]:
    with ops.repo.transaction():
        role = ops.authorize(org, user, "members")
        existing = ops.repo.user(payload.username)
        if (
            payload.role in {Role.OWNER, Role.ADMIN}
            or (existing and ops.repo.role(org, existing[0]) in {Role.OWNER, Role.ADMIN})
        ) and role != Role.OWNER:
            raise Forbidden()
        if existing is None:
            if payload.role is None or payload.password is None:
                raise ValueError("A password is required when provisioning a new user")
            user_id = ops.provision(payload.username, payload.password.get_secret_value())
        else:
            user_id = existing[0]
        ops.repo.set_membership(org, user_id, payload.role, user)
        return {"user_id": user_id, "role": payload.role.value if payload.role else None}


@router.get("/organizations/{org}/permissions")
def permissions(org: str, user: User, ops: Ops) -> dict[str, JsonValue]:
    role = ops.authorize(org, user)
    return {"role": role.value, "permissions": cast(JsonValue, sorted(PERMISSIONS[role]))}


@router.get("/organizations/{org}/audit")
def audit(
    org: str,
    user: User,
    ops: Ops,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict[str, JsonValue]]:
    ops.authorize(org, user, "members")
    return ops.repo.audit_history(org, limit, offset)


class MemberView(Model):
    user_id: str
    username: str
    role: Role


class WorkspaceState(Model):
    resources: dict[str, Page]
    metrics: dict[str, JsonValue]
    permissions: list[str]
    members: list[MemberView]
    audit: list[dict[str, JsonValue]]


@router.get("/organizations/{org}/workspace", response_model=WorkspaceState)
def workspace_state(
    org: str, user: User, ops: Ops, process_id: str | None = None
) -> WorkspaceState:
    role = ops.authorize(org, user)
    if process_id:
        ops.get(org, user, "processes", process_id)
    pages = {}
    for kind in RESOURCE_TYPES:
        records = ops.list_records(org, user, kind)
        pages[kind] = Page(items=records[:200], total=len(records), limit=200, offset=0)
    manager = "members" in PERMISSIONS[role]
    return WorkspaceState(
        resources=pages,
        metrics=ops.metrics(org, user, process_id),
        permissions=sorted(PERMISSIONS[role]),
        members=[MemberView.model_validate(member) for member in ops.repo.members(org)]
        if manager
        else [],
        audit=ops.repo.audit_history(org, 50, 0) if manager else [],
    )


@router.get("/organizations/{org}/resources/{kind}", response_model=Page)
def resources(
    org: str,
    kind: str,
    user: User,
    ops: Ops,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    process_id: str | None = None,
) -> Page:
    records = ops.list_records(org, user, kind)
    if process_id:
        records = [r for r in records if r.data.get("process_id") == process_id]
    return Page(
        items=records[offset : offset + limit], total=len(records), limit=limit, offset=offset
    )


@router.get("/organizations/{org}/resources/{kind}/{record_id}", response_model=Record)
def resource(org: str, kind: str, record_id: str, user: User, ops: Ops) -> Record:
    if kind not in RESOURCE_TYPES and kind != "imports":
        raise LookupError("Resource unavailable")
    return ops.get(org, user, kind, record_id)


Writable = (
    Person
    | Unit
    | Assignment
    | Process
    | SOP
    | Source
    | Investigation
    | Target
    | Scenario
    | CapacityAllocation
)


@router.post("/organizations/{org}/resources/{kind}", response_model=Record, status_code=201)
def create_resource(org: str, kind: str, payload: Writable, user: User, ops: Ops) -> Record:
    model = RESOURCE_TYPES.get(kind)
    if model is None or type(payload) is not model:
        raise ValueError("Payload does not match resource kind")
    result = ops.save(org, user, kind, payload)
    return Record(id=result.id, kind=kind, data=result.model_dump(mode="json"))


@router.put("/organizations/{org}/resources/{kind}/{record_id}", response_model=Record)
def update_resource(
    org: str, kind: str, record_id: str, payload: Writable, user: User, ops: Ops
) -> Record:
    model = RESOURCE_TYPES.get(kind)
    if model is None or type(payload) is not model:
        raise ValueError("Payload does not match resource kind")
    payload.id = record_id
    result = ops.save(org, user, kind, payload, updating=True)
    return Record(id=result.id, kind=kind, data=result.model_dump(mode="json"))


class GovernanceAction(Model):
    rationale: str = Field(default="", max_length=4000)
    effective_from: datetime | None = None


@router.post("/organizations/{org}/sops/{sop_id}/validate")
def validate(org: str, sop_id: str, user: User, ops: Ops) -> dict[str, JsonValue]:
    sop = ops.load(org, user, "sops", sop_id, SOP)
    issues = validate_sop(sop)
    return {"valid": not issues, "issues": cast(JsonValue, issues)}


@router.post("/organizations/{org}/sops/{sop_id}/{action}", response_model=SOP)
def govern(
    org: str, sop_id: str, action: str, payload: GovernanceAction, user: User, ops: Ops
) -> SOP:
    return ops.sop_action(org, user, sop_id, action, payload.rationale, payload.effective_from)


@router.post("/organizations/{org}/imports/preview", response_model=Record)
def preview(org: str, payload: Dataset, user: User, ops: Ops) -> Record:
    return ops.preview_import(org, user, payload)


@router.post("/organizations/{org}/imports/file", response_model=Record)
def preview_file(org: str, payload: FileImport, user: User, ops: Ops) -> Record:
    ops.authorize(org, user, "import")
    return ops.preview_import(org, user, decode_file(payload))


@router.post("/organizations/{org}/imports/{import_id}/confirm")
def confirm(org: str, import_id: str, request: Request, user: User, ops: Ops) -> dict[str, str]:
    return {"job_id": ops.confirm_import(org, user, import_id, request.cookies[COOKIE])}


@router.get("/organizations/{org}/jobs/{job_id}")
def job(org: str, job_id: str, user: User, ops: Ops) -> dict[str, JsonValue]:
    ops.authorize(org, user)
    result = ops.repo.job(org, job_id)
    if result["user_id"] != user:
        raise LookupError("Job unavailable")
    payload = cast(dict[str, JsonValue], result["payload"])
    if result["type"] == "import":
        staged = ops.repo.get(org, "imports", str(payload["import_id"]))
        if not ops.visible(org, user, staged):
            raise LookupError("Job unavailable")
    elif result["type"] == "analysis":
        if result["result"] is not None:
            # Stored aggregates may include event sources shared at publication time.
            for case_record in ops.repo.list_records(org, "cases"):
                if case_record.data.get("process_id") != payload.get("process_id"):
                    continue
                subject = Record(
                    id=case_record.id, kind="analyses", data={"case_id": case_record.id}
                )
                if not ops.visible(org, user, subject):
                    raise LookupError("Job unavailable")
    payload.pop("session_hash", None)
    result.pop("lease_owner", None)
    result.pop("idempotency_key", None)
    return result


@router.delete("/organizations/{org}/jobs/{job_id}", status_code=204)
def cancel_job(org: str, job_id: str, user: User, ops: Ops) -> Response:
    with ops.repo.transaction():
        job(org, job_id, user, ops)
        if not ops.repo.cancel(org, job_id):
            raise HTTPException(409, "Processing already ended.")
        ops.repo.audit(org, user, "job.cancelled", job_id)
    return Response(status_code=204)


class AnalyzeRequest(Model):
    cutoff: datetime = Field(default_factory=now)
    idempotency_key: str = Field(default_factory=lambda: now().isoformat(), max_length=200)


@router.post("/organizations/{org}/processes/{process_id}/analyze")
def analyze(
    org: str, process_id: str, payload: AnalyzeRequest, request: Request, user: User, ops: Ops
) -> dict[str, str]:
    ops.authorize(org, user, "analyze")
    ops.get(org, user, "processes", process_id)
    if payload.cutoff.tzinfo is None:
        raise ValueError("Analysis cutoff requires timezone")
    job_id = ops.enqueue(
        org,
        user,
        "analysis",
        f"{user}:{process_id}:{payload.idempotency_key}",
        {"process_id": process_id, "cutoff": payload.cutoff.isoformat()},
        request.cookies[COOKIE],
    )
    return {"job_id": job_id}


@router.get("/organizations/{org}/processes/{process_id}/metrics")
def metrics(org: str, process_id: str, user: User, ops: Ops) -> dict[str, JsonValue]:
    ops.get(org, user, "processes", process_id)
    return ops.metrics(org, user, process_id)


@router.get("/organizations/{org}/overview")
def overview(org: str, user: User, ops: Ops) -> dict[str, JsonValue]:
    return ops.metrics(org, user)


@router.get("/organizations/{org}/targets/{target_id}/assessment")
def assess(org: str, target_id: str, user: User, ops: Ops) -> dict[str, JsonValue]:
    return ops.assess_target(org, user, target_id)


@router.get("/organizations/{org}/scenarios/{scenario_id}/evaluation")
def evaluate(org: str, scenario_id: str, user: User, ops: Ops) -> dict[str, JsonValue]:
    return ops.evaluate_scenario(org, user, scenario_id)


class AnalystRequest(Model):
    operation: Literal["overview", "case", "ownership", "finding"]
    resource_id: str | None = None


@router.get("/analyst/capabilities")
def capabilities(user: User) -> dict[str, JsonValue]:
    return {
        "operations": ["overview", "case", "ownership", "finding"],
        "model_required": False,
        "external_source_processing": False,
    }


@router.post("/organizations/{org}/analyst/query")
def analyst(org: str, payload: AnalystRequest, user: User, ops: Ops) -> dict[str, JsonValue]:
    return ops.analyst(org, user, payload.operation, payload.resource_id)


class AnalystQuestion(Model):
    question: str = Field(min_length=3, max_length=500)
    process_id: str | None = None


@router.post("/organizations/{org}/analyst/ask")
def ask(org: str, payload: AnalystQuestion, user: User, ops: Ops) -> dict[str, JsonValue]:
    if len(payload.question.strip()) < 3:
        raise ValueError("Enter a question")
    return ops.ask(org, user, payload.question, payload.process_id)


@router.get("/organizations/{org}/ownership/validation")
def ownership_validation(org: str, user: User, ops: Ops) -> dict[str, JsonValue]:
    assignments = [
        Assignment.model_validate(r.data) for r in ops.list_records(org, user, "assignments")
    ]
    return {
        "assessed_at": now().isoformat(),
        "processes": [
            {
                "process_id": p.id,
                "process": p.name,
                "issues": cast(JsonValue, ownership_issues(p, assignments, now())),
            }
            for p in (
                Process.model_validate(r.data) for r in ops.list_records(org, user, "processes")
            )
        ],
        "detectors": [
            {"id": d.identifier, "version": d.version, "limitation": d.limitation}
            for d in DETECTORS
        ],
    }


class DelegationDecision(Model):
    action: Literal["accept", "revoke"]
    rationale: str = Field(min_length=1, max_length=4000)


@router.post("/organizations/{org}/assignments/{assignment_id}/decision", response_model=Assignment)
def delegation_decision(
    org: str, assignment_id: str, payload: DelegationDecision, user: User, ops: Ops
) -> Assignment:
    if not payload.rationale.strip():
        raise ValueError("Delegation decisions require a rationale")
    return ops.decide_delegation(org, user, assignment_id, payload.action, payload.rationale)


class ScenarioDecision(Model):
    status: Literal["reviewed", "approved", "rejected"]
    rationale: str = Field(min_length=1, max_length=4000)


@router.post("/organizations/{org}/scenarios/{scenario_id}/decision", response_model=Scenario)
def scenario_decision(
    org: str, scenario_id: str, payload: ScenarioDecision, user: User, ops: Ops
) -> Scenario:
    ops.authorize(org, user, "resolve")
    with ops.repo.transaction():
        ops.authorize(org, user, "resolve")
        scenario = ops.load(org, user, "scenarios", scenario_id, Scenario)
        ops.process_scope(org, user, scenario.process_id)
        transitions = {"draft": {"reviewed", "rejected"}, "reviewed": {"approved", "rejected"}}
        if not payload.rationale.strip() or payload.status not in transitions.get(
            scenario.status, set()
        ):
            raise ValueError("Invalid scenario decision or missing rationale")
        if payload.status == "approved":
            if not scenario.resolution_owner_id or scenario.measure_from is None:
                raise ValueError("Approval requires a measurement window and a resolution owner")
            result = ops.evaluate_scenario(org, user, scenario.id)
            if result["status"] != "estimated":
                raise ValueError("Approval requires an evidence-backed estimate")
        scenario.status = payload.status
        ops.repo.put(org, "scenarios", scenario, user)
        ops.repo.audit(
            org, user, "scenario.reviewed", scenario.id, {"rationale": payload.rationale}
        )
        return scenario


class ReadConsent(Model):
    confirm_read: Literal[True]
    confirm_retention: Literal[True]
    confirm_visibility: Literal[True]


@router.get("/connectors/{provider}")
def operational_connector_status(
    provider: Provider, request: Request, user: User, ops: Ops
) -> dict[str, JsonValue]:
    connectors = cast(ConnectorService, request.app.state.connectors)
    token = "orbit:" + request.cookies[COOKIE]
    return {
        "provider": provider,
        "configured": provider in connectors.providers,
        "account": connectors.account(token, provider),
        "unattended_sync": False,
    }


@router.post("/connectors/{provider}/start")
def operational_connector_start(
    provider: Provider, request: Request, response: Response, user: User, ops: Ops
) -> dict[str, str]:
    connectors = cast(ConnectorService, request.app.state.connectors)
    if request.headers.get("origin") != connection_origin(request, provider):
        raise HTTPException(409, "Use the configured connector origin.")
    try:
        url, browser = connectors.start("orbit:" + request.cookies[COOKIE], provider)
    except ConnectorError:
        raise HTTPException(503, "Provider authorization is unavailable.") from None
    config = origin(request)
    response.set_cookie(
        transaction_cookie(provider, operational=True),
        browser,
        max_age=300,
        httponly=True,
        secure=config.secure_cookie,
        samesite="lax",
        path=callback_path(provider),
    )
    return {"authorization_url": url}


@router.delete("/connectors/{provider}", status_code=204)
def operational_connector_disconnect(provider: Provider, request: Request, user: User) -> Response:
    request.app.state.connectors.disconnect("orbit:" + request.cookies[COOKIE], provider)
    return Response(status_code=204)


@router.post("/organizations/{org}/sources/{source_id}/retrieve")
def retrieve(
    org: str, source_id: str, payload: ReadConsent, request: Request, user: User, ops: Ops
) -> dict[str, JsonValue]:
    ops.authorize(org, user, "sources")
    source = ops.load(org, user, "sources", source_id, Source)
    if source.provider == "manual" or not source.retention_consent or source.status != "active":
        raise ValueError("An authorized selected provider source is required")
    token = "orbit:" + request.cookies[COOKIE]
    connectors = cast(ConnectorService, request.app.state.connectors)

    def active(current: str) -> bool:
        try:
            ops.authenticate(current[6:])
            ops.authorize(org, user, "sources")
            return ops.source_allowed(org, user, source.id)
        except (InvalidCredentials, Forbidden):
            return False

    try:
        batch = connectors.read_operational(
            token,
            source.provider,
            source.selected_resource,
            cast(OperationalReader, request.app.state.operational_readers[source.provider]),
            active,
        )
    except ConnectorError as exc:
        code = 429 if exc.reason in {"provider_rate_limited", "sync_busy"} else 409
        raise HTTPException(
            code, "Provider read unavailable; reconnect or verify selected-source permissions."
        ) from None
    if not active(token):
        raise Forbidden()
    return ops.retain_evidence(org, user, source.id, batch.records, batch.limited)


@router.post("/organizations/{org}/reviews", response_model=ExtractionProposal)
def extraction_proposal(
    org: str, payload: ExtractionProposal, user: User, ops: Ops
) -> ExtractionProposal:
    return ops.propose(org, user, payload)


class ReviewDecision(Model):
    accept: bool
    rationale: str = Field(min_length=1, max_length=4000)


@router.post(
    "/organizations/{org}/reviews/{proposal_id}/decision", response_model=ExtractionProposal
)
def review_decision(
    org: str, proposal_id: str, payload: ReviewDecision, user: User, ops: Ops
) -> ExtractionProposal:
    return ops.review(org, user, proposal_id, payload.accept, payload.rationale)


async def operation_error(request: Request, exc: Exception) -> Response:
    from fastapi.responses import JSONResponse

    if not request.url.path.startswith("/api/v1/operations"):
        return JSONResponse({"detail": "Service unavailable."}, status_code=500)
    if isinstance(exc, Forbidden):
        return JSONResponse({"detail": "Access is not permitted."}, status_code=403)
    if isinstance(exc, LookupError):
        return JSONResponse({"detail": "Record unavailable."}, status_code=404)
    if isinstance(exc, sqlite3.IntegrityError):
        return JSONResponse({"detail": "Conflicting record or invalid reference."}, status_code=409)
    return JSONResponse({"detail": "Invalid operational request."}, status_code=422)
