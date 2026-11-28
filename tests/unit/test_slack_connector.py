from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from continuum.adapters.connectors.slack import CALLBACK, SCOPES, SlackConnector, SlackSettings
from continuum.application.live_connectors import ConnectorError


def test_slack_user_scope_and_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = SlackConnector(SlackSettings("client", "http://localhost:8000" + CALLBACK))
    query = parse_qs(
        urlsplit(adapter.authorization_url("state", "challenge")).query, keep_blank_values=True
    )
    assert query["scope"] == [""]
    assert set(query["user_scope"][0].split(",")) == SCOPES
    assert query["code_challenge_method"] == ["S256"]
    scope = ",".join(sorted(SCOPES))
    user_id = "U1"
    requests: list[Request] = []

    def fake_json(request: Request) -> dict[str, object]:
        requests.append(request)
        if request.full_url == "https://slack.com/api/oauth.v2.access":
            assert isinstance(request.data, bytes)
            fields = parse_qs(request.data.decode())
            assert fields["code_verifier"] == ["verifier"]
            assert "client_secret" not in fields
            return {
                "ok": True,
                "authed_user": {
                    "access_token": "fixture",
                    "scope": scope,
                    "token_type": "user",
                    "id": "U1",
                    "expires_in": 43200,
                },
                "team": {"id": "T1"},
            }
        assert request.full_url == "https://slack.com/api/auth.test"
        assert request.get_header("Authorization") == "Bearer fixture"
        return {"ok": True, "user_id": user_id, "team_id": "T1", "user": "demo", "team": "Example"}

    monkeypatch.setattr(adapter, "_json", fake_json)
    grant = adapter.exchange("code", "verifier")
    assert grant.account == "demo · Example" and grant.expires_in == 3600
    scope += ",chat:write"
    with pytest.raises(ConnectorError, match="slack_unexpected_user_scopes"):
        adapter.exchange("code", "verifier")
    assert len(requests) == 3
    scope = ",".join(sorted(SCOPES))
    user_id = "U2"
    with pytest.raises(ConnectorError, match="slack_identity_mismatch"):
        adapter.exchange("code", "verifier")


def test_slack_redirect_requires_allowed_https_or_localhost() -> None:
    valid = "http://localhost:8000"
    SlackSettings("client", valid + CALLBACK).validate(frozenset({valid}))
    with pytest.raises(ValueError):
        SlackSettings("client", "http://127.0.0.1:8000" + CALLBACK).validate(
            frozenset({"http://127.0.0.1:8000"})
        )
    with pytest.raises(ValueError):
        SlackSettings("client", "https://example.test" + CALLBACK).validate(frozenset({valid}))
