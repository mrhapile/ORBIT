"""Test the Render image against a disposable Docker volume and a synthetic account."""

import os
import secrets
import socket
import subprocess
import sys
import time

import httpx

API = "/api/v1/operations"
RENDER_ORIGIN = "https://orbit-smoke.onrender.com"


def docker(*args: str, env: dict[str, str] | None = None, check: bool = True) -> None:
    subprocess.run(["docker", *args], env=env, check=check, stdout=subprocess.DEVNULL)


def ready(client: httpx.Client) -> None:
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        try:
            if client.get(f"{API}/ready").status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    raise RuntimeError("ORBIT container readiness timed out")


def inspect_workspaces(client: httpx.Client) -> list[str]:
    response = client.get(f"{API}/organizations")
    assert response.status_code == 200
    workspaces = response.json()
    assert len(workspaces) == 3 and all(workspace["synthetic"] for workspace in workspaces)
    meridian = next(workspace for workspace in workspaces if "Meridian" in workspace["name"])
    workspace_path = f"{API}/organizations/{meridian['id']}"
    workspace = client.get(f"{workspace_path}/workspace")
    assert workspace.status_code == 200
    data = workspace.json()
    assert data["metrics"]["completed_cases"] == 23
    assert data["resources"]["cases"]["total"] == 24
    assert any(row["data"]["status"] == "active" for row in data["resources"]["sops"]["items"])
    assert data["resources"]["investigations"]["total"] > 0
    process = data["resources"]["processes"]["items"][0]["id"]
    metrics = client.get(f"{workspace_path}/processes/{process}/metrics")
    assert metrics.status_code == 200
    assert any(stage["total_waiting_minutes"] == 435 for stage in metrics.json()["stage_waiting"])
    answer = client.post(
        f"{workspace_path}/analyst/ask",
        json={"process_id": process, "question": "Which mandatory controls are missing?"},
    )
    assert answer.status_code == 200 and answer.json()["citations"]
    return sorted(workspace["id"] for workspace in workspaces)


def smoke(image: str) -> None:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    name = "orbit-render-smoke-" + secrets.token_hex(6)
    password = secrets.token_hex(18)
    environment = {
        **os.environ,
        "PORT": "10001",
        "ORBIT_SESSION_SECRET": secrets.token_hex(32),
        "RENDER_EXTERNAL_URL": RENDER_ORIGIN,
    }
    run = (
        "run",
        "--rm",
        "-d",
        "--name",
        name,
        "-p",
        f"127.0.0.1:{port}:10001",
        "--mount",
        f"type=volume,source={name},target=/var/data/orbit",
        "-e",
        "PORT",
        "-e",
        "ORBIT_SESSION_SECRET",
        "-e",
        "RENDER_EXTERNAL_URL",
        image,
    )
    docker("volume", "create", name)
    try:
        docker(*run, env=environment)
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            headers={"Origin": RENDER_ORIGIN},
            timeout=3,
            trust_env=False,
        ) as client:
            ready(client)
            status = subprocess.check_output(
                ["docker", "exec", name, "cat", "/proc/1/status"], text=True
            )
            assert (
                next(line for line in status.splitlines() if line.startswith("Uid:")).split()[1]
                == "10001"
            )
            assert client.get("/operations").status_code == 200
            assert client.get(f"{API}/organizations").status_code == 401
            bootstrap = ("python", "/app/deploy/orbit_render.py")
            docker(
                "exec",
                "-e",
                "ORBIT_INITIAL_PASSWORD",
                name,
                *bootstrap,
                "init",
                env={**environment, "ORBIT_INITIAL_PASSWORD": password},
            )
            docker("exec", name, *bootstrap, "seed")
            credentials = {"username": "demo", "password": password}
            assert (
                client.post(
                    f"{API}/session", json=credentials, headers={"Origin": "https://wrong.example"}
                ).status_code
                == 403
            )
            login = client.post(f"{API}/session", json=credentials)
            assert login.status_code == 200
            attributes = {
                part.strip().lower() for part in login.headers["set-cookie"].split(";")[1:]
            }
            assert {"secure", "httponly", "samesite=strict"} <= attributes
            # Attach the Secure cookie explicitly for tests on plain HTTP loopback.
            client.headers["Cookie"] = f"orbit_session={login.cookies['orbit_session']}"
            workspace_ids = inspect_workspaces(client)

            docker("stop", name)
            docker(*run, env=environment)
            ready(client)
            assert inspect_workspaces(client) == workspace_ids
            assert client.delete(f"{API}/session").status_code == 204
            assert client.get(f"{API}/organizations").status_code == 401
        print("ORBIT container smoke passed with persistent synthetic data and session revocation.")
    finally:
        docker("stop", name, check=False)
        docker("volume", "rm", name, check=False)


if __name__ == "__main__":
    smoke(sys.argv[1])
