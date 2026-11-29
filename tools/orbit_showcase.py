"""Reproducible synthetic ORBIT workspaces for the final demonstration."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Literal

from continuum.application.operations.service import OperationsService
from continuum.domain.operations.models import (
    SOP,
    Activity,
    Alternative,
    Assignment,
    CapacityAllocation,
    Case,
    Dataset,
    Event,
    EvidenceRecord,
    ExtractionProposal,
    Finding,
    Investigation,
    Organization,
    Person,
    Process,
    Scenario,
    Source,
    Target,
    Unit,
)

START = datetime(2025, 2, 3, tzinfo=UTC)
WEEK = timedelta(days=7)
CUTOFF = START + 4 * WEEK


@dataclass(frozen=True)
class Workflow:
    organization: str
    process: str
    objective: str
    prefix: str
    stages: tuple[tuple[str, str], ...]
    control: str
    approval: str
    rework: str
    expedited_route: tuple[str, ...]
    authorization: str


WORKFLOWS = (
    Workflow(
        "Meridian Client Services",
        "Client delivery",
        "Deliver client work after requirements, quality review and client approval.",
        "DEL",
        (
            ("intake", "Client intake"),
            ("requirements", "Gather requirements"),
            ("execution", "Execute work"),
            ("quality", "Quality review"),
            ("approval", "Client approval"),
            ("handover", "Delivery handover"),
        ),
        "quality",
        "approval",
        "execution",
        ("intake", "execution", "requirements", "quality", "approval", "handover"),
        "Expedited delivery authorization",
    ),
    Workflow(
        "Northstar Technology Operations",
        "Incident response",
        "Restore service, validate mitigation and record the resolution.",
        "INC",
        (
            ("report", "Incident report"),
            ("triage", "Severity triage"),
            ("assignment", "Responder assignment"),
            ("diagnosis", "Diagnose incident"),
            ("mitigation", "Mitigate incident"),
            ("validation", "Validate restoration"),
            ("resolution", "Approve resolution"),
        ),
        "validation",
        "resolution",
        "diagnosis",
        ("report", "triage", "assignment", "mitigation", "diagnosis", "validation", "resolution"),
        "Incident commander fast-track",
    ),
    Workflow(
        "Cedar Procurement",
        "Procure to pay",
        "Confirm budget, record receipt and validate invoices before releasing payment.",
        "PO",
        (
            ("request", "Purchase request"),
            ("budget", "Budget approval"),
            ("supplier", "Supplier selection"),
            ("order", "Issue purchase order"),
            ("receipt", "Goods receipt"),
            ("invoice", "Invoice validation"),
            ("payment", "Payment approval"),
        ),
        "invoice",
        "payment",
        "receipt",
        ("request", "supplier", "budget", "order", "receipt", "invoice", "payment"),
        "Urgent sourcing authorization",
    ),
)


def build_dataset(
    workflow: Workflow, process_id: str, source_id: str, steward: str, specialist: str
) -> Dataset:
    cases: list[Case] = []
    events: list[Event] = []
    standard = [stage for stage, _ in workflow.stages]
    for week in range(4):
        for sample in range(6):
            key = f"{workflow.prefix}-{week + 1}{sample + 1:02d}"
            opened = START + week * WEEK + timedelta(days=sample % 5, hours=8 + sample)
            route = list(workflow.expedited_route if sample == 1 else standard)
            if sample == 2:
                route.remove(workflow.control)
            if sample == 3:
                route.insert(route.index(workflow.rework), workflow.rework)
            if week == 3 and sample == 5:
                route = route[:3]
            complete = week < 3 or sample != 5
            cases.append(
                Case(
                    external_id=key,
                    process_id=process_id,
                    source_id=source_id,
                    opened_at=opened,
                    status="complete" if complete else "open",
                    authorization=workflow.authorization if sample == 1 else None,
                    attributes={
                        "synthetic": True,
                        "approval_amount": 7500 if workflow.prefix == "PO" and sample == 4 else 900,
                        "currency": "USD",
                        "accepted": complete and sample != 2,
                        "defect_free": complete and sample not in {2, 3},
                    },
                )
            )
            cursor = opened
            for position, activity in enumerate(route):
                delay = 70 + 10 * week if activity == workflow.approval and sample == 0 else 5
                duration = 55 if activity == workflow.approval and sample == 0 else 10 + sample
                start = cursor + timedelta(minutes=delay)
                cursor = start + timedelta(minutes=duration)
                actor = (
                    specialist
                    if activity != workflow.approval or workflow.prefix == "PO"
                    else steward
                )
                timestamps: tuple[tuple[Literal["start", "complete"], datetime], ...] = (
                    ("start", start),
                    ("complete", cursor),
                )
                for lifecycle, instant in timestamps:
                    events.append(
                        Event(
                            external_id=f"{key}-{position}-{lifecycle}",
                            case_ids=[key],
                            activity=activity,
                            step_instance=f"{key}-{position}",
                            lifecycle=lifecycle,
                            occurred_at=instant,
                            observed_at=instant,
                            actor_id=actor,
                            source_id=source_id,
                            source_record=f"Synthetic entry for {key}, {activity} {lifecycle}",
                        )
                    )
    return Dataset(
        source_id=source_id, process_id=process_id, cases=cases, events=events, timezone="UTC"
    )


def load_communications(
    service: OperationsService, org: str, user: str, case: Case, activity: str
) -> None:
    source = service.save(
        org,
        user,
        "sources",
        Source(name="Synthetic delivery communications", retention_consent=True),
    )
    span = f"The client reported completing approval for {case.external_id} in the delivery call."
    items = (
        ("email", "Synthetic email · Client follow-up", span),
        (
            "document",
            "Synthetic document · Quality checklist",
            f"Checklist for {case.external_id}. Inspect the release criteria before delivery.",
        ),
        (
            "decision",
            "Synthetic decision · Approval review",
            f"Confirm the approval time for {case.external_id} against the delivery ledger.",
        ),
        (
            "task",
            "Synthetic task · Validate handover",
            f"Obtain the acceptance record for {case.external_id} from the delivery lead.",
        ),
    )
    records = tuple(
        EvidenceRecord(
            source_id=source.id,
            external_id=f"showcase-{kind}",
            title=title,
            content=content,
            content_hash=sha256(content.encode()).hexdigest(),
            occurred_at=case.opened_at,
            evidence_class="reported" if kind == "email" else "requested",
            metadata={"synthetic": True, "document_kind": kind},
        )
        for kind, title, content in items
    )
    service.retain_evidence(org, user, source.id, records, False)
    email = next(
        row
        for row in service.list_records(org, user, "evidence")
        if row.data["external_id"] == "showcase-email"
    )
    service.propose(
        org,
        user,
        ExtractionProposal(
            evidence_id=email.id,
            source_id=source.id,
            supporting_span=span,
            candidate=Event(
                source_id=source.id,
                external_id=f"{case.external_id}-reported-approval",
                case_ids=[case.id],
                activity=activity,
                step_instance=f"{case.external_id}-communication",
                lifecycle="complete",
                precision="unknown",
                evidence_class="reported",
            ),
        ),
    )


def seed_showcase(
    service: OperationsService, user: str, *, communications: bool = False
) -> list[str]:
    organizations: list[str] = []
    for workflow in WORKFLOWS:
        name = f"Synthetic · {workflow.organization} Showcase"
        with service.repo.transaction():
            existing = next(
                (o for o in service.organizations(user) if o.name == name and o.synthetic), None
            )
            if existing:
                organizations.append(existing.id)
                if (
                    communications
                    and workflow.prefix == "DEL"
                    and not service.list_records(existing.id, user, "evidence")
                ):
                    case = showcase_case(service, existing.id, user, "DEL-401")
                    load_communications(service, existing.id, user, case, workflow.approval)
                continue
            org = service.create_organization(user, Organization(name=name, synthetic=True)).id
            populate_workflow(service, org, user, workflow)
            if communications and workflow.prefix == "DEL":
                case = showcase_case(service, org, user, "DEL-401")
                load_communications(service, org, user, case, workflow.approval)
            organizations.append(org)
    return organizations


def showcase_case(service: OperationsService, org: str, user: str, external_id: str) -> Case:
    return next(
        Case.model_validate(row.data)
        for row in service.list_records(org, user, "cases")
        if row.data["external_id"] == external_id
    )


def populate_workflow(service: OperationsService, org: str, user: str, workflow: Workflow) -> None:
    department = service.save(
        org, user, "units", Unit(name=workflow.organization, kind="department")
    )
    team = service.save(
        org, user, "units", Unit(name=f"{workflow.process} team", parent_id=department.id)
    )
    role = service.save(org, user, "units", Unit(name="Process specialist", kind="job_role"))
    steward = service.save(
        org,
        user,
        "people",
        Person(name="Avery Morgan", unit_ids=[department.id, team.id], user_id=user),
    )
    specialist = service.save(
        org, user, "people", Person(name="Samira Ellis", unit_ids=[team.id], role_ids=[role.id])
    )
    process = service.save(
        org, user, "processes", Process(name=workflow.process, objective=workflow.objective)
    )
    approved_at = START - timedelta(days=7)
    roles: tuple[Literal["accountable", "process_owner", "approver", "resolution_owner"], ...] = (
        "accountable",
        "process_owner",
        "approver",
        "resolution_owner",
    )
    for relationship in roles:
        service.save(
            org,
            user,
            "assignments",
            Assignment(
                person_id=steward.id,
                scope_id=process.id,
                relationship=relationship,
                valid_from=approved_at,
            ),
        )
    if workflow.prefix != "INC":
        service.save(
            org,
            user,
            "assignments",
            Assignment(
                person_id=specialist.id,
                scope_id=process.id,
                relationship="responsible",
                valid_from=approved_at,
            ),
        )
    sop = service.save(
        org,
        user,
        "sops",
        SOP(
            process_id=process.id,
            name=f"{workflow.process} operating procedure",
            trigger=workflow.stages[0][1],
            completion=workflow.stages[-1][1],
            activities=[
                Activity(
                    id=stage,
                    name=label,
                    control=stage == workflow.control,
                    approval=stage == workflow.approval
                    or (workflow.prefix == "PO" and stage == "budget"),
                    sla_minutes=30 if stage == workflow.approval else None,
                )
                for stage, label in workflow.stages
            ],
            route=[stage for stage, _ in workflow.stages],
            precedence=[(workflow.control, workflow.approval)],
            alternatives=[
                Alternative(
                    name="Expedited route",
                    route=list(workflow.expedited_route),
                    authorization=workflow.authorization,
                )
            ],
        ),
    )
    if workflow.prefix == "PO":
        for step in ("budget", workflow.approval):
            service.save(
                org,
                user,
                "assignments",
                Assignment(
                    person_id=specialist.id,
                    scope_id=process.id,
                    activity_id=step,
                    relationship="decision_authority",
                    valid_from=approved_at,
                    approval_limit=5000,
                    currency="USD",
                ),
            )
    service.sop_action(
        org, user, sop.id, "submit-review", "Showcase review", fixture_time=approved_at
    )
    service.sop_action(
        org,
        user,
        sop.id,
        "approve",
        "Synthetic workflow authorization",
        approved_at,
        fixture_time=approved_at,
    )
    service.sop_action(org, user, sop.id, "activate", "", fixture_time=approved_at)
    source = service.save(
        org,
        user,
        "sources",
        Source(
            name="Synthetic lifecycle ledger",
            complete_logging=True,
            retention_consent=True,
            sharing_consent=True,
        ),
    )
    staged = service.preview_import(
        org, user, build_dataset(workflow, process.id, source.id, steward.id, specialist.id)
    )
    service.execute_import(org, user, staged.id)
    service.analyze(org, user, process.id, CUTOFF)
    findings = [
        Finding.model_validate(row.data) for row in service.list_records(org, user, "findings")
    ]
    reviewed_case = showcase_case(service, org, user, f"{workflow.prefix}-403")
    finding = next(
        f for f in findings if f.case_id == reviewed_case.id and f.kind == "missing_control"
    )
    service.save(
        org,
        user,
        "investigations",
        Investigation(
            finding_id=finding.id,
            resolution_owner_id=steward.id,
            hypotheses=["The case advanced before its required control was recorded."],
            evidence_ids=finding.evidence_ids[:3],
        ),
    )
    period_start = START + 3 * WEEK
    service.save(
        org,
        user,
        "capacity",
        CapacityAllocation(
            person_id=specialist.id,
            process_id=process.id,
            valid_from=period_start.date(),
            valid_until=CUTOFF.date(),
            daily_minutes=420,
            occupied_minutes_per_day=120,
            skills=["case delivery"],
        ),
    )
    service.save(
        org,
        user,
        "targets",
        Target(
            process_id=process.id,
            name="Weekly completion target",
            value=8,
            period_start=period_start,
            period_end=CUTOFF,
            owner_id=steward.id,
            required_skill="case delivery",
            effort_minutes_per_case=240,
            assumptions="Synthetic plan assumes four hours of specialist effort per case.",
        ),
    )
    service.save(
        org,
        user,
        "scenarios",
        Scenario(
            process_id=process.id,
            name="Reduce approval queue waiting",
            activity=workflow.approval,
            reduction_fraction=0.25,
            assumptions="Scheduling reduces queue waiting by 25% with the approval retained.",
        ),
    )
