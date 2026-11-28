"""Build a synthetic CI snapshot and smoke-test a local disposable Docker container."""

import argparse
import secrets
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import httpx
from tests.e2e.server import build_workbook

from continuum.adapters.connectors.registry import get_connector
from continuum.adapters.persistence.snapshot import publish_snapshot
from continuum.application.ingestion import validate_batch
from tools.build_release import copy_snapshot
from tools.verify_release import config


def prepare() -> None:
    if Path("release-input/continuum.sqlite").exists():
        raise FileExistsError("CI fixture must not overwrite an existing release snapshot")
    with tempfile.TemporaryDirectory() as directory:
        workbook = Path(directory) / "fixture.xlsx"
        snapshot = Path(directory) / "fixture.sqlite"
        build_workbook(workbook)
        publish_snapshot(
            validate_batch(get_connector("excel").read(workbook)),
            snapshot,
            Path("db/migrations/001_initial.sql"),
        )
        copy_snapshot(snapshot, Path("release-input/continuum.sqlite"), workbook)


def smoke(image: str) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env, passwords = config(port)
    env["PORT"] = "8081"
    env["CONTINUUM_LOCAL_CONTAINER"] = "1"
    name = "continuum-smoke-" + secrets.token_hex(6)
    args = [
        "docker",
        "run",
        "--rm",
        "-d",
        "--name",
        name,
        "--read-only",
        "--tmpfs",
        "/tmp",
        "-p",
        f"127.0.0.1:{port}:8081",
    ]
    for key in sorted(env):
        if key.startswith("CONTINUUM_") or key == "PORT":
            args += ["-e", key]
    # Only names appear in command arguments; values are passed through the environment.
    subprocess.run([*args, image], env=env, check=True, stdout=subprocess.DEVNULL)
    try:
        origin = f"http://127.0.0.1:{port}"
        with httpx.Client(
            base_url=origin, headers={"Origin": origin}, timeout=2, trust_env=False
        ) as client:
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                try:
                    if client.get("/api/v1/ready").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.2)
            else:
                raise RuntimeError("Container readiness timed out")
            if (
                subprocess.check_output(["docker", "exec", name, "id", "-u"], text=True).strip()
                != "10001"
            ):
                raise RuntimeError("Container is not running as the expected non-root user")
            if (
                client.get("/").status_code != 200
                or client.get("/api/v1/session").status_code != 401
            ):
                raise RuntimeError("Container web/auth boundary failed")
            result = client.post(
                "/api/v1/session", json={"username": "staff", "password": passwords["staff"]}
            )
            if result.status_code != 200:
                raise RuntimeError("Container session startup failed")
            result = client.post(
                "/api/v1/query",
                json={
                    "question": "What is the approved release window?",
                    "project_id": "P001",
                    "as_of": "2026-08-12 09:00:00",
                },
            )
            if result.status_code != 200 or result.json().get("value") != "Tuesday 10:00":
                raise RuntimeError("Container packaged snapshot query failed")
        print(
            "Container smoke passed: non-root, read-only filesystem, dynamic port, "
            "readiness and authenticated query."
        )
    finally:
        subprocess.run(["docker", "stop", name], check=False, stdout=subprocess.DEVNULL)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare-fixture", "smoke"))
    parser.add_argument("--image", default="continuum:ci")
    args = parser.parse_args()
    if args.action == "prepare-fixture":
        prepare()
    else:
        smoke(args.image)


if __name__ == "__main__":
    main()
