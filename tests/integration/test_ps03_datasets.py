"""End-to-end regression tests for all four PS03 multi-route Excel datasets."""

import base64
import io
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from continuum.adapters.persistence.operations.sqlite import SQLiteOperationsRepository
from continuum.application.operations.importing import FileImport, decode_file
from continuum.application.operations.service import OperationsService
from continuum.bootstrap import create_app
from continuum.config import Settings
from continuum.domain.operations.engine import validate_sop
from continuum.domain.operations.models import Assignment, Organization, Person, Process, Source

PS03_DOMAINS = (
    (
        "PS03_1_Client_Delivery",
        [
            "Intake",
            "Requirements",
            "Design",
            "Build",
            "QA",
            "Client approval",
            "Release",
            "Handover",
        ],
        [
            "Intake",
            "Requirements",
            "Expedited design and build",
            "QA",
            "Client approval",
            "Release",
            "Handover",
        ],
        "QA",
        "Client approval",
    ),
    (
        "PS03_2_Procure_to_Pay",
        [
            "Request",
            "Budget review",
            "Supplier selection",
            "Purchase order",
            "Goods receipt",
            "Invoice match",
            "Payment approval",
            "Payment",
        ],
        [
            "Request",
            "Budget review",
            "Framework supplier order",
            "Goods receipt",
            "Invoice match",
            "Payment approval",
            "Payment",
        ],
        "Invoice match",
        "Payment approval",
    ),
    (
        "PS03_3_IT_Incident",
        [
            "Report",
            "Triage",
            "Assign",
            "Diagnose",
            "Mitigate",
            "Validate",
            "Resolve",
            "Postmortem",
        ],
        [
            "Report",
            "Triage",
            "Assign",
            "Known issue fast track",
            "Validate",
            "Resolve",
            "Postmortem",
        ],
        "Validate",
        "Assign",
    ),
    (
        "PS03_4_Employee_Onboarding",
        [
            "Offer accepted",
            "Identity check",
            "HR setup",
            "Equipment request",
            "Account setup",
            "Security training",
            "Manager review",
            "Activate",
        ],
        [
            "Offer accepted",
            "Identity check",
            "HR setup",
            "Preapproved provisioning",
            "Security training",
            "Manager review",
            "Activate",
        ],
        "Security training",
        "Manager review",
    ),
)


def _build_ps03_workbook(
    standard: list[str],
    alternative: list[str],
    mandatory: str,
    repeat_step: str,
) -> bytes:
    workbook = Workbook()
    cases_ws = workbook.active
    assert cases_ws is not None
    cases_ws.title = "Cases"
    cases_ws.append(
        [
            "case_id",
            "priority",
            "complexity",
            "opened_at",
            "status",
            "route_authorization",
            "channel",
            "site",
        ]
    )
    events_ws = workbook.create_sheet("Event_Log")
    events_ws.append(
        [
            "event_id",
            "case_id",
            "activity",
            "lifecycle",
            "timestamp",
            "actor_id",
            "department",
            "system",
            "step_instance",
        ]
    )
    employees_ws = workbook.create_sheet("Employees")
    employees_ws.append(["actor_id", "department", "role", "site"])
    employees_ws.append(["A001", "Operations", "Analyst", "HQ"])
    employees_ws.append(["A002", "Operations", "Reviewer", "HQ"])

    sop_ws = workbook.create_sheet("SOP")
    sop_ws.append(["route", "sequence", "activity", "control"])
    for seq, step in enumerate(standard, start=1):
        sop_ws.append(["Standard", seq, step, "Mandatory" if step == mandatory else "Required"])
    for seq, step in enumerate(alternative, start=1):
        sop_ws.append(
            ["Approved alternative", seq, step, "Mandatory" if step == mandatory else "Required"]
        )

    base = datetime(2026, 8, 10, 9, 0)
    scenarios: list[tuple[str, str, str, list[str]]] = [
        ("C001", "Completed", "Standard", standard),
        ("C002", "Completed", "Approved", alternative),
        ("C003", "Completed", "Standard", alternative),
        ("C004", "Completed", "Standard", [s for s in standard if s != mandatory]),
        ("C005", "In progress", "Standard", standard[:3]),
        (
            "C006",
            "Completed",
            "Standard",
            [
                item
                for step in standard
                for item in ([step, step] if step == repeat_step else [step])
            ],
        ),
    ]
    event_seq = 1
    for idx, (cid, status, auth, steps) in enumerate(scenarios):
        opened = base + timedelta(days=idx)
        cases_ws.append(
            [
                cid,
                "High",
                "Medium",
                opened.strftime("%Y-%m-%d %H:%M:%S"),
                status,
                auth,
                "Portal",
                "HQ",
            ]
        )
        cursor = opened
        for pos, step in enumerate(steps, start=1):
            start = cursor + timedelta(minutes=15)
            end = start + timedelta(minutes=25)
            actor = "A002" if step == repeat_step else "A001"
            for lifecycle, instant in (("Start", start), ("Complete", end)):
                events_ws.append(
                    [
                        f"E{event_seq:04d}",
                        cid,
                        step,
                        lifecycle,
                        instant.strftime("%Y-%m-%d %H:%M:%S"),
                        actor,
                        "Operations",
                        "CoreApp",
                        f"{cid}-S{pos}",
                    ]
                )
                event_seq += 1
            cursor = end

    buf = io.BytesIO()
    workbook.save(buf)
    return buf.getvalue()


