"""Google authorization code adapter (read-only, bounded, no mailbox sync)."""

import json
import ssl
from dataclasses import dataclass, field
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener

import certifi

from continuum.adapters.local_model import NoRedirect
from continuum.application.live_connectors import ConnectorError, Grant

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
CALLBACK = "/api/v1/connectors/gmail/callback"


@dataclass(frozen=True)
class GmailSettings:
    client_id: str
    client_secret: str = field(repr=False)
    redirect_uri: str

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
            raise ValueError("Invalid Gmail OAuth configuration")


class GmailConnector:
    def __init__(self, settings: GmailSettings):
        self.settings = settings

    def authorization_url(self, state: str, challenge: str) -> str:
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(
            {
                "client_id": self.settings.client_id,
                "redirect_uri": self.settings.redirect_uri,
                "response_type": "code",
                "scope": SCOPE,
                "access_type": "online",
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "prompt": "select_account",
            }
        )

    def exchange(self, code: str, verifier: str) -> Grant:
        stage = "token_exchange"
        try:
            token = self._json(
                Request(
                    "https://oauth2.googleapis.com/token",
                    data=urlencode(
                        {
                            "code": code,
                            "client_id": self.settings.client_id,
                            "client_secret": self.settings.client_secret,
                            "redirect_uri": self.settings.redirect_uri,
                            "grant_type": "authorization_code",
                            "code_verifier": verifier,
                        }
                    ).encode(),
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
            )
            access, expiry, scope = (
                token.get("access_token"),
                token.get("expires_in"),
                token.get("scope"),
            )
            if not isinstance(scope, str) or SCOPE not in scope.split():
                raise ConnectorError("gmail_readonly_scope_missing")
            if set(scope.split()) != {SCOPE}:
                raise ConnectorError("unexpected_oauth_scopes")
            if (
                not isinstance(access, str)
                or not access
                or len(access) > 8192
                or not isinstance(expiry, int)
                or isinstance(expiry, bool)
                or expiry <= 0
                or str(token.get("token_type", "")).lower() != "bearer"
            ):
                raise ConnectorError("invalid_google_token_response")
            stage = "gmail_profile"
            profile = self._json(
                Request(
                    "https://gmail.googleapis.com/gmail/v1/users/me/profile",
                    headers={"Authorization": f"Bearer {access}"},
                )
            )
            account = profile.get("emailAddress")
            if not isinstance(account, str) or not 3 <= len(account) <= 320 or "@" not in account:
                raise ConnectorError("invalid_gmail_profile_response")
            return Grant(access, expiry, account)
        except HTTPError as exc:
            # Never log the response, request URL, body, or exception string.
            # Google error identifiers are recognized only from this strict allowlist.
            known = {
                "invalid_grant",
                "invalid_client",
                "unauthorized_client",
                "invalid_scope",
                "access_denied",
                "invalid_request",
                "temporarily_unavailable",
            }
            detail = ""
            try:
                with exc:
                    body = json.loads(exc.read(16384))
                error = body.get("error") if isinstance(body, dict) else None
                if stage == "token_exchange":
                    if isinstance(error, str) and error in known:
                        detail = f"_{error}"
                elif isinstance(error, dict):
                    # Prefer the more precise ErrorInfo reason over legacy reason codes.
                    approved_reasons = {
                        "SERVICE_DISABLED",
                        "ACCESS_TOKEN_SCOPE_INSUFFICIENT",
                        "API_DISABLED",
                        "CONSUMER_INVALID",
                        "PERMISSION_DENIED",
                        "RATE_LIMIT_EXCEEDED",
                        "accessNotConfigured",
                        "insufficientPermissions",
                        "domainPolicy",
                        "dailyLimitExceeded",
                        "rateLimitExceeded",
                        "userRateLimitExceeded",
                        "forbidden",
                        "authError",
                        "failedPrecondition",
                    }
                    for field in ("details", "errors"):
                        entries = error.get(field)
                        if not isinstance(entries, list):
                            continue
                        for entry in entries:
                            reason = entry.get("reason") if isinstance(entry, dict) else None
                            if isinstance(reason, str) and reason in approved_reasons:
                                detail = f"_{reason}"
                                break
                        if detail:
                            break
            except (OSError, ValueError, TypeError):
                pass
            raise ConnectorError(f"{stage}_http_{exc.code}{detail}") from None
        except (OSError, ValueError, TypeError):
            raise ConnectorError(f"{stage}_transport_or_response_failure") from None

    def _json(self, request: Request) -> dict[str, object]:
        context = ssl.create_default_context(cafile=certifi.where())
        with build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect()).open(
            request, timeout=10
        ) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            raise ConnectorError("google_response_too_large")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ConnectorError("google_response_not_object")
        return dict(data)
