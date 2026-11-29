"""Session-owned OAuth connections and bounded, transient evidence reads."""

import base64
import hashlib
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from continuum.application.operations.connector_ports import OperationalBatch, OperationalReader

from continuum.application.connected_evidence import ConnectedBatch, ConnectedSearch, search_batch
from continuum.application.sessions import RateLimited, SlidingLimiter


class ConnectorError(Exception):
    """A safe, non-provider-specific connection failure."""

    def __init__(self, reason: str = "connection_failed"):
        # Only internal, fixed diagnostic codes may be supplied here.
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Grant:
    access_token: str = field(repr=False)
    expires_in: int
    account: str
    resource_id: str | None = field(default=None, repr=False)


class LiveConnector(Protocol):
    def authorization_url(self, state: str, challenge: str) -> str: ...
    def exchange(self, code: str, verifier: str) -> Grant: ...


class RecordReader(Protocol):
    def read(
        self, grant: Grant, selection: str, check_active: Callable[[], None]
    ) -> ConnectedBatch: ...


@dataclass(frozen=True)
class Pending:
    session: str = field(repr=False)
    provider: str
    state: str = field(repr=False)
    verifier: str = field(repr=False)
    expires: float


@dataclass(frozen=True)
class Connection:
    grant: Grant
    expires: float


