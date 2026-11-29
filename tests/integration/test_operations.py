"""Operational workflow, durable state, tenant isolation and withdrawal regression."""

import base64
import csv
import io
import json
import sqlite3
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from threading import Event as ThreadEvent
from threading import Thread
from typing import Literal, cast

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from tools.orbit import seed
from tools.orbit_showcase import WORKFLOWS, seed_showcase

from continuum.adapters.persistence.operations.sqlite import SQLiteOperationsRepository
from continuum.application.operations.importing import FileImport, decode_file
from continuum.application.operations.service import Forbidden, OperationsService, Publication
from continuum.bootstrap import create_app
from continuum.config import Settings
from continuum.domain.operations.authority import effective_authority
from continuum.domain.operations.models import (
    SOP,
    Activity,
    Assignment,
    CapacityAllocation,
    Case,
    Dataset,
    Event,
    Organization,
    Person,
    Process,
    Role,
    Scenario,
    Source,
    Target,
    now,
)


@pytest.fixture
def operations(tmp_path: Path) -> Iterator[tuple[OperationsService, str, str, str]]:
    repository = SQLiteOperationsRepository(tmp_path / "operations.sqlite")
    service = OperationsService(repository, b"fixture-operational-secret-32-bytes")
    owner = service.provision("owner", "fixture-password-123")
    other = service.provision("other", "fixture-password-123")
    org = service.create_organization(owner, Organization(name="Organization A"))
    service.create_organization(other, Organization(name="Organization B"))
    yield service, owner, other, org.id
    repository.close()


def setup_process(
    service: OperationsService, user: str, org: str
) -> tuple[Process, Source, Person]:
    process = Process.model_validate(
        service.save(org, user, "processes", Process(name="General process"))
    )
    source = Source.model_validate(
        service.save(
            org,
            user,
            "sources",
            Source(
                name="Test source",
                complete_logging=True,
                retention_consent=True,
                sharing_consent=True,
            ),
        )
    )
    person = Person.model_validate(
        service.save(org, user, "people", Person(name="Steward", user_id=user))
    )
    for relation in ("accountable", "approver"):
        service.save(
            org,
            user,
            "assignments",
            Assignment(
                person_id=person.id,
                scope_id=process.id,
                relationship=relation,
                valid_from=now() - timedelta(days=1),
            ),
        )
    return process, source, person


def dataset(process: Process, source: Source, person: Person) -> Dataset:
    opened = now() + timedelta(minutes=1)
    case = Case(
        source_id=source.id,
        external_id="same-external-id",
        process_id=process.id,
        opened_at=opened,
        status="complete",
    )
    events = [
        Event(
            source_id=source.id,
            external_id=lifecycle,
            case_ids=[case.external_id],
            activity="A",
            step_instance="step-1",
            lifecycle=cast(Literal["start", "complete"], lifecycle),
            occurred_at=opened + timedelta(minutes=offset),
            actor_id=person.id,
        )
        for lifecycle, offset in [("start", 10), ("complete", 20)]
    ]
    return Dataset(source_id=source.id, process_id=process.id, cases=[case], events=events)


