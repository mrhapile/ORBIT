"""Verify a fresh offline archive through actual authenticated loopback HTTP."""

import argparse
import json
import os
import platform
import secrets
import socket
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import httpx
from deploy.offline import sha256, verify
from dotenv import dotenv_values
from eval.results import Results, latency_summary

from continuum.domain.identity import DemoAccount


def extract(archive: Path, base: Path) -> None:
    with zipfile.ZipFile(archive) as bundle:
        names = set()
        for member in bundle.infolist():
            location = PurePosixPath(member.filename)
            if (
                location.is_absolute()
                or ".." in location.parts
                or "\\" in member.filename
                or member.filename in names
                or stat.S_ISLNK(member.external_attr >> 16)
            ):
                raise ValueError("Unsafe release archive entry")
            names.add(member.filename)
        bundle.extractall(base)


def isolated(command: list[str], enabled: bool, *, local: bool = False) -> list[str]:
    if not enabled:
        return command
    if platform.system() != "Darwin":
        raise RuntimeError("Network-denied verification currently requires macOS sandbox-exec")
    policy = (
        "(version 1)(allow default)(deny network-outbound)"
        '(allow network-outbound (remote ip "localhost:*"))'
        if local
        else "(version 1)(allow default)(deny network*)"
    )
    return ["/usr/bin/sandbox-exec", "-p", policy, *command]


def config(port: int) -> tuple[dict[str, str], dict[str, str]]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("CONTINUUM_", "PYTHON", "WEB_CONCURRENCY", "UVICORN_"))
    }
    passwords, accounts = {}, {}
    for user, role in (("staff", "Staff"), ("manager", "Manager"), ("external", "External")):
        password = secrets.token_urlsafe(24)
        account = DemoAccount.create(user, role, password)
        passwords[user] = password
        accounts[user] = {"role": role, "salt": account.salt.hex(), "digest": account.digest.hex()}
    env.update(
        {
            "PORT": str(port),
            "CONTINUUM_REQUIRE_AUTH": "1",
            "CONTINUUM_SESSION_SECRET": secrets.token_hex(32),
            "CONTINUUM_DEMO_ACCOUNTS": json.dumps(accounts),
            "CONTINUUM_ALLOWED_ORIGINS": f"http://127.0.0.1:{port}",
            "CONTINUUM_SECURE_COOKIE": "0",
        }
    )
    return env, passwords


@contextmanager
def serve(
    base: Path, env: dict[str, str], network_isolated: bool
) -> Iterator[subprocess.Popen[bytes]]:
    command = isolated(
        [sys.executable, str(base / "launch.py"), "run"], network_isolated, local=True
    )
    process = subprocess.Popen(
        command, cwd=base, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        origin = f"http://127.0.0.1:{env['PORT']}"
        deadline = time.monotonic() + 20
        with httpx.Client(trust_env=False, timeout=1) as client:
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError("Packaged runtime exited during startup")
                try:
                    if client.get(origin + "/api/v1/ready").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.1)
            else:
                raise RuntimeError("Packaged runtime did not become ready")
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def assert_check(results: Results, condition: bool, label: str) -> None:
    results.check(condition, label)
    if not condition:
        raise RuntimeError(f"Release verification failed: {label}")


