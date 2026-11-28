from email.message import Message
from io import BytesIO
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from continuum.adapters.connectors.gmail import SCOPE, GmailConnector, GmailSettings
from continuum.application.live_connectors import ConnectorError, ConnectorService, Grant


def test_gmail_read_only_and_scope_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = GmailConnector(GmailSettings("client", "secret", "http://localhost/callback"))
    query = parse_qs(urlsplit(adapter.authorization_url("state", "challenge")).query)
    assert query["scope"] == [SCOPE]
    assert query["access_type"] == ["online"]
    requests: list[Request] = []
    scope = SCOPE

    def fake_json(request: Request) -> dict[str, object]:
        requests.append(request)
        if request.full_url == "https://oauth2.googleapis.com/token":
            assert isinstance(request.data, bytes)
            assert parse_qs(request.data.decode())["code_verifier"] == ["verifier"]
            return {
                "access_token": "fixture",
                "expires_in": 3600,
                "scope": scope,
                "token_type": "Bearer",
            }
        assert request.full_url == "https://gmail.googleapis.com/gmail/v1/users/me/profile"
        assert request.get_header("Authorization") == "Bearer fixture"
        return {"emailAddress": "fixture@example.test"}

    monkeypatch.setattr(adapter, "_json", fake_json)
    assert adapter.exchange("code", "verifier").account == "fixture@example.test"
    assert len(requests) == 2
    scope = SCOPE + " https://mail.google.com/"
    with pytest.raises(ConnectorError):
        adapter.exchange("code", "verifier")
    assert len(requests) == 3


def test_expired_state_and_disconnect_during_exchange() -> None:
    now = 100.0

    class Adapter:
        def authorization_url(self, state: str, challenge: str) -> str:
            return state

        def exchange(self, code: str, verifier: str) -> Grant:
            if code == "disconnect":
                service.disconnect("session", "gmail")
            return Grant("token", 1, "fixture@example.test")

    service = ConnectorService({"gmail": Adapter()}, clock=lambda: now)
    state, browser = service.start("session", "gmail")
    now += 301
    with pytest.raises(ConnectorError):
        service.complete("gmail", browser, state, "code", lambda _: True)
    state, browser = service.start("session", "gmail")
    with pytest.raises(ConnectorError):
        service.complete("gmail", browser, state, "disconnect", lambda _: True)
    assert service.account("session", "gmail") is None
    state, browser = service.start("session", "gmail")
    service.complete("gmail", browser, state, "code", lambda _: True)
    assert service.account("session", "gmail") == "fixture@example.test"
    now += 2
    assert service.account("session", "gmail") is None


def test_google_error_diagnostics_never_include_provider_description(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = GmailConnector(GmailSettings("client", "secret", "http://localhost/callback"))

    def rejected(request: Request) -> dict[str, object]:
        raise HTTPError(
            request.full_url,
            400,
            "private-detail",
            Message(),
            BytesIO(b'{"error":"invalid_grant","error_description":"private-detail"}'),
        )

    monkeypatch.setattr(adapter, "_json", rejected)
    with pytest.raises(ConnectorError, match="^token_exchange_http_400_invalid_grant$") as error:
        adapter.exchange("code", "verifier")
    assert "private-detail" not in str(error.value)


def test_gmail_profile_reports_only_known_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = GmailConnector(GmailSettings("client", "secret", "http://localhost/callback"))

    def rejected(request: Request) -> dict[str, object]:
        if request.full_url == "https://oauth2.googleapis.com/token":
            return {
                "access_token": "fixture",
                "expires_in": 3600,
                "scope": SCOPE,
                "token_type": "Bearer",
            }
        raise HTTPError(
            request.full_url,
            403,
            "private-detail",
            Message(),
            BytesIO(
                b'{"error":{"message":"private-detail","details":[{"reason":"SERVICE_DISABLED"}],'
                b'"errors":[{"reason":"accessNotConfigured"}]}}'
            ),
        )

    monkeypatch.setattr(adapter, "_json", rejected)
    with pytest.raises(ConnectorError, match="^gmail_profile_http_403_SERVICE_DISABLED$") as error:
        adapter.exchange("code", "verifier")
    assert "private-detail" not in str(error.value)
