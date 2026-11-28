"""Slack user-scoped OAuth with PKCE; only public channel read access."""

import json
import ssl
from dataclasses import dataclass
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener

import certifi

from continuum.adapters.local_model import NoRedirect
from continuum.application.live_connectors import ConnectorError, Grant

SCOPES = frozenset({"channels:read", "channels:history"})
CALLBACK = "/api/v1/connectors/slack/callback"


@dataclass(frozen=True)
class SlackSettings:
    client_id: str
    redirect_uri: str

    def validate(self, origins: frozenset[str]) -> None:
        parsed = urlsplit(self.redirect_uri)
        if (
            not self.client_id
            or parsed.path != CALLBACK
            or parsed.query
            or parsed.fragment
            or f"{parsed.scheme}://{parsed.netloc}" not in origins
            or (parsed.scheme != "https" and parsed.hostname != "localhost")
        ):
            raise ValueError("Invalid Slack OAuth configuration (HTTPS or localhost PKCE only)")


class SlackConnector:
    def __init__(self, settings: SlackSettings):
        self.settings = settings

    def authorization_url(self, state: str, challenge: str) -> str:
        return "https://slack.com/oauth/v2/authorize?" + urlencode(
            {
                "client_id": self.settings.client_id,
                "redirect_uri": self.settings.redirect_uri,
                "scope": "",
                "user_scope": ",".join(sorted(SCOPES)),
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )

    def exchange(self, code: str, verifier: str) -> Grant:
        stage = "slack_token_exchange"
        try:
            result = self._json(
                Request(
                    "https://slack.com/api/oauth.v2.access",
                    data=urlencode(
                        {
                            "client_id": self.settings.client_id,
                            "code": code,
                            "redirect_uri": self.settings.redirect_uri,
                            "code_verifier": verifier,
                            "grant_type": "authorization_code",
                        }
                    ).encode(),
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
            )
            if result.get("ok") is not True:
                raise self._api_error(result, stage)
            user, team = result.get("authed_user"), result.get("team")
            if (
                not isinstance(user, dict)
                or not isinstance(team, dict)
                or result.get("is_enterprise_install") is True
                or result.get("access_token")
            ):
                raise ConnectorError("slack_expected_workspace_user_grant")
            token, scope, user_id, team_id = (
                user.get("access_token"),
                user.get("scope"),
                user.get("id"),
                team.get("id"),
            )
            expires = user.get("expires_in", 3600)
            if not isinstance(scope, str) or set(scope.split(",")) != SCOPES:
                raise ConnectorError("slack_unexpected_user_scopes")
            if (
                user.get("token_type") != "user"
                or not isinstance(token, str)
                or not token
                or len(token) > 8192
                or not isinstance(expires, int)
                or isinstance(expires, bool)
                or expires <= 0
                or not isinstance(user_id, str)
                or not user_id
                or not isinstance(team_id, str)
                or not team_id
            ):
                raise ConnectorError("slack_invalid_user_grant")
            stage = "slack_auth_test"
            profile = self._json(
                Request(
                    "https://slack.com/api/auth.test",
                    data=b"",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/x-www-form-urlencoded",
                    },
                )
            )
            if profile.get("ok") is not True:
                raise self._api_error(profile, stage)
            if (
                profile.get("user_id") != user_id
                or profile.get("team_id") != team_id
                or profile.get("bot_id")
            ):
                raise ConnectorError("slack_identity_mismatch")
            name, workspace = profile.get("user"), profile.get("team")
            if (
                not isinstance(name, str)
                or not isinstance(workspace, str)
                or not 1 <= len(name) <= 120
                or not 1 <= len(workspace) <= 200
                or not name.isprintable()
                or not workspace.isprintable()
            ):
                raise ConnectorError("slack_invalid_profile")
            # Ignore any refresh token returned; authorization remains session-scoped.
            return Grant(token, min(expires, 3600), f"{name} · {workspace}")
        except HTTPError as exc:
            exc.close()
            raise ConnectorError(f"{stage}_http_{exc.code}") from None
        except (OSError, ValueError, TypeError):
            raise ConnectorError(f"{stage}_transport_or_response_failure") from None

    @staticmethod
    def _api_error(result: dict[str, object], stage: str) -> ConnectorError:
        known = {
            "invalid_code",
            "bad_redirect_uri",
            "invalid_client_id",
            "pkce_not_allowed",
            "invalid_code_verifier",
            "invalid_scope",
            "access_denied",
            "invalid_auth",
            "missing_scope",
            "ratelimited",
            "app_not_admin_approved",
            "token_revoked",
            "invalid_team_for_non_distributed_app",
        }
        value = result.get("error")
        return ConnectorError(
            f"{stage}_{value}" if isinstance(value, str) and value in known else f"{stage}_rejected"
        )

    def _json(self, request: Request) -> dict[str, object]:
        context = ssl.create_default_context(cafile=certifi.where())
        with build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect()).open(
            request, timeout=10
        ) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            raise ConnectorError("slack_response_too_large")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ConnectorError("slack_response_not_object")
        return dict(data)
