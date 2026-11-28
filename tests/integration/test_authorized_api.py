import logging
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from openpyxl import load_workbook

from continuum.adapters.connectors.registry import get_connector
from continuum.adapters.persistence.snapshot import publish_snapshot
from continuum.application.ingestion import validate_batch
from continuum.bootstrap import create_app
from continuum.config import Settings
from continuum.domain.identity import AuthSettings
from continuum.http.dependencies import SESSION_COOKIE

MIGRATION = Path(__file__).resolve().parents[2] / "db/migrations/001_initial.sql"
ORIGIN = "http://127.0.0.1:8000"
ROOT = "/api/v1"
NOW = "2026-08-12 09:00:00"
PASSWORD = "fixture-password"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def import_workbook(workbook: Path, snapshot: Path) -> None:
    batch = validate_batch(get_connector("excel").read(workbook))
    publish_snapshot(batch, snapshot, MIGRATION)


@pytest.fixture
def snapshot(workbook: Path, tmp_path: Path) -> Path:
    # The second project is fully restricted; all expected values are synthetic.
    wb = load_workbook(workbook)
    wb["Documents"].append(
        (
            "D010",
            "P002",
            "Decision record v1",
            "Approved",
            "2026-08-05 09:00:00",
            "U001",
            "Restricted",
            None,
            "release window approved as Sunday 09:00 for the initial pilot.",
        )
    )
    wb["Documents"].append(
        (
            "D011",
            "P002",
            "Decision record v2",
            "Approved",
            "2026-08-08 09:00:00",
            "U001",
            "Restricted",
            "D010",
            "Final revision: release window is Monday 09:00, replacing Sunday 09:00; "
            "reason: restricted fixture rationale.",
        )
    )
    wb["Meetings"].append(
        (
            "N002",
            "P002",
            "2026-08-08 11:00:00",
            "U001",
            "Restricted",
            "Review of Second project: restricted fixture rationale. "
            "The manager confirmed Monday 09:00 for release window; "
            "alternative Tuesday remains unapproved. See D011.",
        )
    )
    for row in wb["Readme"].iter_rows():
        if row[0].value in {"Documents", "Meetings"}:
            row[1].value = wb[str(row[0].value)].max_row - 1
    wb.save(workbook)
    wb.close()
    path = tmp_path / "snapshot.sqlite"
    import_workbook(workbook, path)
    return path


@pytest.fixture
def app(snapshot: Path, tmp_path: Path, auth_settings: AuthSettings) -> FastAPI:
    return create_app(Settings(snapshot, tmp_path / "web", auth_settings))


def client(app: FastAPI, origin: str = ORIGIN) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=origin, headers={"Origin": origin}
    )


async def login(http: httpx.AsyncClient, username: str = "staff") -> httpx.Response:
    return await http.post(ROOT + "/session", json={"username": username, "password": PASSWORD})


async def query(
    http: httpx.AsyncClient, project: str = "P001", cutoff: str = NOW
) -> httpx.Response:
    return await http.post(
        ROOT + "/query",
        json={
            "question": "What is the approved release window?",
            "project_id": project,
            "as_of": cutoff,
        },
    )


@pytest.mark.anyio
async def test_conversation_grounded_followups_and_context_isolation(app: FastAPI) -> None:
    async with client(app) as http:
        request = {"question": "When are we shipping?", "project_id": "P001", "as_of": NOW}
        assert (await http.post(ROOT + "/chat", json=request)).status_code == 401
        await login(http)
        first = await http.post(ROOT + "/chat", json=request)
        assert first.status_code == 200
        result = first.json()
        assert result["answer"]["value"] == "Tuesday 10:00" and "Tuesday 10:00" in result["reply"]
        follow = await http.post(
            ROOT + "/chat",
            json={
                **request,
                "question": "What was the original plan?",
                "context": result["context"],
            },
        )
        assert "Friday 18:00" in follow.json()["reply"]
        stale = await http.post(
            ROOT + "/chat",
            json={
                **request,
                "question": "What was it before?",
                "as_of": "2026-08-06 12:00:00",
                "context": result["context"],
            },
        )
        assert stale.json()["context"] is None and "Tuesday 10:00" not in stale.text
        denied = await http.post(
            ROOT + "/chat", json={**request, "project_id": "P002", "context": result["context"]}
        )
        assert (
            denied.json()["answer"]["status"] == "unavailable" and denied.json()["context"] is None
        )
        assert "Monday 09:00" not in denied.text


