"""Runtime configuration with explicit paths."""

import json
import os
from dataclasses import dataclass
from pathlib import Path

from continuum.adapters.connectors.gmail import GmailSettings
from continuum.adapters.connectors.slack import SlackSettings
from continuum.domain.identity import AuthSettings, DemoAccount, Principal


@dataclass(frozen=True)
class Settings:
    snapshot: Path
    web_dist: Path
    auth: AuthSettings | None = None
    gmail: GmailSettings | None = None
    slack: SlackSettings | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        auth = _auth_from_env()
        gmail = tuple(
            os.environ.get(key, "").strip()
            for key in (
                "CONTINUUM_GOOGLE_CLIENT_ID",
                "CONTINUUM_GOOGLE_CLIENT_SECRET",
                "CONTINUUM_GOOGLE_REDIRECT_URI",
            )
        )
        config = None
        if any(gmail):
            if not all(gmail) or auth is None:
                raise ValueError("Incomplete Gmail OAuth configuration")
            config = GmailSettings(*gmail)
            config.validate(auth.origins)
        slack = tuple(
            os.environ.get(key, "").strip()
            for key in (
                "CONTINUUM_SLACK_CLIENT_ID",
                "CONTINUUM_SLACK_REDIRECT_URI",
            )
        )
        slack_config = None
        if any(slack):
            if not all(slack) or auth is None:
                raise ValueError("Incomplete Slack OAuth configuration")
            slack_config = SlackSettings(*slack)
            slack_config.validate(auth.origins)
        return cls(
            snapshot=Path(os.environ.get("CONTINUUM_SNAPSHOT", "data/snapshots/continuum.sqlite")),
            web_dist=Path(os.environ.get("CONTINUUM_WEB_DIST", "apps/web/dist")),
            auth=auth,
            gmail=config,
            slack=slack_config,
        )


def _auth_from_env() -> AuthSettings | None:
    secret = os.environ.get("CONTINUUM_SESSION_SECRET")
    raw_accounts = os.environ.get("CONTINUUM_DEMO_ACCOUNTS")
    origins = os.environ.get("CONTINUUM_ALLOWED_ORIGINS")
    required = os.environ.get("CONTINUUM_REQUIRE_AUTH", "0")
    if required not in {"0", "1"}:
        raise ValueError("Invalid authentication requirement configuration")
    if required == "0" and secret is None and raw_accounts is None and origins is None:
        return None
    try:
        if not secret or not raw_accounts or not origins:
            raise ValueError("Authentication configuration incomplete")
        secure = os.environ.get("CONTINUUM_SECURE_COOKIE", "1")
        if secure not in {"0", "1"}:
            raise ValueError("Invalid cookie configuration")
        decoded = json.loads(raw_accounts)
        if not isinstance(decoded, dict):
            raise ValueError("Invalid account configuration")
        accounts = []
        for username, account in decoded.items():
            if not isinstance(username, str) or not isinstance(account, dict):
                raise ValueError("Invalid account configuration")
            if set(account) != {"role", "salt", "digest"}:
                raise ValueError("Invalid account configuration")
            if not all(isinstance(account[field], str) for field in account):
                raise ValueError("Invalid account configuration")
            accounts.append(
                DemoAccount(
                    Principal(username, account["role"]),
                    bytes.fromhex(account["salt"]),
                    bytes.fromhex(account["digest"]),
                )
            )
        return AuthSettings(
            secret=bytes.fromhex(secret),
            accounts=tuple(accounts),
            origins=frozenset(origin.strip() for origin in origins.split(",")),
            secure_cookie=secure == "1",
            ttl_seconds=int(os.environ.get("CONTINUUM_SESSION_TTL", "3600")),
        )
    except (ValueError, TypeError, KeyError):
        # Configuration errors must never echo secrets or account hashes.
        raise ValueError("Invalid or incomplete authentication configuration") from None