@pytest.mark.parametrize("domain,standard,alternative,mandatory,repeat_step", PS03_DOMAINS)
def test_ps03_workbook_import_governance_and_analysis_all_domains(
    tmp_path: Path,
    domain: str,
    standard: list[str],
    alternative: list[str],
    mandatory: str,
    repeat_step: str,
) -> None:
    repo = SQLiteOperationsRepository(tmp_path / f"{domain}.sqlite")
    service = OperationsService(repo, b"fixture-operational-secret-32-bytes")
    try:
        owner = service.provision("owner", "fixture-password-123")
        org = service.create_organization(owner, Organization(name=domain)).id
        process = Process.model_validate(
            service.save(org, owner, "processes", Process(name=domain))
        )
        source = Source.model_validate(
            service.save(
                org,
                owner,
                "sources",
                Source(
                    name="Workbook upload",
                    complete_logging=True,
                    retention_consent=True,
                    sharing_consent=True,
                ),
            )
        )
        steward = Person.model_validate(
            service.save(org, owner, "people", Person(name="Steward", user_id=owner))
        )
        for relation in ("accountable", "approver"):
            service.save(
                org,
                owner,
                "assignments",
                Assignment(
                    person_id=steward.id,
                    scope_id=process.id,
                    relationship=relation,
                    valid_from=datetime(2026, 1, 1, tzinfo=UTC),
                ),
            )

        raw = _build_ps03_workbook(standard, alternative, mandatory, repeat_step)
        dataset = decode_file(
            FileImport(
                format="xlsx",
                content_base64=base64.b64encode(raw).decode(),
                source_id=source.id,
                process_id=process.id,
                timezone="UTC",
            )
        )
        assert len(dataset.sops) == 1
        assert validate_sop(dataset.sops[0]) == []

        preview = service.preview_import(org, owner, dataset)
        assert service.execute_import(org, owner, preview.id)["imported_cases"] == 6

        sop_id = service.list_records(org, owner, "sops")[0].id
        service.sop_action(org, owner, sop_id, "submit-review", "")
        service.sop_action(
            org,
            owner,
            sop_id,
            "approve",
            "Approved workbook SOP",
            datetime(2026, 1, 1, tzinfo=UTC),
        )
        service.sop_action(org, owner, sop_id, "activate", "")

        cases = service.list_records(org, owner, "cases")
        assert all(c.data["sop_id"] == sop_id for c in cases)
        by_ext = {str(c.data["external_id"]): c.id for c in cases}

        metrics = service.analyze(org, owner, process.id, datetime(2026, 9, 1, tzinfo=UTC))
        assert metrics["case_count"] == 6
        assert metrics["completed_cases"] == 5
        assert metrics["incomplete_cases"] == 1

        analyses = {
            str(a.data["case_id"]): a.data
            for a in service.list_records(org, owner, "analyses")
        }
        assert analyses[by_ext["C001"]]["conformance"] == "satisfied"
        assert analyses[by_ext["C002"]]["conformance"] == "satisfied"
        assert analyses[by_ext["C003"]]["conformance"] == "violated"
        assert analyses[by_ext["C004"]]["conformance"] == "violated"
        assert analyses[by_ext["C005"]]["conformance"] == "indeterminate"
        assert analyses[by_ext["C006"]]["conformance"] == "violated"

        findings = service.list_records(org, owner, "findings")
        by_case_kind = Counter(
            (str(f.data["case_id"]), str(f.data["kind"]), str(f.data["classification"]))
            for f in findings
        )
        assert by_case_kind[(by_ext["C002"], "route", "authorized_deviation")] == 1
        assert by_case_kind[(by_ext["C003"], "route", "confirmed_violation")] == 1
        assert by_case_kind[(by_ext["C004"], "missing_control", "confirmed_violation")] == 1
        assert by_case_kind[(by_ext["C006"], "rework", "confirmed_violation")] == 1
    finally:
        repo.close()