@pytest.mark.anyio
async def test_model_is_only_a_topic_router_and_cannot_override_auth(app: FastAPI) -> None:
    from continuum.application.conversation import ConversationService

    class Model:
        calls = 0

        def topic(self, question: str) -> str | None:
            self.calls += 1
            return "release window"

    model = Model()
    app.state.conversation = ConversationService(app.state.resolver, model)
    async with client(app) as http:
        await login(http)
        request = {"question": "What is our go-live timing?", "project_id": "P001", "as_of": NOW}
        answer = (await http.post(ROOT + "/chat", json=request)).json()
        assert answer["mode"] == "local_model" and answer["answer"]["value"] == "Tuesday 10:00"
        assert model.calls == 1
        denied = (await http.post(ROOT + "/chat", json={**request, "project_id": "P002"})).json()
        assert denied["answer"]["status"] == "unavailable" and model.calls == 1


@pytest.mark.anyio
async def test_gemini_requires_per_question_opt_in_and_authorized_project(app: FastAPI) -> None:
    from continuum.application.conversation import ConversationService

    class Model:
        calls = 0

        def topic(self, question: str) -> str | None:
            self.calls += 1
            return "release window"

    model = Model()
    app.state.conversation = ConversationService(app.state.resolver, gemini=model)
    async with client(app) as http:
        await login(http)
        request = {"question": "What is our go-live timing?", "project_id": "P001", "as_of": NOW}
        assert (await http.get(ROOT + "/chat/capabilities")).json() == {"gemini_available": True}
        no_consent = (await http.post(ROOT + "/chat", json=request)).json()
        assert no_consent["answer"]["status"] == "insufficient_evidence" and model.calls == 0
        consent = (
            await http.post(ROOT + "/chat", json={**request, "allow_cloud_model": True})
        ).json()
        assert (
            consent["mode"] == "gemini_model"
            and consent["answer"]["value"] == "Tuesday 10:00"
            and model.calls == 1
        )
        denied = (
            await http.post(
                ROOT + "/chat", json={**request, "project_id": "P002", "allow_cloud_model": True}
            )
        ).json()
        assert denied["answer"]["status"] == "unavailable" and model.calls == 1
        await login(http, "external")
        assert (await http.get(ROOT + "/chat/capabilities")).json() == {"gemini_available": False}
        denied = (
            await http.post(ROOT + "/chat", json={**request, "allow_cloud_model": True})
        ).json()
        assert denied["answer"]["status"] == "unavailable" and model.calls == 1


def params(project: str = "P001", cutoff: str = NOW) -> dict[str, str]:
    return {"project_id": project, "as_of": cutoff}


@pytest.mark.anyio
async def test_every_data_route_requires_authentication(app: FastAPI) -> None:
    async with client(app) as http:
        responses = [
            await query(http),
            await http.get(ROOT + "/projects", params={"as_of": NOW}),
            await http.get(ROOT + "/decisions", params=params()),
            await http.get(ROOT + "/history", params={**params(), "topic": "release window"}),
            await http.get(ROOT + "/sources/D003", params=params()),
            await http.get(ROOT + "/graph/P001", params={"as_of": NOW}),
            await http.get(ROOT + "/session"),
        ]
        for response in responses:
            assert response.status_code == 401
            assert response.json() == {"detail": "Authentication required."}
            assert response.headers["cache-control"] == "private, no-store"
            assert len(response.headers["x-request-id"]) == 32


