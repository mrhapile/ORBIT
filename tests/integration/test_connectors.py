from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from continuum.adapters.connectors.gmail import CALLBACK, GmailConnector, GmailSettings
from continuum.application.live_connectors import Grant
from continuum.bootstrap import create_app
from continuum.config import Settings
from continuum.domain.identity import AuthSettings
from continuum.http.connectors import TRANSACTION_COOKIE
from continuum.http.dependencies import SESSION_COOKIE

ORIGIN = "http://127.0.0.1:8000"
ROOT = "/api/v1/connectors/gmail"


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