def _wait_job(
    client: TestClient, path: str, job_id: str, service: OperationsService
) -> dict[str, object]:
    for _ in range(50):
        service.work_once("test-worker")
        job: dict[str, object] = client.get(f"{path}/jobs/{job_id}").json()
        if job["status"] in {"succeeded", "failed", "cancelled"}:
            return job
    last: dict[str, object] = client.get(f"{path}/jobs/{job_id}").json()
    return last


def test_ps03_http_upload_approve_and_analyze_flow(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            tmp_path / "missing.sqlite",
            tmp_path / "web",
            operations_db=tmp_path / "http.sqlite",
            operations_secret=b"fixture-operational-secret-32-bytes",
            operations_origins=frozenset({"http://testserver"}),
            operations_secure_cookie=False,
        )
    )
    app.state.operations.provision("owner", "fixture-password-123")
    headers = {"Origin": "http://testserver"}
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/operations/session",
                headers=headers,
                json={"username": "owner", "password": "fixture-password-123"},
            ).status_code
            == 200
        )
        org = client.post(
            "/api/v1/operations/organizations",
            headers=headers,
            json={"name": "PS03 HTTP"},
        ).json()["id"]
        path = f"/api/v1/operations/organizations/{org}"
        proc = client.post(
            f"{path}/resources/processes",
            headers=headers,
            json={"name": "Client Delivery", "objective": "Deliver client engagements"},
        ).json()["id"]
        source = client.post(
            f"{path}/resources/sources",
            headers=headers,
            json={
                "name": "Upload",
                "provider": "manual",
                "complete_logging": True,
                "retention_consent": True,
                "sharing_consent": True,
            },
        ).json()["id"]
        user_id = client.get("/api/v1/operations/session").json()["user_id"]
        person = client.post(
            f"{path}/resources/people",
            headers=headers,
            json={"name": "Owner", "user_id": user_id},
        ).json()["id"]
        for rel in ("accountable", "approver"):
            client.post(
                f"{path}/resources/assignments",
                headers=headers,
                json={
                    "person_id": person,
                    "scope_id": proc,
                    "relationship": rel,
                    "valid_from": "2026-01-01T00:00:00Z",
                },
            )

        domain, standard, alternative, mandatory, repeat_step = PS03_DOMAINS[0]
        raw = _build_ps03_workbook(standard, alternative, mandatory, repeat_step)
        preview = client.post(
            f"{path}/imports/file",
            headers=headers,
            json={
                "format": "xlsx",
                "content_base64": base64.b64encode(raw).decode(),
                "source_id": source,
                "process_id": proc,
                "timezone": "UTC",
            },
        )
        assert preview.status_code == 200, preview.text
        import_id = preview.json()["id"]
        confirm = client.post(f"{path}/imports/{import_id}/confirm", headers=headers, json={})
        assert confirm.status_code == 200
        confirm_job = _wait_job(client, path, confirm.json()["job_id"], app.state.operations)
        assert confirm_job["status"] == "succeeded"

        sops = client.get(f"{path}/resources/sops").json()["items"]
        assert len(sops) == 1
        sop_id = sops[0]["id"]
        assert (
            client.post(f"{path}/sops/{sop_id}/validate", headers=headers, json={}).json()["valid"]
            is True
        )
        assert (
            client.post(
                f"{path}/sops/{sop_id}/submit-review", headers=headers, json={}
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"{path}/sops/{sop_id}/approve",
                headers=headers,
                json={"rationale": f"Approve {domain}", "effective_from": "2026-01-01T00:00:00Z"},
            ).status_code
            == 200
        )
        assert (
            client.post(f"{path}/sops/{sop_id}/activate", headers=headers, json={}).status_code
            == 200
        )

        analyze = client.post(
            f"{path}/processes/{proc}/analyze",
            headers=headers,
            json={"cutoff": "2026-09-01T00:00:00Z"},
        )
        assert analyze.status_code == 200
        analyze_job = _wait_job(client, path, analyze.json()["job_id"], app.state.operations)
        assert analyze_job["status"] == "succeeded"
        metrics = client.get(f"{path}/processes/{proc}/metrics").json()
        assert metrics["case_count"] == 6
        assert metrics["completed_cases"] == 5
        assert metrics["data_quality"] == {
            "with_data_warnings": 0,
            "satisfied": 2,
            "violated": 3,
            "indeterminate": 1,
        }