class ConnectorService:
    def __init__(
        self,
        providers: dict[str, LiveConnector],
        clock: Callable[[], float] = time.time,
        readers: dict[str, RecordReader] | None = None,
    ):
        self.providers = providers
        self.clock = clock
        self.lock = threading.Lock()
        self.pending: dict[str, Pending] = {}
        self.inflight: dict[tuple[str, str], str] = {}
        self.connections: dict[tuple[str, str], Connection] = {}
        self.slots = threading.BoundedSemaphore(4)
        self.readers = readers or {}
        self.read_slots = threading.BoundedSemaphore(2)
        self.reading: set[tuple[str, str]] = set()
        self.read_limit = SlidingLimiter(6, 60)

    def _prune(self) -> None:
        now = self.clock()
        self.pending = {key: value for key, value in self.pending.items() if value.expires > now}
        self.connections = {
            key: value for key, value in self.connections.items() if value.expires > now
        }

    def start(self, session: str, provider: str) -> tuple[str, str]:
        adapter = self.providers.get(provider)
        if adapter is None:
            raise ConnectorError()
        browser = secrets.token_urlsafe(32)
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode()
        with self.lock:
            self._prune()
            if len(self.pending) >= 512:
                raise ConnectorError()
            # One pending authorization per session/provider; a new attempt supersedes an old one.
            self.pending = {
                key: value
                for key, value in self.pending.items()
                if (value.session, value.provider) != (session, provider)
            }
            self.pending[browser] = Pending(session, provider, state, verifier, self.clock() + 300)
            self.inflight.pop((session, provider), None)
        return adapter.authorization_url(state, challenge.rstrip("=")), browser

    def complete(
        self,
        provider: str,
        browser: str,
        state: str,
        code: str,
        active: Callable[[str], bool],
    ) -> None:
        with self.lock:
            self._prune()
            pending = self.pending.get(browser)
            if (
                pending is None
                or pending.provider != provider
                or not state.isascii()
                or not secrets.compare_digest(pending.state, state)
            ):
                raise ConnectorError("invalid_or_expired_transaction")
            if not code or not active(pending.session):
                self.pending.pop(browser, None)
                raise ConnectorError("authorization_denied" if not code else "session_expired")
            # Consume before exchanging, never permit callback replay.
            self.pending.pop(browser)
            key = (pending.session, provider)
            self.inflight[key] = browser
        if not self.slots.acquire(blocking=False):
            with self.lock:
                if self.inflight.get(key) == browser:
                    self.inflight.pop(key)
            raise ConnectorError("exchange_busy")
        try:
            grant = self.providers[provider].exchange(code, pending.verifier)
            with self.lock:
                self._prune()
                if (
                    self.inflight.get(key) != browser
                    or not active(pending.session)
                    or (key not in self.connections and len(self.connections) >= 512)
                ):
                    raise ConnectorError("connection_superseded_or_session_expired")
                self.connections[(pending.session, provider)] = Connection(
                    grant, self.clock() + min(grant.expires_in, 3600)
                )
        finally:
            with self.lock:
                if self.inflight.get(key) == browser:
                    self.inflight.pop(key)
            self.slots.release()

    def matches_pending(self, provider: str, browser: str, state: str) -> bool:
        if len(browser) != 43 or len(state) != 43 or not state.isascii():
            return False
        with self.lock:
            self._prune()
            pending = self.pending.get(browser)
            return (
                pending is not None
                and pending.provider == provider
                and secrets.compare_digest(pending.state, state)
            )

    def account(self, session: str, provider: str) -> str | None:
        with self.lock:
            self._prune()
            connection = self.connections.get((session, provider))
            return connection.grant.account if connection else None

    def search_records(
        self,
        session: str,
        provider: str,
        selection: str,
        query: str,
        as_of: datetime,
        active: Callable[[str], bool],
    ) -> ConnectedSearch:
        key = (session, provider)
        reader = self.readers.get(provider)
        if reader is None:
            raise ConnectorError("sync_unavailable")
        with self.lock:
            self._prune()
            connection = self.connections.get(key)
            if connection is None or not active(session):
                raise ConnectorError("connection_required")
            try:
                self.read_limit.check(session)
            except RateLimited:
                raise ConnectorError("sync_busy") from None
            if key in self.reading or not self.read_slots.acquire(blocking=False):
                raise ConnectorError("sync_busy")
            self.reading.add(key)

        def check_active() -> None:
            with self.lock:
                self._prune()
                if self.connections.get(key) is not connection or not active(session):
                    raise ConnectorError("connection_changed")

        try:
            check_active()
            batch = reader.read(connection.grant, selection, check_active)
            hits = search_batch(batch, query, as_of)
            check_active()
            return ConnectedSearch(batch.scanned, batch.skipped, batch.limited, hits)
        except ConnectorError as exc:
            if exc.reason == "provider_authorization_expired":
                with self.lock:
                    if self.connections.get(key) is connection:
                        self.connections.pop(key)
            raise
        finally:
            with self.lock:
                self.reading.discard(key)
            self.read_slots.release()

    def read_operational(
        self,
        session: str,
        provider: str,
        selection: str,
        reader: "OperationalReader",
        active: Callable[[str], bool],
    ) -> "OperationalBatch":
        key = (session, provider)
        with self.lock:
            self._prune()
            connection = self.connections.get(key)
            if connection is None or not active(session):
                raise ConnectorError("connection_required")
            try:
                self.read_limit.check(session)
            except RateLimited:
                raise ConnectorError("sync_busy") from None
            if key in self.reading or not self.read_slots.acquire(blocking=False):
                raise ConnectorError("sync_busy")
            self.reading.add(key)

        def check_active() -> None:
            with self.lock:
                self._prune()
                if self.connections.get(key) is not connection or not active(session):
                    raise ConnectorError("connection_changed")

        try:
            result = reader.read(connection.grant, selection, check_active)
            check_active()
            return result
        except ConnectorError as exc:
            if exc.reason == "provider_authorization_expired":
                with self.lock:
                    self.connections.pop(key, None)
            raise
        finally:
            with self.lock:
                self.reading.discard(key)
            self.read_slots.release()

    def disconnect(self, session: str, provider: str | None = None) -> None:
        with self.lock:
            self.pending = {
                key: value
                for key, value in self.pending.items()
                if not (
                    value.session == session and (provider is None or value.provider == provider)
                )
            }
            self.connections = {
                key: value
                for key, value in self.connections.items()
                if not (key[0] == session and (provider is None or key[1] == provider))
            }
            self.inflight = {
                key: value
                for key, value in self.inflight.items()
                if not (key[0] == session and (provider is None or key[1] == provider))
            }