def test_complete_import_analysis_scenario_and_replay(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, _, org = operations
    process, source, person = setup_process(service, owner, org)
    sop = service.save(
        org,
        owner,
        "sops",
        SOP(
            process_id=process.id,
            name="Procedure",
            activities=[Activity(id="A", name="A")],
            route=["A"],
        ),
    )
    service.sop_action(org, owner, sop.id, "submit-review", "")
    service.sop_action(org, owner, sop.id, "approve", "Reviewed", now() - timedelta(days=1))
    service.sop_action(org, owner, sop.id, "activate", "")
    data = dataset(process, source, person)
    preview = service.preview_import(org, owner, data)
    job_id = service.confirm_import(org, owner, preview.id)
    assert service.work_once("test-worker")
    assert service.repo.job(org, job_id)["status"] == "succeeded"
    cases = service.list_records(org, owner, "cases")
    assert len(cases) == 1 and cases[0].data["sop_id"] == sop.id
    metrics = service.analyze(org, owner, process.id, now() + timedelta(hours=3))
    assert metrics["completed_cases"] == 1
    scenario = service.save(
        org,
        owner,
        "scenarios",
        Scenario(
            process_id=process.id,
            name="Waiting reduction",
            activity="A",
            reduction_fraction=0.5,
            assumptions="Assume faster scheduling",
        ),
    )
    assert (
        service.evaluate_scenario(org, owner, scenario.id)["conditional_waiting_reduction_minutes"]
        == 5
    )
    replay = service.preview_import(org, owner, data)
    assert service.execute_import(org, owner, replay.id) == {
        "imported_cases": 0,
        "imported_events": 0,
    }
    cutoff = now() + timedelta(hours=3)
    service.analyze(org, owner, process.id, cutoff)
    before = len(service.list_records(org, owner, "analyses"))
    service.analyze(org, owner, process.id, cutoff)
    assert len(service.list_records(org, owner, "analyses")) == before


def test_conflicting_duplicate_rejects_whole_transaction(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, _, org = operations
    process, source, person = setup_process(service, owner, org)
    data = dataset(process, source, person)
    preview = service.preview_import(org, owner, data)
    service.execute_import(org, owner, preview.id)
    data.events[0].occurred_at = now() + timedelta(hours=1)
    conflicting = service.preview_import(org, owner, data)
    with pytest.raises(ValueError, match="Conflicting duplicate"):
        service.execute_import(org, owner, conflicting.id)
    assert len(service.list_records(org, owner, "events")) == 2


def test_case_identity_is_namespaced_by_source(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, _, org = operations
    process, source, person = setup_process(service, owner, org)
    for index in range(2):
        if index:
            source = Source.model_validate(
                service.save(
                    org, owner, "sources", Source(name="Second dataset", retention_consent=True)
                )
            )
        staged = service.preview_import(org, owner, dataset(process, source, person))
        service.execute_import(org, owner, staged.id)
    assert len(service.list_records(org, owner, "cases")) == 2


@pytest.mark.parametrize(
    "kind",
    [
        "people",
        "processes",
        "cases",
        "events",
        "sops",
        "findings",
        "analyses",
        "imports",
        "targets",
        "scenarios",
    ],
)
def test_other_organization_cannot_list(
    operations: tuple[OperationsService, str, str, str], kind: str
) -> None:
    service, _, other, org = operations
    with pytest.raises(Forbidden):
        service.list_records(org, other, kind)


def test_cross_tenant_reference_rejected_by_database(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, other, org = operations
    foreign_org = service.organizations(other)[0].id
    process = service.save(foreign_org, other, "processes", Process(name="Foreign"))
    person = Person(organization_id=org, name="Local")
    with pytest.raises(sqlite3.IntegrityError):
        service.repo.put(org, "people", person, owner, [(process.id, "invalid-cross-tenant")])
    assert service.list_records(org, owner, "people") == []


def test_source_withdrawal_hides_derived_results_and_staging(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, _, org = operations
    process, source, person = setup_process(service, owner, org)
    staged = service.preview_import(org, owner, dataset(process, source, person))
    service.execute_import(org, owner, staged.id)
    service.analyze(org, owner, process.id, now() + timedelta(hours=3))
    source.status = "withdrawn"
    service.save(org, owner, "sources", source, updating=True)
    for kind in ("cases", "events", "analyses", "imports"):
        assert service.list_records(org, owner, kind) == []
    assert all(r.data["kind"] == "ownership" for r in service.list_records(org, owner, "findings"))
    assert service.metrics(org, owner)["case_count"] == 0
    with pytest.raises(LookupError):
        service.confirm_import(org, owner, staged.id)


def test_removed_membership_blocks_jobs(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, other, org = operations
    service.repo.set_membership(org, other, Role.ANALYST, owner)
    process, source, person = setup_process(service, owner, org)
    staged = service.preview_import(org, other, dataset(process, source, person))
    job = service.confirm_import(org, other, staged.id)
    service.repo.set_membership(org, other, None, owner)
    assert service.work_once("worker")
    assert service.repo.job(org, job)["status"] == "failed"
    assert service.list_records(org, owner, "cases") == []


def test_final_owner_cannot_be_removed(operations: tuple[OperationsService, str, str, str]) -> None:
    service, owner, _, org = operations
    with pytest.raises(ValueError, match="final owner"):
        service.repo.set_membership(org, owner, None, owner)


def test_application_owner_is_not_business_approver(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, _, org = operations
    process = service.save(org, owner, "processes", Process(name="Process"))
    person = service.save(org, owner, "people", Person(name="Owner", user_id=owner))
    service.save(
        org,
        owner,
        "assignments",
        Assignment(
            person_id=person.id,
            scope_id=process.id,
            relationship="accountable",
            valid_from=now() - timedelta(days=1),
        ),
    )
    sop = service.save(
        org,
        owner,
        "sops",
        SOP(
            process_id=process.id, name="SOP", activities=[Activity(id="A", name="A")], route=["A"]
        ),
    )
    service.sop_action(org, owner, sop.id, "submit-review", "")
    with pytest.raises(Forbidden):
        service.sop_action(org, owner, sop.id, "approve", "Attempt", now())


def test_future_sop_activation_and_active_edit_are_blocked(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, _, org = operations
    process, _, _ = setup_process(service, owner, org)
    sop = service.save(
        org,
        owner,
        "sops",
        SOP(
            process_id=process.id, name="SOP", activities=[Activity(id="A", name="A")], route=["A"]
        ),
    )
    service.sop_action(org, owner, sop.id, "submit-review", "")
    service.sop_action(org, owner, sop.id, "approve", "Reviewed", now() + timedelta(days=1))
    with pytest.raises(ValueError, match="Future-effective"):
        service.sop_action(org, owner, sop.id, "activate", "")
    with pytest.raises(ValueError, match="Only drafts"):
        service.save(org, owner, "sops", sop, updating=True)


def test_durable_sessions_survive_restart_and_revoke(tmp_path: Path) -> None:
    path = tmp_path / "persistent.sqlite"
    first = SQLiteOperationsRepository(path)
    service = OperationsService(first, b"x" * 32)
    user = service.provision("owner", "fixture-password-123")
    token, _, _ = service.sign_in("owner", "fixture-password-123", "test")
    first.close()
    second = SQLiteOperationsRepository(path)
    service = OperationsService(second, b"x" * 32)
    assert service.authenticate(token)[0] == user
    service.sign_out(token)
    from continuum.application.sessions import InvalidCredentials

    with pytest.raises(InvalidCredentials):
        service.authenticate(token)
    second.close()


def test_job_lease_recovery_and_idempotency(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, _, org = operations
    job = service.repo.enqueue(org, owner, "test", "same", {})
    assert service.repo.enqueue(org, owner, "test", "same", {}) == job
    assert service.repo.claim("first", 1000) is not None
    assert service.repo.claim("second", 1001) is None
    recovered = service.repo.claim("second", 1301)
    assert recovered is not None and recovered["attempts"] == 2
    service.repo.finish(org, job, "first", {"bad": True}, None)
    assert service.repo.job(org, job)["status"] == "running"
    service.repo.cancel(org, job)
    service.repo.finish(org, job, "second", {"bad": True}, None)
    assert service.repo.job(org, job)["status"] == "cancelled"


def test_synthetic_seed_is_multidomain_and_idempotent(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, _, _ = operations
    orgs = seed(service, owner)
    assert seed(service, owner) == orgs
    assert len(orgs) == 3
    for org in orgs:
        assert service.metrics(org, owner)["completed_cases"] == 3
        assert len(service.list_records(org, owner, "findings")) >= 1


def test_showcase_uses_reproducible_history_and_matches_demo_calculations(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, other, _ = operations
    organizations = seed_showcase(service, owner, communications=True)
    assert seed_showcase(service, owner, communications=True) == organizations
    for org, workflow in zip(organizations, WORKFLOWS, strict=True):
        assert service.metrics(org, owner)["completed_cases"] == 23
        cases = {
            r.id: str(r.data["external_id"]) for r in service.list_records(org, owner, "cases")
        }
        assert len(cases) == 24
        findings = service.list_records(org, owner, "findings")
        expected = {
            "missing_control": "403",
            "rework": "404",
            "sla": "401",
            "route": "402",
        }
        for kind, suffix in expected.items():
            assert any(
                r.data["kind"] == kind
                and cases.get(str(r.data["case_id"])) == f"{workflow.prefix}-{suffix}"
                and (suffix != "402" or r.data["classification"] == "authorized_deviation")
                for r in findings
            )
        if workflow.prefix == "INC":
            assert any(
                "Missing responsible executor" in str(r.data["description"]) for r in findings
            )
        target = service.list_records(org, owner, "targets")[0]
        result = service.assess_target(org, owner, target.id)
        assert result["achievable_range"] == [6, 6]
        assert result["historical_sample_size"] == 18
        assert result["actual"] == 5
        assert result["available_capacity_minutes"] == 1500
        scenario = service.list_records(org, owner, "scenarios")[0]
        estimate = service.evaluate_scenario(org, owner, scenario.id)
        # Delayed approvals wait 70, 80, 90 and 100 minutes. The other 19 wait five.
        assert estimate["baseline_waiting_minutes"] == 435
        assert estimate["conditional_waiting_reduction_minutes"] == 108.75
        assert estimate["control_assessment"] == "potential_conflict"
        with pytest.raises(Forbidden):
            service.evaluate_scenario(org, other, scenario.id)
    meridian = organizations[0]
    assert len(service.list_records(meridian, owner, "evidence")) == 4
    review = service.list_records(meridian, owner, "reviews")[0]
    assert service.review(
        meridian, owner, review.id, True, "Verified the quoted report"
    ).status == ("accepted")


def test_http_operational_session_cannot_access_legacy(tmp_path: Path) -> None:
    settings = Settings(
        tmp_path / "missing.sqlite",
        tmp_path / "web",
        operations_db=tmp_path / "ops.sqlite",
        operations_secret=b"x" * 32,
        operations_origins=frozenset({"http://testserver"}),
        operations_secure_cookie=False,
    )
    app = create_app(settings)
    app.state.operations.provision("owner", "fixture-password-123")
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/operations/session",
                json={"username": "owner", "password": "fixture-password-123"},
            ).status_code
            == 403
        )
        response = client.post(
            "/api/v1/operations/session",
            headers={"Origin": "http://testserver"},
            json={"username": "owner", "password": "fixture-password-123"},
        )
        assert response.status_code == 200
        assert client.get("/api/v1/operations/session").status_code == 200
        assert client.get("/api/v1/operations/ready").status_code == 200
        assert client.get("/api/v1/ready").status_code == 503
        assert client.get("/api/v1/projects").status_code != 200
        org = client.post(
            "/api/v1/operations/organizations",
            headers={"Origin": "http://testserver"},
            json={"name": "HTTP Org"},
        ).json()
        process = client.post(
            f"/api/v1/operations/organizations/{org['id']}/resources/processes",
            headers={"Origin": "http://testserver"},
            json={"name": "HTTP Process", "objective": "Test"},
        )
        assert process.status_code == 201
        assert (
            client.get(f"/api/v1/operations/organizations/{org['id']}/resources/processes").json()[
                "total"
            ]
            == 1
        )


def test_two_connections_claim_a_job_only_once(
    operations: tuple[OperationsService, str, str, str], tmp_path: Path
) -> None:
    service, owner, _, org = operations
    job = service.repo.enqueue(org, owner, "test", "concurrent", {})
    # A separate connection exercises transactional SQLite acquisition.
    other = SQLiteOperationsRepository(tmp_path / "operations.sqlite")
    try:
        assert other.claim("connection-two", 1000) is not None
        assert service.repo.claim("connection-one", 1000) is None
        assert service.repo.job(org, job)["lease_owner"] == "connection-two"
    finally:
        other.close()


@pytest.mark.parametrize("kind", ["import", "analysis"])
@pytest.mark.parametrize("change", ["cancel", "withdraw", "revision", "revoked_session"])
def test_publication_honors_changes_while_preparing(
    operations: tuple[OperationsService, str, str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    change: str,
) -> None:
    service, owner, _, org = operations
    process, source, person = setup_process(service, owner, org)
    token, _, _ = service.sign_in("owner", "fixture-password-123", "test")
    staged = service.preview_import(org, owner, dataset(process, source, person))
    entered, release = ThreadEvent(), ThreadEvent()
    prepare: Callable[..., Publication]

    if kind == "import":
        job_id = service.confirm_import(org, owner, staged.id, token)
        prepare = service.prepare_import
        method = "prepare_import"
    else:
        service.execute_import(org, owner, staged.id)
        job_id = service.enqueue(
            org,
            owner,
            "analysis",
            "concurrent-test",
            {"process_id": process.id, "cutoff": (now() + timedelta(hours=3)).isoformat()},
            token,
        )
        prepare = service.prepare_analysis
        method = "prepare_analysis"

    def pause_after_prepare(*args, **kwargs):  # type: ignore[no-untyped-def]
        result = prepare(*args, **kwargs)
        entered.set()
        assert release.wait(5), "Concurrent change did not finish before publication"
        return result

    monkeypatch.setattr(service, method, pause_after_prepare)
    second_repo = SQLiteOperationsRepository(tmp_path / "operations.sqlite")
    second_service = OperationsService(second_repo, b"fixture-operational-secret-32-bytes")
    worker = Thread(target=service.work_once, args=("test",))
    worker.start()
    try:
        assert entered.wait(3)
        assert second_repo.job(org, job_id)["status"] == "running"
        if change == "cancel":
            assert second_repo.cancel(org, job_id)
        elif change == "withdraw":
            source.status = "withdrawn"
            second_service.save(org, owner, "sources", source, updating=True)
        elif change == "revision":
            process.name = "Changed during preparation"
            second_service.save(org, owner, "processes", process, updating=True)
        else:
            second_service.sign_out(token)
    finally:
        release.set()
        worker.join(timeout=6)
        second_repo.close()
    assert not worker.is_alive()
    expected = {
        "cancel": "cancelled",
        "withdraw": "cancelled",
        "revision": "queued",
        "revoked_session": "failed",
    }
    job = service.repo.job(org, job_id)
    assert job["status"] == expected[change]
    assert job["result"] is None
    if kind == "import":
        assert service.repo.list_records(org, "cases") == []
        assert service.repo.list_records(org, "events") == []
        assert service.repo.get(org, "imports", staged.id).data["status"] == "validated"
    else:
        assert service.repo.list_records(org, "analyses") == []
        assert service.repo.list_records(org, "findings") == []


def test_publication_first_cannot_be_cancelled(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, _, org = operations
    process, source, person = setup_process(service, owner, org)
    staged = service.preview_import(org, owner, dataset(process, source, person))
    job_id = service.confirm_import(org, owner, staged.id)
    assert service.work_once("test")
    assert not service.repo.cancel(org, job_id)
    assert service.repo.job(org, job_id)["status"] == "succeeded"
    assert len(service.repo.list_records(org, "events")) == 2
    source.status = "withdrawn"
    service.save(org, owner, "sources", source, updating=True)
    assert service.repo.job(org, job_id)["status"] == "succeeded"
    assert service.list_records(org, owner, "events") == []


def test_ownership_reassessment_preserves_history_and_ignores_older_cutoffs(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, _, org = operations
    process = service.save(org, owner, "processes", Process(name="Delivery"))
    person = service.save(org, owner, "people", Person(name="Steward"))
    old_cutoff = now()
    service.analyze(org, owner, process.id, old_cutoff)
    prior = next(
        record
        for record in service.list_records(org, owner, "findings")
        if record.data["description"] == "Missing accountable owner"
    )
    assignment = service.save(
        org,
        owner,
        "assignments",
        Assignment(
            person_id=person.id,
            scope_id=process.id,
            relationship="accountable",
            valid_from=old_cutoff + timedelta(seconds=1),
        ),
    )
    service.analyze(org, owner, process.id, old_cutoff + timedelta(seconds=2))
    assert service.get(org, owner, "findings", prior.id).data["lifecycle"] == "resolved"
    assert len(service.repo.history(org, prior.id)) == 2
    assert service.metrics(org, owner, process.id)["historical_findings"] == 1
    service.analyze(org, owner, process.id, old_cutoff)
    assert service.get(org, owner, "findings", prior.id).data["lifecycle"] == "resolved"
    revoked = Assignment.model_validate(assignment.model_dump())
    revoked.status = "revoked"
    service.save(org, owner, "assignments", revoked, updating=True)
    service.analyze(org, owner, process.id, old_cutoff + timedelta(seconds=3))
    assert service.analyst(org, owner, "finding", prior.id)["lifecycle"] == "reopened"


def test_scenario_requires_approved_activity_and_abstains_without_cases(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, _, org = operations
    process, _, _ = setup_process(service, owner, org)
    scenario = Scenario(
        process_id=process.id,
        name="Reduce queue time",
        activity="A",
        reduction_fraction=0.5,
        assumptions="Scheduling change only",
    )
    with pytest.raises(ValueError, match="approved procedure"):
        service.save(org, owner, "scenarios", scenario)
    sop = service.save(
        org,
        owner,
        "sops",
        SOP(
            name="Review",
            process_id=process.id,
            activities=[Activity(id="A", name="Review")],
            route=["A"],
        ),
    )
    service.sop_action(org, owner, sop.id, "submit-review", "")
    service.sop_action(org, owner, sop.id, "approve", "Reviewed", now())
    saved = service.save(org, owner, "scenarios", scenario)
    result = service.evaluate_scenario(org, owner, saved.id)
    assert result["status"] == "insufficient_data"
    assert result["control_assessment"] == "insufficient_information"
    assert result["conditional_waiting_reduction_minutes"] is None
    assert "preserved_controls" not in result


def test_delegation_is_limited_and_requires_acceptance_by_delegate(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, member, org = operations
    process, _, grantor = setup_process(service, owner, org)
    service.repo.set_membership(org, member, Role.MANAGER, owner)
    delegate = service.save(org, owner, "people", Person(name="Delegate", user_id=member))
    service.save(
        org,
        owner,
        "sops",
        SOP(
            process_id=process.id,
            name="Approval",
            activities=[Activity(id="A", name="Approval")],
            route=["A"],
        ),
    )
    instant = now()
    parent = service.save(
        org,
        owner,
        "assignments",
        Assignment(
            person_id=grantor.id,
            scope_id=process.id,
            activity_id="A",
            relationship="approver",
            approval_limit=100,
            currency="INR",
            valid_from=instant - timedelta(days=1),
        ),
    )
    candidate = Assignment(
        person_id=delegate.id,
        scope_id=process.id,
        relationship="approver",
        activity_id="A",
        valid_from=instant,
        valid_until=instant + timedelta(days=1),
        delegate_of=parent.id,
        approval_limit=75,
        currency="INR",
    )
    with pytest.raises(Forbidden):
        service.save(org, member, "assignments", candidate.model_copy())
    with pytest.raises(ValueError, match="narrower effective grant"):
        service.save(
            org, owner, "assignments", candidate.model_copy(update={"approval_limit": 101})
        )
    with pytest.raises(ValueError, match="narrower effective grant"):
        service.save(org, owner, "assignments", candidate.model_copy(update={"currency": "USD"}))
    saved = service.save(org, owner, "assignments", candidate)
    proposal = service.assignments(org)[saved.id]
    assert proposal.grantor_person_id == grantor.id
    assert proposal.status == "proposed"
    assert not effective_authority(proposal, service.assignments(org), now())
    with pytest.raises(Forbidden):
        service.decide_delegation(org, owner, saved.id, "accept", "Owner cannot accept")
    accepted = service.decide_delegation(org, member, saved.id, "accept", "Coverage accepted")
    assert effective_authority(accepted, service.assignments(org), now())
    revoked_parent = service.assignments(org)[parent.id]
    revoked_parent.status = "revoked"
    service.save(org, owner, "assignments", revoked_parent, updating=True)
    assert not effective_authority(accepted, service.assignments(org), now())
    assert accepted.accepted_at is not None
    assert effective_authority(accepted, service.assignments(org), accepted.accepted_at)


def test_capacity_forecast_respects_availability_and_historical_windows(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, _, org = operations
    process, source, person = setup_process(service, owner, org)
    start = datetime(2026, 11, 23, tzinfo=UTC)
    expected_cases, expected_events = [], []
    for week in range(4):
        for index in range(2):
            fixture = dataset(process, source, person)
            opened = start - timedelta(weeks=week) + timedelta(days=index, hours=9)
            case = fixture.cases[0]
            case.external_id, case.opened_at = f"case-{week}-{index}", opened
            expected_cases.append(case)
            for j, event in enumerate(fixture.events):
                event.case_ids = [case.external_id]
                event.external_id = f"{case.external_id}-{j}"
                event.occurred_at = opened + timedelta(minutes=j * 20)
                expected_events.append(event)
    import_id = service.preview_import(
        org,
        owner,
        Dataset(
            process_id=process.id,
            source_id=source.id,
            cases=expected_cases,
            events=expected_events,
        ),
    ).id
    service.execute_import(org, owner, import_id)
    service.analyze(org, owner, process.id, start + timedelta(weeks=1))
    target = service.save(
        org,
        owner,
        "targets",
        Target(
            process_id=process.id,
            name="Weekly delivery target",
            value=3,
            period_start=start,
            period_end=start + timedelta(weeks=1),
            required_skill="review",
            effort_minutes_per_case=900,
        ),
    )
    assert service.assess_target(org, owner, target.id)["status"] == "insufficient_data"
    service.save(
        org,
        owner,
        "capacity",
        CapacityAllocation(
            process_id=process.id,
            person_id=person.id,
            valid_from=date(2026, 11, 23),
            valid_until=date(2026, 11, 29),
            daily_minutes=480,
            occupied_minutes_per_day=120,
            absences=[date(2026, 11, 24)],
            skills=["review"],
        ),
    )
    assessment = service.assess_target(org, owner, target.id)
    assert assessment["available_capacity_minutes"] == 1440
    assert assessment["historical_sample_size"] == 6
    assert assessment["historical_range"] == [2.0, 2.0]
    assert assessment["achievable_range"] == [1.0, 1.0]
    assert assessment["actual"] == 2
    assert assessment["planning_gap"] == 2
    assert assessment["execution_gap"] == 1


def test_job_retry_backoff_and_terminal_recovery(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, _, org = operations
    job = service.repo.enqueue(org, owner, "test", "retry", {})
    assert service.repo.claim("worker", 1000)
    service.repo.retry(org, job, "worker", 1000)
    assert service.repo.claim("worker", 1001) is None
    assert service.repo.claim("worker", 1011)
    assert service.repo.claim("worker", 1400)
    assert service.repo.claim("worker", 1800) is None
    assert service.repo.job(org, job)["status"] == "failed"


def test_private_source_does_not_leak_through_metrics_or_analyst(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, other, org = operations
    service.repo.set_membership(org, other, Role.VIEWER, owner)
    process, source, person = setup_process(service, owner, org)
    source.allowed_user_ids = [owner]
    service.save(org, owner, "sources", source, updating=True)
    staged = service.preview_import(org, owner, dataset(process, source, person))
    service.execute_import(org, owner, staged.id)
    service.analyze(org, owner, process.id, now() + timedelta(hours=3))
    assert service.metrics(org, other)["case_count"] == 0
    assert service.analyst(org, other, "overview", None)["metrics"] == service.metrics(org, other)
    assert service.ask(org, other, "Where are the bottlenecks?", process.id)["classification"] == (
        "insufficient_data"
    )
    assert service.list_records(org, other, "imports") == []
    case_id = service.list_records(org, owner, "cases")[0].id
    with pytest.raises(LookupError):
        service.analyst(org, other, "case", case_id)


def test_packaged_migrations_match_authoritative_migrations() -> None:
    root = Path(__file__).resolve().parents[2]
    for migration in (root / "db/operations_migrations").glob("*.sql"):
        packaged = (
            root / "apps/api/continuum/adapters/persistence/operations/migrations" / migration.name
        )
        assert packaged.read_bytes() == migration.read_bytes()


def test_process_owner_cannot_modify_an_unassigned_process(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, other, org = operations
    process, _, _ = setup_process(service, owner, org)
    service.repo.set_membership(org, other, Role.PROCESS, owner)
    process.name = "Unauthorized change"
    with pytest.raises(Forbidden):
        service.save(org, other, "processes", process, updating=True)
    assert service.get(org, owner, "processes", process.id).data["name"] == "General process"


def test_structure_dry_run_and_text_draft_via_http(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            tmp_path / "missing.sqlite",
            tmp_path / "web",
            operations_db=tmp_path / "ops.sqlite",
            operations_secret=b"x" * 32,
            operations_origins=frozenset({"http://testserver"}),
            operations_secure_cookie=False,
        )
    )
    app.state.operations.provision("owner", "fixture-password-123")
    headers = {"Origin": "http://testserver"}
    with TestClient(app) as client:
        client.post(
            "/api/v1/operations/session",
            headers=headers,
            json={"username": "owner", "password": "fixture-password-123"},
        )
        org = client.post(
            "/api/v1/operations/organizations", headers=headers, json={"name": "Bundle org"}
        ).json()["id"]
        path = f"/api/v1/operations/organizations/{org}"
        bundle = {
            "processes": [{"id": "p1", "name": "Bundle process"}],
            "people": [{"id": "u1", "name": "Imported person"}],
            "assignments": [
                {
                    "person_id": "u1",
                    "scope_id": "p1",
                    "relationship": "accountable",
                    "valid_from": now().isoformat(),
                }
            ],
        }
        preview = client.post(path + "/structure/import", headers=headers, json=bundle)
        assert preview.status_code == 200 and preview.json()["persisted"] is False
        assert client.get(path + "/resources/processes").json()["total"] == 0
        imported = client.post(
            path + "/structure/import", headers=headers, json={**bundle, "dry_run": False}
        )
        assert imported.status_code == 200
        process = imported.json()["identifier_mapping"]["p1"]
        draft = client.post(
            path + "/sops/from-text",
            headers=headers,
            json={
                "process_id": process,
                "name": "Imported text",
                "document": "1. Collect request\n2. Review request",
            },
        )
        assert draft.status_code == 200
        assert draft.json()["status"] == "draft"
        assert len(draft.json()["activities"]) == 2


@pytest.mark.parametrize("file_format", ["csv", "xlsx", "json"])
def test_import_formats_publish_the_same_lifecycle(
    operations: tuple[OperationsService, str, str, str],
    file_format: str,
) -> None:
    service, owner, _, org = operations
    process, source, _ = setup_process(service, owner, org)
    opened = "2025-02-03T09:00:00+00:00"
    cases = ["FILE-1", opened, "complete", "expedite"]
    events = [
        ["E1", "intake", "step", "start", "2025-02-03T09:10:00+00:00"],
        ["E2", "intake", "step", "complete", "2025-02-03T09:30:00+00:00"],
    ]
    case_headings = ["case_id", "opened_at", "case_status", "route_authorization"]
    event_headings = ["event_id", "activity", "step_instance", "lifecycle", "timestamp"]
    if file_format == "csv":
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(case_headings + event_headings)
        writer.writerows([cases + event for event in events])
        content = stream.getvalue().encode()
    elif file_format == "xlsx":
        workbook = Workbook()
        sheet = workbook.active
        assert sheet is not None
        sheet.title = "Cases"
        sheet.append(["case_id", "opened_at", "status", "route_authorization"])
        sheet.append(cases)
        ledger = workbook.create_sheet("Event_Log")
        ledger.append(["case_id", *event_headings])
        for event in events:
            ledger.append(["FILE-1", *event])
        binary = io.BytesIO()
        workbook.save(binary)
        workbook.close()
        content = binary.getvalue()
    else:
        content = json.dumps(
            {
                "cases": [
                    {
                        "external_id": "FILE-1",
                        "status": "complete",
                        "authorization": "expedite",
                        "opened_at": opened,
                        "process_id": process.id,
                        "source_id": source.id,
                    }
                ],
                "events": [
                    {
                        "external_id": event[0],
                        "activity": event[1],
                        "step_instance": event[2],
                        "lifecycle": event[3],
                        "occurred_at": event[4],
                        "case_ids": ["FILE-1"],
                        "source_id": source.id,
                    }
                    for event in events
                ],
            }
        ).encode()
    imported = decode_file(
        FileImport(
            format=file_format,
            content_base64=base64.b64encode(content).decode(),
            process_id=process.id,
            source_id=source.id,
        )
    )
    preview = service.preview_import(org, owner, imported)
    assert service.execute_import(org, owner, preview.id) == {
        "imported_cases": 1,
        "imported_events": 2,
    }
    assert service.list_records(org, owner, "cases")[0].data["authorization"] == "expedite"
    service.analyze(org, owner, process.id, datetime(2025, 2, 4, tzinfo=UTC))
    analysis = service.list_records(org, owner, "analyses")[0].data
    assert analysis["elapsed_minutes"] == 30
    assert analysis["processing_minutes"] == 20
    assert analysis["total_waiting_minutes"] == 10


def test_reanalysis_resolves_missing_control_after_verified_lifecycle_import(
    operations: tuple[OperationsService, str, str, str],
) -> None:
    service, owner, _, org = operations
    process, source, person = setup_process(service, owner, org)
    sop = service.save(
        org,
        owner,
        "sops",
        SOP(
            process_id=process.id,
            name="Intake and verification",
            route=["A", "verify"],
            activities=[
                Activity(id="A", name="Intake"),
                Activity(id="verify", name="Verification", control=True),
            ],
        ),
    )
    service.sop_action(org, owner, sop.id, "submit-review", "")
    service.sop_action(org, owner, sop.id, "approve", "Verified", now())
    data = dataset(process, source, person)
    cutoff = data.cases[0].opened_at + timedelta(hours=2)
    preview = service.preview_import(org, owner, data)
    service.execute_import(org, owner, preview.id)
    service.analyze(org, owner, process.id, cutoff)
    finding = next(
        row
        for row in service.list_records(org, owner, "findings")
        if row.data["kind"] == "missing_control"
    )
    assert finding.data["lifecycle"] == "active"

    data.events.extend(
        Event(
            source_id=source.id,
            external_id=f"verification-{event.lifecycle}",
            case_ids=event.case_ids,
            activity="verify",
            step_instance="verification",
            lifecycle=event.lifecycle,
            occurred_at=event.occurred_at + timedelta(minutes=20) if event.occurred_at else None,
            actor_id=person.id,
        )
        for event in tuple(data.events)
    )
    corrected = service.preview_import(org, owner, data)
    assert service.execute_import(org, owner, corrected.id)["imported_events"] == 2
    service.analyze(org, owner, process.id, cutoff + timedelta(minutes=1))
    assert service.get(org, owner, "findings", finding.id).data["lifecycle"] == "resolved"
    assert len(service.repo.history(org, finding.id)) == 2