@pytest.mark.anyio
async def test_role_is_server_owned_and_validation_never_echoes_secrets(app: FastAPI) -> None:
    async with client(app) as http:
        injected = await http.post(
            ROOT + "/session", json={"username": "staff", "password": PASSWORD, "role": "Manager"}
        )
        assert injected.status_code == 422
        assert PASSWORD not in injected.text
        for username in ("staff", "unknown"):
            failed = await http.post(
                ROOT + "/session", json={"username": username, "password": "incorrect"}
            )
            assert failed.status_code == 401
            assert failed.json() == {"detail": "Invalid credentials."}
            assert "set-cookie" not in failed.headers
        response = await login(http)
        assert response.json() == {"username": "staff", "role": "Staff"}
        cookie = response.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=strict" in cookie
        assert "path=/api/v1" in cookie and "max-age=3600" in cookie
        assert "secure" not in cookie
        injected_query = await http.post(
            ROOT + "/query",
            json={
                "project_id": "P002",
                "as_of": NOW,
                "question": "release window",
                "viewer_role": "Manager",
            },
        )
        assert injected_query.status_code == 422
        assert (await query(http, "P002")).json()["status"] == "unavailable"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("username", "project_ids"),
    [
        ("staff", ["P001"]),
        ("manager", ["P001", "P002"]),
        ("external", []),
    ],
)
async def test_all_roles_and_resource_surfaces(
    app: FastAPI, username: str, project_ids: list[str]
) -> None:
    async with client(app) as http:
        assert (await login(http, username)).status_code == 200
        projects = await http.get(ROOT + "/projects", params={"as_of": NOW})
        assert [item["project_id"] for item in projects.json()["projects"]] == project_ids
        for project, source_id, value in (
            ("P001", "D003", "Tuesday 10:00"),
            ("P002", "D011", "Monday 09:00"),
        ):
            result = await query(http, project)
            history = await http.get(
                ROOT + "/history", params={**params(project), "topic": "release window"}
            )
            source = await http.get(ROOT + "/sources/" + source_id, params=params(project))
            graph = await http.get(ROOT + "/graph/" + project, params={"as_of": NOW})
            catalog = await http.get(ROOT + "/decisions", params=params(project))
            if project in project_ids:
                assert result.json()["value"] == value
                assert history.status_code == source.status_code == graph.status_code == 200
                assert history.json()["versions"][-1]["state"] == "active"
                assert source.json()["source_id"] == source_id
                assert catalog.status_code == 200
                decision = next(
                    item
                    for item in catalog.json()["decisions"]
                    if item["topic"] == "release window"
                )
                assert decision["source_id"] == source_id and decision["value"] == value
                nodes = {node["id"] for node in graph.json()["nodes"]}
                assert source_id in nodes
                for edge in graph.json()["edges"]:
                    assert {edge["source_id"], edge["target_id"], edge["evidence_id"]} <= nodes
                assert "T001" not in nodes
            else:
                body = result.json()
                assert body == (await query(http, "P999")).json()
                assert body["status"] == "unavailable" and body["citations"] == []
                assert body["value"] is None and body["project_id"] is None
                for item in (history, source, graph, catalog):
                    assert item.status_code == 404
                    assert item.json() == {"detail": "Resource unavailable."}
                    assert source_id not in item.text and value not in item.text


@pytest.mark.anyio
async def test_future_and_wrong_project_sources_and_history_pagination(app: FastAPI) -> None:
    async with client(app) as http:
        await login(http, "manager")
        at_revision = "2026-08-08 09:00:00"
        assert (
            await http.get(ROOT + "/sources/D003", params=params(cutoff=at_revision))
        ).status_code == 200
        assert (
            await http.get(ROOT + "/sources/N001", params=params(cutoff=at_revision))
        ).status_code == 404
        assert (
            await http.get(ROOT + "/sources/D003", params=params(cutoff="2026-08-08 08:59:59"))
        ).status_code == 404
        assert (await http.get(ROOT + "/sources/D003", params=params("P002"))).status_code == 404
        assert (await http.get(ROOT + "/sources/T001", params=params())).status_code == 404
        historical = await http.get(
            ROOT + "/history",
            params={
                **params(cutoff="2026-08-07 09:00:00"),
                "topic": "release window",
            },
        )
        assert [item["source_id"] for item in historical.json()["versions"]] == ["D002"]
        paged = await http.get(
            ROOT + "/history",
            params={
                **params(),
                "topic": "release window",
                "limit": 1,
                "offset": 1,
            },
        )
        assert paged.json()["total"] == 2
        assert [item["source_id"] for item in paged.json()["versions"]] == ["D003"]
        graph = await http.get(ROOT + "/graph/P001", params={"as_of": at_revision})
        assert "N001" not in graph.text and "M001" not in graph.text


