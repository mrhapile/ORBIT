"""Server-owned demo identities and validated credential configuration."""

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from continuum.domain.records import VIEWER_ROLES

PASSWORD_ITERATIONS = 600_000
USERNAME_PATTERN = re.compile(r"[a-z][a-z0-9_-]{0,31}")


def password_digest(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS)


@dataclass(frozen=True)
class Principal:
    username: str
    role: str


@dataclass(frozen=True)
class DemoAccount:
    principal: Principal
    salt: bytes = field(repr=False)
    digest: bytes = field(repr=False)

    @classmethod
    def create(cls, username: str, role: str, password: str) -> "DemoAccount":
        salt = secrets.token_bytes(16)
        return cls(Principal(username, role), salt, password_digest(password, salt))

    def verify(self, password: str) -> bool:
        return hmac.compare_digest(self.digest, password_digest(password, self.salt))


@dataclass(frozen=True)
class AuthSettings:
    secret: bytes = field(repr=False)
    accounts: tuple[DemoAccount, ...]
    origins: frozenset[str]
    secure_cookie: bool = True
    ttl_seconds: int = 3600

    def __post_init__(self) -> None:
        if len(self.secret) < 32 or not 60 <= self.ttl_seconds <= 86400:
            raise ValueError("Invalid session configuration")
        usernames = set()
        for account in self.accounts:
            principal = account.principal
            if (
                not USERNAME_PATTERN.fullmatch(principal.username)
                or principal.username in usernames
                or principal.role not in VIEWER_ROLES
                or len(account.salt) != 16
                or len(account.digest) != 32
            ):
                raise ValueError("Invalid demo account configuration")
            usernames.add(principal.username)
        if not usernames or not self.origins:
            raise ValueError("Authentication requires accounts and allowed origins")
        for origin in self.origins:
            parsed = urlsplit(origin)
            # Accessing port also validates its numeric range.
            _ = parsed.port
            if (
                not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.scheme not in {"http", "https"}
                or (self.secure_cookie and parsed.scheme != "https")
                or (
                    not self.secure_cookie
                    and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
                )
            ):
                raise ValueError("Invalid authentication origin")
