from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from continuum.adapters.connectors.gmail import CALLBACK, GmailConnector, GmailSettings
from continuum.adapters.connectors.gmail_sync import GmailRecordReader
from continuum.adapters.connectors.jira import CALLBACK as JIRA_CALLBACK
from continuum.adapters.connectors.jira import JiraConnector, JiraSettings
from continuum.adapters.connectors.slack import CALLBACK as SLACK_CALLBACK
from continuum.adapters.connectors.slack import SlackConnector, SlackSettings
from continuum.application.connected_evidence import ConnectedBatch, ConnectedRecord
from continuum.application.live_connectors import Grant
from continuum.bootstrap import create_app
from continuum.config import Settings
from continuum.domain.identity import AuthSettings
from continuum.http.connectors import TRANSACTION_COOKIE, Provider, transaction_cookie
from continuum.http.dependencies import SESSION_COOKIE

ORIGIN = "http://127.0.0.1:8000"
ROOT = "/api/v1/connectors/gmail"


@pytest.mark.parametrize(
    ("provider", "adapter", "callback", "origin", "environment"),
    [
        (
            "gmail",
            GmailConnector,
            CALLBACK,
            ORIGIN,
            {
                "GOOGLE_CLIENT_ID": "fixture-client",
                "GOOGLE_CLIENT_SECRET": "fixture-secret",
            },
        ),
        (
            "slack",
            SlackConnector,
            SLACK_CALLBACK,
            "http://localhost:8000",
            {
                "SLACK_CLIENT_ID": "fixture-client",
            },
        ),
        (
            "jira",
            JiraConnector,
            JIRA_CALLBACK,
            ORIGIN,
            {
                "JIRA_CLIENT_ID": "fixture-client",
                "JIRA_CLIENT_SECRET": "fixture-secret",
                "JIRA_SITE_URL": "https://fixture.atlassian.net",
            },
        ),
    ],
)
def test_operational_only_oauth_callback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    provider: Provider,
    adapter: type[GmailConnector] | type[SlackConnector] | type[JiraConnector],
    callback: str,
    origin: str,
    environment: dict[str, str],
) -> None:
    for key in ("SESSION_SECRET", "DEMO_ACCOUNTS", "ALLOWED_ORIGINS"):
        monkeypatch.delenv(f"CONTINUUM_{key}", raising=False)
    for key in ("GOOGLE", "SLACK", "JIRA"):
        for field in ("CLIENT_ID", "CLIENT_SECRET", "REDIRECT_URI", "SITE_URL"):
            monkeypatch.delenv(f"CONTINUUM_{key}_{field}", raising=False)
    monkeypatch.setenv("CONTINUUM_REQUIRE_AUTH", "0")
    monkeypatch.setenv("ORBIT_OPERATIONS_DB", str(tmp_path / "operations.sqlite"))
    monkeypatch.setenv("ORBIT_SESSION_SECRET", "ab" * 32)
    monkeypatch.setenv("ORBIT_ALLOWED_ORIGINS", origin)
    monkeypatch.setenv("ORBIT_SECURE_COOKIE", "0")
    for key, value in environment.items():
        monkeypatch.setenv(f"CONTINUUM_{key}", value)
    label = "GOOGLE" if provider == "gmail" else provider.upper()
    monkeypatch.setenv(f"CONTINUUM_{label}_REDIRECT_URI", origin + callback)
    settings = Settings.from_env()
    assert settings.auth is None

    def exchange(
        _adapter: GmailConnector | SlackConnector | JiraConnector, code: str, verifier: str
    ) -> Grant:
        assert code == "fixture-code"
        assert len(verifier) >= 43
        return Grant("fixture-access-token", 3600, "fixture-account")

    monkeypatch.setattr(adapter, "exchange", exchange)
    app = create_app(settings)
    app.state.operations.provision("owner", "fixture-password-123")
    root = f"/api/v1/operations/connectors/{provider}"
    with TestClient(app, base_url=origin, headers={"Origin": origin}) as client:
        assert client.get(root).status_code == 401
        assert (
            client.post(
                "/api/v1/operations/session",
                json={
                    "username": "owner",
                    "password": "fixture-password-123",
                },
            ).status_code
            == 200
        )
        start = client.post(root + "/start")
        assert start.status_code == 200
        assert transaction_cookie(provider, operational=True) in start.cookies
        assert transaction_cookie(provider) not in start.cookies
        state = parse_qs(urlsplit(start.json()["authorization_url"]).query)["state"][0]
        response = client.get(
            callback, params={"state": state, "code": "fixture-code"}, follow_redirects=False
        )
        assert response.status_code == 303
        assert (
            response.headers["location"] == f"/operations?connector=connected&provider={provider}"
        )
        assert client.get(root).json()["account"] == "fixture-account"
        assert client.get(f"/api/v1/connectors/{provider}").status_code == 503
        assert client.delete(root).status_code == 204
        assert client.get(root).json()["account"] is None


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_gmail_oauth_isolation_and_logout(
    tmp_path: Path, auth_settings: AuthSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(
        Settings(
            tmp_path / "snapshot",
            tmp_path / "web",
            auth_settings,
            GmailSettings("test-client", "test-secret", ORIGIN + CALLBACK),
        )
    )
    calls: list[str] = []

    def exchange(_adapter: GmailConnector, code: str, verifier: str) -> Grant:
        assert len(verifier) >= 43
        calls.append(code)
        return Grant("private-fixture-token", 3600, "fixture@example.test")

    monkeypatch.setattr(GmailConnector, "exchange", exchange)
    transport = httpx.ASGITransport(app=app)
    async with (
        httpx.AsyncClient(
            transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}
        ) as staff,
        httpx.AsyncClient(
            transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}
        ) as other,
    ):
        assert (await staff.get(ROOT)).status_code == 401
        for user, http in (("staff", staff), ("manager", other)):
            assert (
                await http.post(
                    "/api/v1/session",
                    json={
                        "username": user,
                        "password": "fixture-password",
                    },
                )
            ).status_code == 200
        assert (
            await staff.post(ROOT + "/start", headers={"Origin": "https://wrong.test"})
        ).status_code == 403
        start = await staff.post(ROOT + "/start")
        assert start.status_code == 200
        assert "samesite=lax" in start.headers["set-cookie"].lower()
        params = parse_qs(urlsplit(start.json()["authorization_url"]).query)
        assert params["code_challenge_method"] == ["S256"]
        assert "test-secret" not in start.text
        state = params["state"][0]
        cookie = staff.cookies.get(TRANSACTION_COOKIE, path=CALLBACK)
        assert cookie is not None
        # Simulate Google's top-level redirect without sending the Strict session cookie.
        async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as callback:
            assert (
                (await callback.get(CALLBACK, params={"state": state, "code": "fixture"}))
                .headers["location"]
                .startswith("/app?connector=failed")
            )
            assert calls == []
            result = await callback.get(
                CALLBACK,
                params={"state": state, "code": "fixture"},
                headers={"Cookie": f"{TRANSACTION_COOKIE}={cookie}"},
            )
            assert result.headers["location"] == "/app?connector=connected#connectors"
            assert result.headers["cache-control"] == "private, no-store"
            replay = await callback.get(
                CALLBACK,
                params={"state": state, "code": "fixture"},
                headers={"Cookie": f"{TRANSACTION_COOKIE}={cookie}"},
            )
            assert replay.headers["location"].startswith("/app?connector=failed")
        assert calls == ["fixture"]
        status = await staff.get(ROOT)
        assert status.json() == {
            "provider": "gmail",
            "configured": True,
            "account": "fixture@example.test",
            "origin": ORIGIN,
        }
        assert "private-fixture-token" not in status.text
        assert (await other.get(ROOT)).json()["account"] is None
        assert (await staff.delete(ROOT)).status_code == 204
        assert (await staff.get(ROOT)).json()["account"] is None
        second = await staff.post(ROOT + "/start")
        second_state = parse_qs(urlsplit(second.json()["authorization_url"]).query)["state"][0]
        assert (await staff.delete("/api/v1/session")).status_code == 204
        assert staff.cookies.get(SESSION_COOKIE) is None
        late = await staff.get(CALLBACK, params={"state": second_state, "code": "late"})
        assert late.headers["location"].startswith("/app?connector=failed")
        assert calls == ["fixture"]