@pytest.mark.anyio
async def test_origin_session_rotation_and_logout(app: FastAPI) -> None:
    async with client(app) as http:
        response = await http.post(
            ROOT + "/session",
            headers={"Origin": "https://other.test"},
            json={"username": "manager", "password": PASSWORD},
        )
        assert response.status_code == 403
        assert "set-cookie" not in response.headers
        await login(http, "manager")
        previous = http.cookies.get(SESSION_COOKIE)
        assert previous
        assert (
            await http.post(
                ROOT + "/query",
                headers={"Origin": "https://other.test"},
                json={"question": "release window", "as_of": NOW},
            )
        ).status_code == 403
        assert (
            await http.get(
                ROOT + "/projects", headers={"Origin": "https://other.test"}, params={"as_of": NOW}
            )
        ).status_code == 403
        await login(http, "staff")
        current = http.cookies.get(SESSION_COOKIE)
        assert current and current != previous
        async with client(app) as other:
            other.cookies.set(SESSION_COOKIE, previous)
            assert (await query(other)).status_code == 401
        assert (await query(http, "P002")).json()["status"] == "unavailable"
        result = await http.delete(ROOT + "/session")
        assert result.status_code == 204
        assert "max-age=0" in result.headers["set-cookie"].lower()
        async with client(app) as replay:
            replay.cookies.set(SESSION_COOKIE, current)
            assert (await query(replay)).status_code == 401


@pytest.mark.anyio
async def test_mixed_visibility_and_reference_redaction(
    snapshot: Path, workbook: Path, tmp_path: Path, auth_settings: AuthSettings
) -> None:
    wb = load_workbook(workbook)
    wb["Documents"].cell(3, 7).value = "Restricted"  # hidden predecessor D002
    wb.save(workbook)
    wb.close()
    import_workbook(workbook, snapshot)
    app = create_app(Settings(snapshot, tmp_path / "web", auth_settings))
    async with client(app) as http:
        await login(http)
        answer = (await query(http)).json()
        assert answer["status"] == "partial" and answer["value"] == "Tuesday 10:00"
        assert answer["previous_value"] is None and answer["business_reason"] is None
        catalog = await http.get(ROOT + "/decisions", params=params())
        assert catalog.status_code == 200
        decision = catalog.json()["decisions"][0]
        assert decision["value"] == "Tuesday 10:00" and decision["business_reason"] is None
        assert "D002" not in catalog.text
        assert [item["source_id"] for item in answer["citations"]] == ["D003"]
        source = await http.get(ROOT + "/sources/D003", params=params())
        assert source.status_code == 200 and source.json()["excerpt"] is None
        assert "D002" not in source.text
        history = await http.get(ROOT + "/history", params={**params(), "topic": "release window"})
        assert "D002" not in history.text
        graph = await http.get(ROOT + "/graph/P001", params={"as_of": NOW})
        assert "D002" not in graph.text
        assert (await http.get(ROOT + "/sources/D002", params=params())).status_code == 404


@pytest.mark.anyio
async def test_hidden_successor_cannot_make_old_value_current(
    snapshot: Path, workbook: Path, tmp_path: Path, auth_settings: AuthSettings
) -> None:
    wb = load_workbook(workbook)
    wb["Documents"].cell(2, 7).value = "Restricted"
    wb.save(workbook)
    wb.close()
    import_workbook(workbook, snapshot)
    app = create_app(Settings(snapshot, tmp_path / "web", auth_settings))
    async with client(app) as http:
        await login(http)
        assert (await query(http, cutoff="2026-08-07 09:00:00")).json()["value"] == "Friday 18:00"
        assert (await query(http)).json()["status"] == "unavailable"
        catalog = await http.get(ROOT + "/decisions", params=params())
        assert catalog.status_code == 200 and catalog.json()["decisions"] == []
        earlier = await http.get(
            ROOT + "/decisions", params={**params(), "as_of": "2026-08-07 09:00:00"}
        )
        assert (
            earlier.status_code == 200 and earlier.json()["decisions"][0]["value"] == "Friday 18:00"
        )
        history = await http.get(ROOT + "/history", params={**params(), "topic": "release window"})
        assert history.status_code == 404 and history.json() == {"detail": "Resource unavailable."}
        graph = await http.get(ROOT + "/graph/P001", params={"as_of": NOW})
        assert "D003" not in graph.text


