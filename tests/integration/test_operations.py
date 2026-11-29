"""Operational workflow, durable state, tenant isolation and withdrawal regression."""

import sqlite3
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Literal, cast

import pytest
from fastapi.testclient import TestClient
from tools.orbit import seed

from continuum.adapters.persistence.operations.sqlite import SQLiteOperationsRepository
from continuum.application.operations.service import Forbidden, OperationsService
from continuum.bootstrap import create_app
from continuum.config import Settings
from continuum.domain.operations.models import (
    SOP,
    Activity,
    Assignment,
    Case,
    Dataset,
    Event,
    Organization,
    Person,
    Process,
    Role,
    Scenario,
    Source,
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
