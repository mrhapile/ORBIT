"""Hosted restore and HTTPS auth checks, using only generated synthetic inputs."""

import base64
import hashlib
import json
import stat
from pathlib import Path

import httpx
import pytest
from dotenv import dotenv_values
from tools.prepare_hosted import https_origin, prepare_accounts, prepare_snapshot

from continuum.adapters.connectors.registry import get_connector
from continuum.adapters.persistence.snapshot import publish_snapshot
from continuum.application.ingestion import validate_batch
from continuum.bootstrap import create_app
from continuum.config import Settings
from continuum.hosted_snapshot import MAX_SECRET_BYTES, restore_snapshot
from tests.e2e.server import build_workbook


@pytest.fixture
def hosted_input(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    workbook, snapshot = tmp_path / "fixture.xlsx", tmp_path / "fixture.sqlite"
    build_workbook(workbook)
    publish_snapshot(
        validate_batch(get_connector("excel").read(workbook)),
        snapshot,
        Path("db/migrations/001_initial.sql"),
    )
    output = tmp_path / "private"
    assert prepare_snapshot(workbook, snapshot, output) < MAX_SECRET_BYTES
    secret = output / "continuum-snapshot.b64"
    assert stat.S_IMODE(secret.stat().st_mode) == 0o600
    values = {
        key: value
        for key, value in dotenv_values(output / "snapshot.env").items()
        if value is not None
    }
    return secret, values


def test_restore_is_read_only_verified_and_recreated(
    hosted_input: tuple[Path, dict[str, str]],
) -> None:
    secret, hashes = hosted_input
    with restore_snapshot(
        secret, hashes["CONTINUUM_SNAPSHOT_SHA256"], hashes["CONTINUUM_WORKBOOK_SHA256"]
    ) as snapshot:
        assert stat.S_IMODE(snapshot.stat().st_mode) == 0o400
        assert (
            hashlib.sha256(snapshot.read_bytes()).hexdigest() == hashes["CONTINUUM_SNAPSHOT_SHA256"]
        )
        first = snapshot
    assert not first.exists()
    with restore_snapshot(
        secret, hashes["CONTINUUM_SNAPSHOT_SHA256"], hashes["CONTINUUM_WORKBOOK_SHA256"]
    ) as second:
        assert first != second and second.exists()


@pytest.mark.parametrize(
    "payload", [b"invalid!", b"", b"A" * (MAX_SECRET_BYTES + 1), base64.b64encode(b"wrong bytes")]
)
def test_restore_rejects_invalid_payload(tmp_path: Path, payload: bytes) -> None:
    secret = tmp_path / "secret.b64"
    secret.write_bytes(payload)
    with pytest.raises(ValueError), restore_snapshot(secret, "a" * 64, "b" * 64):
        pytest.fail("Invalid snapshot accepted")


def test_restore_rejects_wrong_manifest(hosted_input: tuple[Path, dict[str, str]]) -> None:
    secret, hashes = hosted_input
    with (
        pytest.raises(ValueError, match="expected workbook"),
        restore_snapshot(secret, hashes["CONTINUUM_SNAPSHOT_SHA256"], "0" * 64),
    ):
        pytest.fail("Unexpected workbook accepted")


@pytest.mark.parametrize(
    "origin",
    [
        "http://demo.onrender.com",
        "https://demo.onrender.com/",
        "https://demo.onrender.com?x=1",
        "https://example.com",
        "https://user@demo.onrender.com",
    ],
)
def test_hosted_origin_validation(origin: str) -> None:
    with pytest.raises(ValueError):
        https_origin(origin)


@pytest.mark.anyio
async def test_restored_hosted_snapshot_secure_cookies_and_restart(
    hosted_input: tuple[Path, dict[str, str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret, hashes = hosted_input
    origin = "https://continuum-test.onrender.com"
    output = tmp_path / "accounts"
    prepare_accounts(origin, output)
    for key, value in dotenv_values(output / ".env.hosted").items():
        if value is not None:
            monkeypatch.setenv(key, value)
    passwords = json.loads((output / "hosted-credentials.json").read_text())
    auth = Settings.from_env().auth
    assert auth is not None and auth.secure_cookie and auth.origins == frozenset({origin})
    query = {
        "question": "What is the approved release window?",
        "project_id": "P001",
        "as_of": "2026-08-12 09:00:00",
    }
    with restore_snapshot(
        secret, hashes["CONTINUUM_SNAPSHOT_SHA256"], hashes["CONTINUUM_WORKBOOK_SHA256"]
    ) as snapshot:
        app = create_app(Settings(snapshot, tmp_path / "web", auth))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=origin, headers={"Origin": origin}
        ) as client:
            response = await client.post(
                "/api/v1/session",
                json={"username": "staff", "password": passwords["staff"]["password"]},
            )
            assert response.status_code == 200
            assert all(
                flag in response.headers["set-cookie"].lower()
                for flag in ("secure", "httponly", "samesite=strict")
            )
            assert (await client.post("/api/v1/query", json=query)).json()[
                "value"
            ] == "Tuesday 10:00"
            assert (
                await client.get("/api/v1/graph/P005", params={"as_of": "2026-08-24 09:00:00"})
            ).status_code == 404
            cookies = client.cookies
    with restore_snapshot(
        secret, hashes["CONTINUUM_SNAPSHOT_SHA256"], hashes["CONTINUUM_WORKBOOK_SHA256"]
    ) as snapshot:
        restarted = create_app(Settings(snapshot, tmp_path / "web", auth))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=restarted),
            base_url=origin,
            headers={"Origin": origin},
            cookies=cookies,
        ) as client:
            assert (await client.get("/api/v1/session")).status_code == 401
            assert (await client.get("/api/v1/ready")).json() == {"status": "ready"}
