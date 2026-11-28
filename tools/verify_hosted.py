"""Run representative HTTPS smoke checks against an explicitly authorized Render service."""

import argparse
import json
import time
from pathlib import Path

import httpx

from continuum.hosted_snapshot import SHA256
from tools.prepare_hosted import https_origin


def require(condition: bool, label: str) -> None:
    if not condition:
        raise RuntimeError(f"Hosted smoke failed: {label}")
    print(f"PASS: {label}")


def smoke(origin: str, credentials: Path, workbook_hash: str) -> None:
    origin = https_origin(origin)
    if not SHA256.fullmatch(workbook_hash):
        raise ValueError("Expected workbook fingerprint is invalid")
    accounts = json.loads(credentials.read_text(encoding="utf-8"))
    cutoff = "2026-08-24 09:00:00"
    query = {
        "question": "What is the approved release window?",
        "project_id": "P001",
        "as_of": cutoff,
    }
    started = time.monotonic()
    with httpx.Client(
        base_url=origin, follow_redirects=False, timeout=15, trust_env=False
    ) as probe:
        deadline = started + 150
        while time.monotonic() < deadline:
            try:
                ready = probe.get("/api/v1/ready")
                if ready.status_code == 200 and ready.json() == {"status": "ready"}:
                    break
            except (httpx.HTTPError, ValueError):
                pass
            time.sleep(3)
        else:
            raise RuntimeError("Hosted readiness timed out")
        print(
            f"Readiness observed after {time.monotonic() - started:.2f} seconds "
            "(warm/cold not assumed)."
        )
        require(probe.get("/").status_code == 200, "Frontend served")
        require(probe.get("/openapi.json").status_code == 404, "Hosted OpenAPI disabled")
        require(
            probe.post("/api/v1/query", json=query).status_code == 401, "Anonymous query denied"
        )
    for username, role in (("staff", "Staff"), ("manager", "Manager"), ("external", "External")):
        with httpx.Client(
            base_url=origin,
            headers={"Origin": origin},
            follow_redirects=False,
            timeout=15,
            trust_env=False,
        ) as client:
            login = client.post(
                "/api/v1/session",
                json={"username": username, "password": accounts[username]["password"]},
            )
            cookie = login.headers.get("set-cookie", "").lower()
            require(
                login.status_code == 200
                and login.json().get("role") == role
                and all(flag in cookie for flag in ("secure", "httponly", "samesite=strict")),
                f"{role} secure session",
            )
            answer = client.post("/api/v1/query", json=query)
            require(
                answer.status_code == 200
                and (
                    answer.json().get("status") == "unavailable"
                    and not answer.json().get("citations")
                    if role == "External"
                    else answer.json().get("value") == "Tuesday 10:00"
                    and answer.json().get("snapshot_id") == workbook_hash
                ),
                f"{role} query",
            )
            params = {"project_id": "P001", "as_of": cutoff}
            for route in (
                "/api/v1/decisions",
                "/api/v1/history",
                "/api/v1/sources/D003",
                "/api/v1/graph/P001",
            ):
                response = client.get(
                    route,
                    params={
                        **params,
                        **({"topic": "release window"} if route.endswith("history") else {}),
                    },
                )
                require(
                    response.status_code == (404 if role == "External" else 200), f"{role} {route}"
                )
            restricted = client.get("/api/v1/graph/P005", params={"as_of": cutoff})
            require(
                restricted.status_code == (200 if role == "Manager" else 404),
                f"{role} restricted graph",
            )
            require(
                client.delete("/api/v1/session").status_code == 204
                and client.get("/api/v1/session").status_code == 401,
                f"{role} logout revokes session",
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--credentials", type=Path, required=True)
    parser.add_argument("--workbook-sha256", required=True)
    args = parser.parse_args()
    smoke(args.origin, args.credentials, args.workbook_sha256)


if __name__ == "__main__":
    main()
