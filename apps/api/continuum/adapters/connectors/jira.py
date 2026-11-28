"""Atlassian Jira Cloud 3LO authorization, pinned to an explicitly configured test site."""

import json
import re
import ssl
from dataclasses import dataclass, field
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener
from uuid import UUID

import certifi

from continuum.adapters.local_model import NoRedirect
from continuum.application.live_connectors import ConnectorError, Grant

SCOPES = frozenset({"read:jira-user", "read:jira-work"})
CALLBACK = "/api/v1/connectors/jira/callback"


@dataclass(frozen=True)
class JiraSettings:
    client_id: str
    client_secret: str = field(repr=False)
    redirect_uri: str
    site_url: str

    def validate(self, origins: frozenset[str]) -> None:
        parsed = urlsplit(self.redirect_uri)
        if (
            not self.client_id
            or not self.client_secret
            or parsed.path != CALLBACK
            or parsed.query
            or parsed.fragment
            or f"{parsed.scheme}://{parsed.netloc}" not in origins
        ):
            raise ValueError("Invalid Jira OAuth configuration")
        if not valid_site(self.site_url):
            raise ValueError("Jira requires an explicitly configured HTTPS atlassian.net site")


def valid_site(value: str) -> bool:
    try:
        parsed = urlsplit(value)
        return bool(
            parsed.scheme == "https"
            and parsed.hostname
            and re.fullmatch(r"[a-z0-9][a-z0-9-]*\.atlassian\.net", parsed.hostname)
            and parsed.netloc == parsed.hostname
            and parsed.path in {"", "/"}
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        return False


class JiraConnector:
    def __init__(self, settings: JiraSettings):
        self.settings = settings

    def authorization_url(self, state: str, challenge: str) -> str:
        # Atlassian's documented server-side 3LO uses client-secret authentication,
        # rather than PKCE. The shared state and browser-cookie checks still apply.
        return "https://auth.atlassian.com/authorize?" + urlencode(
            {
                "audience": "api.atlassian.com",
                "client_id": self.settings.client_id,
                "scope": " ".join(sorted(SCOPES)),
                "redirect_uri": self.settings.redirect_uri,
                "state": state,
                "response_type": "code",
                "prompt": "consent",
            }
        )

    def exchange(self, code: str, verifier: str) -> Grant:
        stage = "jira_token_exchange"
        try:
            token = self._json(
                Request(
                    "https://auth.atlassian.com/oauth/token",
                    data=json.dumps(
                        {
                            "grant_type": "authorization_code",
                            "client_id": self.settings.client_id,
                            "client_secret": self.settings.client_secret,
                            "code": code,
                            "redirect_uri": self.settings.redirect_uri,
                        }
                    ).encode(),
                    headers={"Content-Type": "application/json", "Accept": "application/json"},
                )
            )
            if not isinstance(token, dict):
                raise ConnectorError("jira_invalid_token_response")
            access, expiry, scope = (
                token.get("access_token"),
                token.get("expires_in"),
                token.get("scope"),
            )
            if not isinstance(scope, str) or set(scope.split()) != SCOPES:
                raise ConnectorError("jira_unexpected_scopes")
            if (
                not isinstance(access, str)
                or not access
                or len(access) > 8192
                or not isinstance(expiry, int)
                or isinstance(expiry, bool)
                or expiry <= 0
                or str(token.get("token_type", "Bearer")).lower() != "bearer"
            ):
                raise ConnectorError("jira_invalid_token_response")
            headers = {"Authorization": f"Bearer {access}", "Accept": "application/json"}
            stage = "jira_accessible_resources"
            resources = self._json(
                Request(
                    "https://api.atlassian.com/oauth/token/accessible-resources",
                    headers=headers,
                )
            )
            if not isinstance(resources, list):
                raise ConnectorError("jira_invalid_resources_response")
            matching: list[tuple[str, str]] = []
            for resource in resources:
                if not isinstance(resource, dict):
                    continue
                url, scopes = resource.get("url"), resource.get("scopes")
                if not isinstance(url, str) or not valid_site(url):
                    continue
                if url.rstrip("/") != self.settings.site_url.rstrip("/"):
                    continue
                if (
                    not isinstance(scopes, list)
                    or not all(isinstance(s, str) for s in scopes)
                    or set(scopes) != SCOPES
                ):
                    continue
                cloud_id, name = resource.get("id"), resource.get("name")
                if (
                    not isinstance(cloud_id, str)
                    or not isinstance(name, str)
                    or not 1 <= len(name) <= 200
                    or not name.isprintable()
                ):
                    raise ConnectorError("jira_invalid_site_resource")
                try:
                    normalized = str(UUID(cloud_id))
                except ValueError:
                    raise ConnectorError("jira_invalid_cloud_id") from None
                if normalized != cloud_id.lower():
                    raise ConnectorError("jira_invalid_cloud_id")
                matching.append((normalized, name))
            if len(matching) != 1:
                raise ConnectorError("jira_configured_site_not_uniquely_authorized")
            cloud_id, site = matching[0]
            stage = "jira_myself"
            identity = self._json(
                Request(
                    f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/3/myself",
                    headers=headers,
                )
            )
            if not isinstance(identity, dict) or identity.get("active") is not True:
                raise ConnectorError("jira_inactive_or_invalid_account")
            name, account = identity.get("displayName"), identity.get("accountId")
            if (
                not isinstance(name, str)
                or not 1 <= len(name) <= 120
                or not name.isprintable()
                or not isinstance(account, str)
                or not 1 <= len(account) <= 128
                or account == "unknown"
            ):
                raise ConnectorError("jira_invalid_account_identity")
            return Grant(access, expiry, f"{name} · {site}", resource_id=cloud_id)
        except HTTPError as exc:
            known = {
                "invalid_grant",
                "invalid_client",
                "invalid_request",
                "unauthorized_client",
                "invalid_scope",
                "access_denied",
                "temporarily_unavailable",
            }
            detail = ""
            try:
                with exc:
                    body = json.loads(exc.read(16384))
                error = body.get("error") if isinstance(body, dict) else None
                if isinstance(error, str) and error in known:
                    detail = f"_{error}"
            except (OSError, ValueError, TypeError):
                pass
            raise ConnectorError(f"{stage}_http_{exc.code}{detail}") from None
        except (OSError, ValueError, TypeError):
            raise ConnectorError(f"{stage}_transport_or_response_failure") from None

    def _json(self, request: Request) -> object:
        context = ssl.create_default_context(cafile=certifi.where())
        with build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect()).open(
            request, timeout=10
        ) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            raise ConnectorError("jira_response_too_large")
        data: object = json.loads(raw)
        return data
