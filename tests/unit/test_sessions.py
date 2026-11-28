from dataclasses import replace

import pytest

from continuum.application.sessions import (
    InvalidCredentials,
    RateLimited,
    SessionService,
    SlidingLimiter,
)
from continuum.config import Settings
from continuum.domain.identity import AuthSettings


def test_credentials_roles_expiry_and_revocation(auth_settings: AuthSettings) -> None:
    now = 1000.0
    service = SessionService(auth_settings, clock=lambda: now)
    first = service.sign_in("staff", "fixture-password", "local")
    assert service.authenticate(first.token) == first.principal
    assert first.principal.role == "Staff"
    assert service.authenticate(first.token + "x") is None
    second = service.sign_in("manager", "fixture-password", "local", first.token)
    assert second.principal.role == "Manager"
    assert service.authenticate(first.token) is None
    now = float(second.expires_at - 1)
    assert service.authenticate(second.token) == second.principal
    now += 1
    assert service.authenticate(second.token) is None
    third = service.sign_in("external", "fixture-password", "local")
    service.revoke(third.token)
    assert service.authenticate(third.token) is None


def test_invalid_credentials_and_restart(auth_settings: AuthSettings) -> None:
    service = SessionService(auth_settings)
    for username in ("staff", "unknown"):
        with pytest.raises(InvalidCredentials):
            service.sign_in(username, "incorrect", "local")
    session = service.sign_in("staff", "fixture-password", "local")
    assert SessionService(auth_settings).authenticate(session.token) is None


def test_rate_limit_releases_old_entries() -> None:
    now = 0.0
    limiter = SlidingLimiter(2, 10, clock=lambda: now)
    limiter.check("a")
    limiter.check("a")
    with pytest.raises(RateLimited):
        limiter.check("a")
    limiter.check("b")
    now = 11.0
    limiter.check("a")
    assert set(limiter.events) == {"a"}


def test_required_auth_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTINUUM_REQUIRE_AUTH", "1")
    for name in ("SESSION_SECRET", "DEMO_ACCOUNTS", "ALLOWED_ORIGINS"):
        monkeypatch.delenv(f"CONTINUUM_{name}", raising=False)
    with pytest.raises(ValueError, match="authentication configuration"):
        Settings.from_env()


def test_settings_reject_invalid_cookie_origin(auth_settings: AuthSettings) -> None:
    with pytest.raises(ValueError, match="session configuration"):
        replace(auth_settings, secret=b"short")
    with pytest.raises(ValueError, match="authentication origin"):
        replace(auth_settings, origins=frozenset({"http://example.test"}))
    with pytest.raises(ValueError, match="authentication origin"):
        replace(auth_settings, secure_cookie=True)
    assert replace(auth_settings, secure_cookie=True, origins=frozenset({"https://example.test"}))
