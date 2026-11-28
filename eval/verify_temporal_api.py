"""Cross-check G5 read surfaces at the exact approval transition of every project."""

import json
from pathlib import Path

import httpx
from dotenv import load_dotenv

from continuum.adapters.connectors.registry import get_connector
from continuum.adapters.persistence.snapshot import inspect_snapshot
from continuum.bootstrap import create_app
from continuum.config import Settings
from continuum.domain.query import parse_as_of
from eval.results import Results
from eval.verify_history import TOPICS, shifted


async def evaluate(workbook: Path, snapshot: Path, credentials: Path, env_file: Path) -> Results:
    if not load_dotenv(env_file):
        raise RuntimeError("Local authentication configuration is missing")
    configured = Settings.from_env()
    settings = Settings(snapshot, configured.web_dist, configured.auth)
    if settings.auth is None:
        raise RuntimeError("Authentication is not configured")
    batch = get_connector("excel").read(workbook)
    if inspect_snapshot(snapshot).sha256 != batch.sha256:
        raise ValueError("Snapshot and workbook hashes differ. Re-import the workbook.")
    accounts = json.loads(credentials.read_text(encoding="utf-8"))
    app = create_app(settings)
    origin = sorted(settings.auth.origins)[0]
    results = Results()
    projects = sorted(batch.rows["Projects"], key=lambda row: row.text("project_id"))
    for username, role in (("staff", "Staff"), ("manager", "Manager")):
        access = {"Internal", "Restricted"} if role == "Manager" else {"Internal"}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=origin, headers={"Origin": origin}
        ) as client:
            session = await client.post(
                "/api/v1/session",
                json={"username": username, "password": accounts[username]["password"]},
            )
            if session.status_code != 200 or session.json().get("role") != role:
                raise RuntimeError(f"Benchmark could not authenticate {role}")
            for index, project in enumerate(projects):
                project_id = project.text("project_id")
                topic, old, new, reason = TOPICS[index % len(TOPICS)]
                docs = {
                    row.text("title"): row
                    for row in batch.rows["Documents"]
                    if row.text("project_id") == project_id
                }
                initial, revision = docs["Decision record v1"], docs["Decision record v2"]
                if (revision.text("visibility") == "Restricted") != (role == "Manager"):
                    continue
                revision_time = revision.text("timestamp")
                for label, cutoff, expected, active, versions in (
                    (
                        "before",
                        shifted(revision_time, -1),
                        old,
                        initial.text("doc_id"),
                        [initial.text("doc_id")],
                    ),
                    (
                        "at",
                        revision_time,
                        new,
                        revision.text("doc_id"),
                        [initial.text("doc_id"), revision.text("doc_id")],
                    ),
                ):
                    params = {"project_id": project_id, "as_of": cutoff}
                    key = f"{role}/{project_id}/{label} revision"
                    catalog = await client.get("/api/v1/decisions", params=params)
                    entries = catalog.json().get("decisions", [])
                    results.check(
                        catalog.status_code == 200
                        and len(entries) == 1
                        and entries[0]["topic"] == topic
                        and entries[0]["value"] == expected
                        and entries[0]["source_id"] == active
                        and entries[0]["business_reason"] == (reason if label == "at" else None),
                        key + " catalog",
                        "temporal_authority",
                    )
                    history = await client.get("/api/v1/history", params={**params, "topic": topic})
                    rows = history.json().get("versions", [])
                    results.check(
                        history.status_code == 200
                        and [row["source_id"] for row in rows] == versions
                        and rows[-1]["state"] == "active"
                        and rows[-1]["value"] == expected
                        and all(
                            parse_as_of(row["effective_at"]).seconds <= parse_as_of(cutoff).seconds
                            for row in rows
                        ),
                        key + " history",
                        "temporal_authority",
                    )
                    evidence_ids, actor_ids = set(), set()
                    for sheet, id_field, actor_field in (
                        ("Documents", "doc_id", "author_id"),
                        ("Messages", "message_id", "author_id"),
                        ("Meetings", "meeting_id", "chair_id"),
                    ):
                        for row in batch.rows[sheet]:
                            if (
                                row.text("project_id") == project_id
                                and row.text("visibility") in access
                                and parse_as_of(row.text("timestamp")).seconds
                                <= parse_as_of(cutoff).seconds
                            ):
                                evidence_ids.add(row.text(id_field))
                                actor_ids.add(row.text(actor_field))
                    graph = await client.get(
                        f"/api/v1/graph/{project_id}", params={"as_of": cutoff}
                    )
                    body = graph.json()
                    nodes = {node["id"] for node in body.get("nodes", [])}
                    results.check(
                        graph.status_code == 200
                        and nodes == evidence_ids | actor_ids | {project_id}
                        and all(
                            {edge["source_id"], edge["target_id"], edge["evidence_id"]} <= nodes
                            and edge["evidence_id"] in evidence_ids
                            for edge in body.get("edges", [])
                        ),
                        key + " graph",
                        "temporal_evidence",
                    )
    return results
