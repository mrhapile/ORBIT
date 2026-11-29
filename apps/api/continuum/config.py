"""Runtime configuration with explicit paths."""

import json
import os
from dataclasses import dataclass
from pathlib import Path

from continuum.adapters.connectors.gmail import GmailSettings
from continuum.adapters.connectors.jira import JiraSettings
from continuum.adapters.connectors.slack import SlackSettings
from continuum.domain.identity import AuthSettings, DemoAccount, Principal


@dataclass(frozen=True)
class Settings:
    snapshot: Path
    web_dist: Path
    auth: AuthSettings | None = None
    gmail: GmailSettings | None = None
    slack: SlackSettings | None = None
    jira: JiraSettings | None = None
    operations_db: Path | None = None
    operations_secret: bytes = b""
    operations_origins: frozenset[str] = frozenset()
    operations_secure_cookie: bool = True

    @property
    def connector_origins(self) -> frozenset[str]:
        legacy_origins = self.auth.origins if self.auth else frozenset()
        return legacy_origins | (self.operations_origins if self.operations_db else frozenset())

    @classmethod
    def from_env(cls) -> "Settings":
        auth = _auth_from_env()
        operations = _operations_from_env(auth)
        origins = (auth.origins if auth else frozenset()) | operations[2]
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
            if not all(gmail):
                raise ValueError("Incomplete Gmail OAuth configuration")
            config = GmailSettings(*gmail)
            config.validate(origins)
        slack = tuple(
            os.environ.get(key, "").strip()
            for key in (
                "CONTINUUM_SLACK_CLIENT_ID",
                "CONTINUUM_SLACK_REDIRECT_URI",
            )
        )
        slack_config = None
        if any(slack):
            if not all(slack):
                raise ValueError("Incomplete Slack OAuth configuration")
            slack_config = SlackSettings(*slack)
            slack_config.validate(origins)
        jira = tuple(
            os.environ.get(key, "").strip()
            for key in (
                "CONTINUUM_JIRA_CLIENT_ID",
                "CONTINUUM_JIRA_CLIENT_SECRET",
                "CONTINUUM_JIRA_REDIRECT_URI",
                "CONTINUUM_JIRA_SITE_URL",
            )
        )
        jira_config = None
        if any(jira):
            if not all(jira):
                raise ValueError("Incomplete Jira OAuth configuration")
            jira_config = JiraSettings(*jira)
            jira_config.validate(origins)
        return cls(
            snapshot=Path(os.environ.get("CONTINUUM_SNAPSHOT", "data/snapshots/continuum.sqlite")),
            web_dist=Path(os.environ.get("CONTINUUM_WEB_DIST", "apps/web/dist")),
            auth=auth,
            gmail=config,
            slack=slack_config,
            jira=jira_config,
            operations_db=operations[0],
            operations_secret=operations[1],
            operations_origins=operations[2],
            operations_secure_cookie=operations[3],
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


def _operations_from_env(
    auth: AuthSettings | None,
) -> tuple[Path | None, bytes, frozenset[str], bool]:
    from urllib.parse import urlsplit

    path = os.environ.get("ORBIT_OPERATIONS_DB")
    if not path:
        return None, b"", frozenset(), True
    try:
        secret = bytes.fromhex(os.environ.get("ORBIT_SESSION_SECRET", ""))
        secure_value = os.environ.get("ORBIT_SECURE_COOKIE", "1")
        if len(secret) < 32 or secure_value not in {"0", "1"}:
            raise ValueError()
        secure = secure_value == "1"
        origins = frozenset(
            filter(
                None,
                (
                    v.strip()
                    for v in os.environ.get(
                        "ORBIT_ALLOWED_ORIGINS", ",".join(sorted(auth.origins)) if auth else ""
                    ).split(",")
                ),
            )
        )
        if not origins:
            raise ValueError()
        for origin in origins:
            parsed = urlsplit(origin)
            _ = parsed.port
            if (
                not parsed.hostname
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.username
                or parsed.password
                or parsed.scheme not in {"http", "https"}
                or (secure and parsed.scheme != "https")
                or (not secure and parsed.hostname not in {"localhost", "127.0.0.1", "::1"})
            ):
                raise ValueError()
        return Path(path), secret, origins, secure
    except ValueError:
        raise ValueError("Invalid operational authentication configuration") from None