@pytest.mark.anyio
async def test_disabled_and_external(tmp_path: Path, auth_settings: AuthSettings) -> None:
    app = create_app(Settings(tmp_path / "snapshot", tmp_path / "web", auth_settings))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN}
    ) as client:
        assert (
            await client.post(
                "/api/v1/session", json={"username": "staff", "password": "fixture-password"}
            )
        ).status_code == 200
        assert (await client.get(ROOT)).json()["configured"] is False
        assert (await client.post(ROOT + "/start")).status_code == 503
        assert (
            await client.post(
                "/api/v1/session", json={"username": "external", "password": "fixture-password"}
            )
        ).status_code == 200
        assert (await client.get(ROOT)).status_code == 403
        assert (await client.post(ROOT + "/start")).status_code == 403
        assert (await client.delete(ROOT)).status_code == 403


@pytest.mark.anyio
async def test_parallel_provider_isolation(
    tmp_path: Path, auth_settings: AuthSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    origin = "http://localhost:8000"
    both = replace(auth_settings, origins=frozenset({ORIGIN, origin}))
    app = create_app(
        Settings(
            tmp_path / "snapshot",
            tmp_path / "web",
            both,
            GmailSettings("google-client", "secret", origin + CALLBACK),
            SlackSettings("slack-client", origin + SLACK_CALLBACK),
            JiraSettings(
                "jira-client", "secret", origin + JIRA_CALLBACK, "https://test.atlassian.net"
            ),
        )
    )

    def gmail_exchange(_adapter: GmailConnector, code: str, verifier: str) -> Grant:
        return Grant("google-token", 3600, "fixture@example.test")

    def slack_exchange(_adapter: SlackConnector, code: str, verifier: str) -> Grant:
        return Grant("slack-token", 3600, "fixture · Test workspace")

    def jira_exchange(_adapter: JiraConnector, code: str, verifier: str) -> Grant:
        return Grant("jira-token", 3600, "fixture · Test Jira")

    monkeypatch.setattr(GmailConnector, "exchange", gmail_exchange)
    monkeypatch.setattr(SlackConnector, "exchange", slack_exchange)
    monkeypatch.setattr(JiraConnector, "exchange", jira_exchange)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=origin, headers={"Origin": origin}
    ) as client:
        assert (
            await client.post(
                "/api/v1/session", json={"username": "staff", "password": "fixture-password"}
            )
        ).status_code == 200
        root = "/api/v1/connectors/slack"
        jira_root = "/api/v1/connectors/jira"
        assert (await client.get(root)).json()["origin"] == origin
        assert (await client.post(root + "/start", headers={"Origin": ORIGIN})).status_code == 409
        google_start = await client.post(ROOT + "/start")
        slack_start = await client.post(root + "/start")
        jira_start = await client.post(jira_root + "/start")
        google_state = parse_qs(urlsplit(google_start.json()["authorization_url"]).query)["state"][
            0
        ]
        slack_state = parse_qs(urlsplit(slack_start.json()["authorization_url"]).query)["state"][0]
        jira_state = parse_qs(urlsplit(jira_start.json()["authorization_url"]).query)["state"][0]
        assert client.cookies.get(transaction_cookie("jira"), path=JIRA_CALLBACK)
        assert client.cookies.get(transaction_cookie("slack"), path=SLACK_CALLBACK)
        assert client.cookies.get(transaction_cookie("gmail"), path=CALLBACK)
        assert (
            await client.get(SLACK_CALLBACK, params={"state": slack_state, "code": "fixture"})
        ).headers["location"] == "/app?connector=connected&provider=slack#connectors"
        assert (
            await client.get(CALLBACK, params={"state": google_state, "code": "fixture"})
        ).headers["location"] == "/app?connector=connected#connectors"
        assert (await client.get(ROOT)).json()["account"] == "fixture@example.test"
        assert (await client.get(root)).json()["account"] == "fixture · Test workspace"
        assert (
            await client.get(JIRA_CALLBACK, params={"state": jira_state, "code": "fixture"})
        ).headers["location"] == "/app?connector=connected&provider=jira#connectors"
        assert (await client.get(jira_root)).json()["account"] == "fixture · Test Jira"
        assert (await client.delete(root)).status_code == 204
        assert (await client.get(root)).json()["account"] is None
        assert (await client.get(ROOT)).json()["account"] == "fixture@example.test"
        assert (await client.get(jira_root)).json()["account"] == "fixture · Test Jira"
        assert (await client.delete("/api/v1/session")).status_code == 204
        assert (await client.get(ROOT)).status_code == 401