@pytest.mark.anyio
async def test_future_reference_redacts_raw_excerpt(
    snapshot: Path, workbook: Path, tmp_path: Path, auth_settings: AuthSettings
) -> None:
    wb = load_workbook(workbook)
    wb["Messages"].cell(2, 3).value = "2026-08-06 09:00:00"
    wb.save(workbook)
    wb.close()
    import_workbook(workbook, snapshot)
    app = create_app(Settings(snapshot, tmp_path / "web", auth_settings))
    async with client(app) as http:
        await login(http)
        before = await http.get(ROOT + "/sources/M001", params=params(cutoff="2026-08-07 09:00:00"))
        assert before.status_code == 200 and before.json()["excerpt"] is None
        after = await http.get(ROOT + "/sources/M001", params=params())
        assert after.json()["excerpt"] == "Please check D003."


@pytest.mark.anyio
async def test_safe_logging_large_body_and_snapshot_failure(
    app: FastAPI, snapshot: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="continuum.requests")
    async with client(app) as http:
        await login(http)
        large = await http.post(ROOT + "/query", content=b"x" * 17000)
        assert large.status_code == 413
        await http.get(ROOT + "/sources/D003", params=params())
        await http.post(
            ROOT + "/query",
            json={
                "question": "release window private-sentinel",
                "project_id": "P001",
                "as_of": NOW,
            },
        )
        snapshot.write_bytes(b"invalid snapshot")
        failed = await query(http)
        assert failed.status_code == 503
        assert failed.json() == {"detail": "Organizational knowledge is unavailable."}
        assert failed.headers["cache-control"] == "private, no-store"
    assert "route=/api/v1/sources/{source_id}" in caplog.text
    for secret in (PASSWORD, "private-sentinel", "D003", "P001"):
        assert secret not in caplog.text


@pytest.mark.anyio
async def test_hosted_cookie_secure_and_docs_disabled(
    snapshot: Path, tmp_path: Path, auth_settings: AuthSettings
) -> None:
    hosted = replace(auth_settings, secure_cookie=True, origins=frozenset({"https://demo.test"}))
    app = create_app(Settings(snapshot, tmp_path / "web", hosted))
    async with client(app, "https://demo.test") as http:
        response = await login(http)
        assert "secure" in response.headers["set-cookie"].lower()
        assert (await http.get(ROOT + "/session")).status_code == 200
        assert (await http.get("/openapi.json")).status_code == 404


@pytest.mark.anyio
async def test_rate_limits_and_disabled_auth(app: FastAPI, snapshot: Path, tmp_path: Path) -> None:
    app.state.sessions.login_limiter.limit = 1
    async with client(app) as http:
        assert (await login(http)).status_code == 200
        assert (await login(http)).status_code == 429
    disabled = create_app(Settings(snapshot, tmp_path / "web"))
    async with client(disabled) as http:
        assert (await query(http)).status_code == 503


@pytest.mark.anyio
async def test_concurrent_read_limit_is_recoverable(app: FastAPI) -> None:
    async with client(app) as http:
        await login(http)
        for _ in range(8):
            assert app.state.read_slots.acquire(blocking=False)
        try:
            busy = await query(http)
            assert busy.status_code == 429 and busy.headers["retry-after"] == "1"
        finally:
            for _ in range(8):
                app.state.read_slots.release()
        assert (await query(http)).status_code == 200


@pytest.mark.anyio
async def test_cross_project_reference_redacts_rationale_and_preview(
    snapshot: Path, workbook: Path, tmp_path: Path, auth_settings: AuthSettings
) -> None:
    wb = load_workbook(workbook)
    wb["Documents"].cell(2, 9).value = (
        "Final revision: release window is Tuesday 10:00, replacing Friday 18:00; "
        "reason: see D010 and P002."
    )
    wb.save(workbook)
    wb.close()
    import_workbook(workbook, snapshot)
    app = create_app(Settings(snapshot, tmp_path / "web", auth_settings))
    async with client(app) as http:
        await login(http)
        result = await query(http)
        assert result.json()["status"] == "partial"
        assert result.json()["business_reason"] is None
        assert "D010" not in result.text and "P002" not in result.text
        preview = await http.get(ROOT + "/sources/D003", params=params())
        assert preview.json()["excerpt"] is None
        history = await http.get(ROOT + "/history", params={**params(), "topic": "release window"})
        assert history.json()["versions"][-1]["business_reason"] is None
