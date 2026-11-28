import json
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from continuum.adapters.connectors.jira import CALLBACK, SCOPES, JiraConnector, JiraSettings
from continuum.application.live_connectors import ConnectorError

ORIGIN = "http://localhost:8000"
SITE = "https://test-workspace.atlassian.net"
CLOUD_ID = "35273b54-3f06-40d2-880f-dd28cf8daafa"


def test_jira_read_only_pinned_site_and_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = JiraConnector(JiraSettings("client", "fixture-secret", ORIGIN + CALLBACK, SITE))
    query = parse_qs(urlsplit(adapter.authorization_url("state", "challenge")).query)
    assert set(query["scope"][0].split()) == SCOPES
    assert query["audience"] == ["api.atlassian.com"]
    assert "client_secret" not in query and "offline_access" not in query["scope"][0]
    calls: list[str] = []
    scopes = " ".join(sorted(SCOPES))
    allowed_site = SITE
    duplicate = False
    active = True

    def fake_json(request: Request) -> object:
        calls.append(request.full_url)
        if request.full_url == "https://auth.atlassian.com/oauth/token":
            assert isinstance(request.data, bytes)
            payload = json.loads(request.data)
            assert payload["client_secret"] == "fixture-secret"
            assert payload["redirect_uri"] == ORIGIN + CALLBACK
            return {"access_token": "test-token", "expires_in": 3600, "scope": scopes}
        assert request.get_header("Authorization") == "Bearer test-token"
        if request.full_url == "https://api.atlassian.com/oauth/token/accessible-resources":
            resource = {
                "id": CLOUD_ID,
                "url": allowed_site,
                "name": "Test Jira",
                "scopes": sorted(SCOPES),
            }
            unrelated = {
                "id": "123",
                "url": "https://other-site.atlassian.net",
                "scopes": sorted(SCOPES),
            }
            return [unrelated, resource, resource] if duplicate else [unrelated, resource]
        assert request.full_url == f"https://api.atlassian.com/ex/jira/{CLOUD_ID}/rest/api/3/myself"
        return {"active": active, "displayName": "Example user", "accountId": "fixture-account"}

    monkeypatch.setattr(adapter, "_json", fake_json)
    grant = adapter.exchange("code", "verifier")
    assert grant.account == "Example user · Test Jira" and grant.resource_id == CLOUD_ID
    assert len(calls) == 3
    scopes += " write:jira-work"
    with pytest.raises(ConnectorError, match="jira_unexpected_scopes"):
        adapter.exchange("code", "verifier")
    assert len(calls) == 4
    scopes = " ".join(sorted(SCOPES))
    allowed_site = "https://other-jira.atlassian.net"
    with pytest.raises(ConnectorError, match="jira_configured_site_not_uniquely_authorized"):
        adapter.exchange("code", "verifier")
    assert len(calls) == 6
    allowed_site = SITE
    duplicate = True
    with pytest.raises(ConnectorError, match="jira_configured_site_not_uniquely_authorized"):
        adapter.exchange("code", "verifier")
    duplicate = False
    active = False
    with pytest.raises(ConnectorError, match="jira_inactive_or_invalid_account"):
        adapter.exchange("code", "verifier")


@pytest.mark.parametrize(
    "site",
    [
        "http://test-workspace.atlassian.net",
        "https://test.atlassian.net.evil.test",
        "https://test.atlassian.net/path",
        "https://test.atlassian.net:8443",
        "https://user@test.atlassian.net",
        "https://test.atlassian.net?query=1",
    ],
)
def test_jira_site_configuration_is_exact(site: str) -> None:
    with pytest.raises(ValueError, match="explicitly configured"):
        JiraSettings("client", "secret", ORIGIN + CALLBACK, site).validate(frozenset({ORIGIN}))
    JiraSettings("client", "secret", ORIGIN + CALLBACK, SITE).validate(frozenset({ORIGIN}))