@pytest.mark.anyio
async def test_gmail_search_is_explicit_session_owned_and_disconnect_safe(
    tmp_path: Path, auth_settings: AuthSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(
        Settings(
            tmp_path / "snapshot",
            tmp_path / "web",
            auth_settings,
            GmailSettings("client", "secret", ORIGIN + CALLBACK),
        )
    )
    calls: list[str] = []

    def exchange(_adapter: GmailConnector, code: str, verifier: str) -> Grant:
        return Grant("test-token", 3600, "fixture@example.test")

    def read(
        _reader: GmailRecordReader, grant: Grant, selection: str, check_active: object
    ) -> ConnectedBatch:
        assert grant.access_token == "test-token"
        calls.append(selection)
        return ConnectedBatch(
            (
                ConnectedRecord(
                    "one", datetime(2025, 1, 1, tzinfo=UTC), "Release", "Release moved to Monday."
                ),
                ConnectedRecord(
                    "future", datetime(2025, 1, 3, tzinfo=UTC), "Release", "Future release."
                ),
            ),
            2,
            0,
            False,
        )

    monkeypatch.setattr(GmailConnector, "exchange", exchange)
    monkeypatch.setattr(GmailRecordReader, "read", read)
    root = ROOT + "/search"
    payload = {
        "label": "Continuum Demo",
        "query": "release",
        "as_of": "2025-01-02T00:00:00Z",
        "confirm_read": True,
    }
    transport = httpx.ASGITransport(app=app)
    async with (
        httpx.AsyncClient(
            transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}
        ) as staff,
        httpx.AsyncClient(
            transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}
        ) as other,
    ):
        assert (await staff.post(root, json=payload)).status_code == 401
        for user, http in (("staff", staff), ("manager", other)):
            assert (
                await http.post(
                    "/api/v1/session", json={"username": user, "password": "fixture-password"}
                )
            ).status_code == 200
        assert (await staff.post(root, json=payload)).status_code == 409
        start = await staff.post(ROOT + "/start")
        state = parse_qs(urlsplit(start.json()["authorization_url"]).query)["state"][0]
        assert (
            (await staff.get(CALLBACK, params={"state": state, "code": "fixture"}))
            .headers["location"]
            .startswith("/app?connector=connected")
        )
        assert (await other.post(root, json=payload)).status_code == 409
        assert (await staff.post(root, json={**payload, "confirm_read": False})).status_code == 422
        assert (
            await staff.post(root, json=payload, headers={"Origin": "https://untrusted.test"})
        ).status_code == 403
        assert calls == []
        result = await staff.post(root, json=payload)
        assert result.status_code == 200 and result.headers["cache-control"] == "private, no-store"
        assert [hit["source_id"] for hit in result.json()["hits"]] == ["one"]
        assert "test-token" not in result.text and "future" not in result.text
        assert calls == ["Continuum Demo"]
        assert (await staff.delete(ROOT)).status_code == 204
        assert (await staff.post(root, json=payload)).status_code == 409
        assert calls == ["Continuum Demo"]