def evaluate(archive: Path, network_isolated: bool, browser: bool = False) -> dict[str, object]:
    results = Results()
    with tempfile.TemporaryDirectory(prefix="continuum-release-check-") as temporary:
        base = Path(temporary) / "bundle"
        base.mkdir()
        extract(archive, base)
        manifest = verify(base)
        results.check(True, "Archive extracted and manifest/platform verified")
        install = isolated([sys.executable, str(base / "launch.py"), "install"], network_isolated)
        subprocess.run(install, cwd=base, check=True)
        results.check(True, "Fresh offline dependency installation and pip check")
        # No test credentials are saved in the release or report.
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        private = Path(temporary) / "private"
        subprocess.run(
            isolated(
                [
                    sys.executable,
                    str(base / "launch.py"),
                    "provision",
                    "--auth-dir",
                    str(private),
                    "--port",
                    str(port),
                ],
                network_isolated,
            ),
            check=True,
            cwd=base,
        )
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("CONTINUUM_", "PYTHON", "UVICORN_", "WEB_CONCURRENCY"))
        }
        env.update(
            {
                key: value
                for key, value in dotenv_values(private / ".env.local").items()
                if value is not None
            }
        )
        passwords = {
            user: account["password"]
            for user, account in json.loads((private / "demo-credentials.json").read_text()).items()
        }
        assert_check(
            results,
            all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in private.iterdir()),
            "Local account provisioning uses private files",
        )
        assert_check(
            results,
            stat.S_IMODE((base / "data/continuum.sqlite").stat().st_mode) == 0o444,
            "Installed snapshot is read-only",
        )
        origin = f"http://127.0.0.1:{port}"
        query = {
            "question": "What is the approved release window?",
            "project_id": "P001",
            "as_of": "2026-08-12 09:00:00",
        }
        snapshot_hash = sha256(base / "data/continuum.sqlite")
        with httpx.Client(
            base_url=origin, headers={"Origin": origin}, trust_env=False, timeout=10
        ) as staff:
            with serve(base, env, network_isolated) as process:
                assert_check(
                    results, staff.get("/api/v1/live").json() == {"status": "ok"}, "Liveness"
                )
                assert_check(
                    results, staff.get("/api/v1/ready").json() == {"status": "ready"}, "Readiness"
                )
                page = staff.get("/")
                assert_check(
                    results, page.status_code == 200 and "Continuum" in page.text, "Packaged HTML"
                )
                for path in sorted((base / "web/assets").iterdir()):
                    response = staff.get(f"/assets/{path.name}")
                    assert_check(
                        results,
                        response.status_code == 200 and response.content == path.read_bytes(),
                        f"Local asset {path.suffix}",
                    )
                assert_check(
                    results,
                    staff.post("/api/v1/query", json=query).status_code == 401,
                    "Unauthenticated denial",
                )
                login = staff.post(
                    "/api/v1/session", json={"username": "staff", "password": passwords["staff"]}
                )
                assert_check(
                    results,
                    login.status_code == 200 and login.json().get("role") == "Staff",
                    "Staff session",
                )

                def request() -> float:
                    start = time.perf_counter_ns()
                    response = staff.post("/api/v1/query", json=query)
                    elapsed = (time.perf_counter_ns() - start) / 1_000_000
                    if (
                        response.status_code != 200
                        or response.json().get("value") != "Tuesday 10:00"
                    ):
                        raise RuntimeError("Unexpected packaged query response")
                    return elapsed

                for _ in range(5):
                    request()
                sequential = [request() for _ in range(60)]
                with ThreadPoolExecutor(max_workers=4) as pool:
                    concurrent = list(pool.map(lambda _: request(), range(16)))
                results.check(True, "60 warm sequential and 16 four-worker concurrent queries")
                warm = latency_summary(sequential)
                assert_check(results, warm["p95"] < 1000, "Warm query p95 below 1000 ms")
                history = staff.get(
                    "/api/v1/history",
                    params={
                        "project_id": "P001",
                        "topic": "release window",
                        "as_of": "2026-08-06 12:00:00",
                    },
                )
                assert_check(
                    results,
                    history.status_code == 200
                    and [row["source_id"] for row in history.json()["versions"]] == ["D002"],
                    "Historical version",
                )
                assert_check(
                    results,
                    staff.get(
                        "/api/v1/graph/P005", params={"as_of": "2026-08-24 09:00:00"}
                    ).status_code
                    == 404,
                    "Restricted graph unavailable",
                )
                assert_check(
                    results,
                    staff.post("/api/v1/query", json={**query, "as_of": "invalid"}).status_code
                    == 422,
                    "Invalid time rejected",
                )
                rss = int(
                    subprocess.check_output(
                        ["ps", "-o", "rss=", "-p", str(process.pid)], text=True
                    ).strip()
                )
                for username, role in (("manager", "Manager"), ("external", "External")):
                    with httpx.Client(
                        base_url=origin, headers={"Origin": origin}, trust_env=False
                    ) as viewer:
                        login = viewer.post(
                            "/api/v1/session",
                            json={"username": username, "password": passwords[username]},
                        )
                        assert_check(
                            results,
                            login.status_code == 200 and login.json().get("role") == role,
                            f"{role} session",
                        )
                        answer = viewer.post("/api/v1/query", json=query).json()
                        assert_check(
                            results,
                            answer.get("value") == ("Tuesday 10:00" if role == "Manager" else None)
                            and answer.get("status")
                            == ("answered" if role == "Manager" else "unavailable"),
                            f"{role} resolution",
                        )
            with serve(base, env, network_isolated):
                assert_check(
                    results,
                    staff.get("/api/v1/session").status_code == 401,
                    "Restart invalidates old session",
                )
                login = staff.post(
                    "/api/v1/session", json={"username": "staff", "password": passwords["staff"]}
                )
                assert_check(results, login.status_code == 200, "Fresh login after restart")
                assert_check(
                    results,
                    staff.post("/api/v1/query", json=query).json().get("value") == "Tuesday 10:00",
                    "Same decision after restart",
                )
                if browser:
                    browser_env = {
                        **os.environ,
                        "PLAYWRIGHT_EXISTING_URL": origin,
                        "CONTINUUM_E2E_CREDENTIALS": str(private / "demo-credentials.json"),
                        "CONTINUUM_E2E_LOCAL_ONLY": "1",
                    }
                    subprocess.run(
                        ["node_modules/.bin/playwright", "test", "--grep", "G[56]"],
                        env=browser_env,
                        check=True,
                    )
                    results.check(
                        True, "Five packaged browser scenarios with external requests blocked"
                    )
        assert_check(
            results,
            sha256(base / "data/continuum.sqlite") == snapshot_hash,
            "Snapshot remains byte-identical",
        )
        # The application refuses corrupt payloads before starting another process.
        (base / "web/index.html").write_text("tampered", encoding="utf-8")
        try:
            verify(base)
        except ValueError:
            results.check(True, "Manifest rejects changed payload")
        else:
            raise RuntimeError("Manifest accepted changed payload")
        return {
            "archive_sha256": sha256(archive),
            "workbook_sha256": manifest["workbook_sha256"],
            "git_commit": manifest["git_commit"],
            "network_isolated": network_isolated,
            "browser_scenarios": 5 if browser else 0,
            "warm_query_ms": warm,
            "concurrent_query_ms": latency_summary(concurrent),
            "rss_mib": round(rss / 1024, 2),
            "results": results.summary(),
            "archive_bytes": archive.stat().st_size,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--network-isolated", action="store_true")
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    report = evaluate(args.archive.resolve(), args.network_isolated, args.browser)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    destination = args.archive.with_name(f"{args.archive.stem}-verified-{stamp}.json")
    with destination.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(f"Release verification passed: {destination}")


if __name__ == "__main__":
    main()
