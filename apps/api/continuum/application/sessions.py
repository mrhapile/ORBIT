"""Bounded, revocable, signed sessions for a single-process demo deployment."""

import hmac
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from continuum.domain.identity import AuthSettings, Principal, password_digest


class InvalidCredentials(Exception):
    """Authentication could not be established."""


class RateLimited(Exception):
    """A bounded authentication or query limit was reached."""


@dataclass(frozen=True)
class Session:
    token: str = field(repr=False)
    principal: Principal
    expires_at: int


class SlidingLimiter:
    def __init__(
        self, limit: int, window_seconds: int, clock: Callable[[], float] = time.monotonic
    ):
        self.limit = limit
        self.window = window_seconds
        self.clock = clock
        self.events: dict[str, deque[float]] = {}
        self.lock = threading.Lock()

    def check(self, key: str) -> None:
        now = self.clock()
        with self.lock:
            for name, events in list(self.events.items()):
                while events and events[0] <= now - self.window:
                    events.popleft()
                if not events:
                    del self.events[name]
            if key not in self.events and len(self.events) >= 2048:
                raise RateLimited()
            events = self.events.setdefault(key, deque())
            if len(events) >= self.limit:
                raise RateLimited()
            events.append(now)


class SessionService:
    def __init__(self, settings: AuthSettings, clock: Callable[[], float] = time.time):
        self.settings = settings
        self.clock = clock
        self.accounts = {account.principal.username: account for account in settings.accounts}
        self.sessions: dict[str, Session] = {}
        self.lock = threading.Lock()
        self.login_limiter = SlidingLimiter(10, 60)
        self.global_login_limiter = SlidingLimiter(120, 60)
        self.request_limiter = SlidingLimiter(120, 60)
        self._password_slots = threading.BoundedSemaphore(4)
        self._dummy_salt = secrets.token_bytes(16)

    def sign_in(
        self, username: str, password: str, remote: str, prior_token: str | None = None
    ) -> Session:
        self.login_limiter.check(remote)
        self.global_login_limiter.check("all")
        if not self._password_slots.acquire(blocking=False):
            raise RateLimited()
        try:
            try:
                password.encode("utf-8")
            except UnicodeError:
                raise InvalidCredentials() from None
            account = self.accounts.get(username)
            if account is None:
                # Unknown usernames take the same expensive verification path.
                password_digest(password, self._dummy_salt)
                raise InvalidCredentials()
            if not account.verify(password):
                raise InvalidCredentials()
        finally:
            self._password_slots.release()
        with self.lock:
            self._prune()
            previous = self._verified_id(prior_token)
            if previous is not None:
                self.sessions.pop(previous, None)
            if len(self.sessions) >= 512:
                raise RateLimited()
            identifier = secrets.token_urlsafe(32)
            token = f"{identifier}.{self._signature(identifier)}"
            session = Session(
                token, account.principal, int(self.clock()) + self.settings.ttl_seconds
            )
            self.sessions[identifier] = session
            return session

    def authenticate(self, token: str | None) -> Principal | None:
        identifier = self._verified_id(token)
        if identifier is None:
            return None
        with self.lock:
            self._prune()
            session = self.sessions.get(identifier)
            return session.principal if session else None

    def revoke(self, token: str | None) -> None:
        identifier = self._verified_id(token)
        if identifier is not None:
            with self.lock:
                self.sessions.pop(identifier, None)

    def check_request(self, principal: Principal) -> None:
        self.request_limiter.check(principal.username)

    def _signature(self, identifier: str) -> str:
        return hmac.digest(self.settings.secret, identifier.encode("ascii"), "sha256").hex()

    def _verified_id(self, token: str | None) -> str | None:
        if not token or len(token) > 150 or not token.isascii():
            return None
        identifier, separator, signature = token.partition(".")
        if not separator or len(identifier) != 43 or len(signature) != 64:
            return None
        if not hmac.compare_digest(self._signature(identifier), signature):
            return None
        return identifier

    def _prune(self) -> None:
        now = int(self.clock())
        for identifier, session in list(self.sessions.items()):
            if session.expires_at <= now:
                del self.sessions[identifier]
