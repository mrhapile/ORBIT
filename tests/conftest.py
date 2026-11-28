import pytest

from continuum.domain.identity import AuthSettings, DemoAccount


@pytest.fixture(scope="session")
def auth_settings() -> AuthSettings:
    return AuthSettings(
        secret=b"test-only-session-secret-32bytes!",
        accounts=tuple(
            DemoAccount.create(username, role, "fixture-password")
            for username, role in (
                ("staff", "Staff"),
                ("manager", "Manager"),
                ("external", "External"),
            )
        ),
        origins=frozenset({"http://127.0.0.1:8000"}),
        secure_cookie=False,
    )
