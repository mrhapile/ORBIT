"""Exercise G3 with real participant inputs and locally provisioned demo accounts."""

import argparse
import asyncio
import json
from pathlib import Path
from time import perf_counter_ns

import httpx
from dotenv import load_dotenv

from continuum.adapters.connectors.registry import get_connector
from continuum.adapters.persistence.snapshot import inspect_snapshot
from continuum.bootstrap import create_app
from continuum.config import Settings
from continuum.domain.query import parse_as_of
from eval.results import Results
from eval.verify_history import TOPICS
from eval.verify_practice import EXPECTED

ROOT = "/api/v1"
NOW = "2026-11-28 12:00:00"
UNAVAILABLE = {"detail": "Resource unavailable."}


async def evaluate(
    workbook: Path, credentials: Path, env_file: Path, snapshot: Path | None = None
) -> Results:
    if not load_dotenv(env_file):
        raise RuntimeError("Local authentication configuration is missing")
    settings = Settings.from_env()
    if snapshot is not None:
        settings = Settings(snapshot, settings.web_dist, settings.auth)
    if settings.auth is None:
        raise RuntimeError("Authentication is not configured")
    batch = get_connector("excel").read(workbook)
    if inspect_snapshot(settings.snapshot).sha256 != batch.sha256:
        raise RuntimeError("Snapshot and workbook hashes differ. Re-import the workbook.")
    accounts = json.loads(credentials.read_text(encoding="utf-8"))
    app = create_app(settings)
    origin = sorted(settings.auth.origins)[0]
    results = Results()
    projects = sorted(batch.rows["Projects"], key=lambda row: row.text("project_id"))
    for username, role in (("staff", "Staff"), ("manager", "Manager"), ("external", "External")):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=origin, headers={"Origin": origin}
        ) as client:
            session = await client.post(
                ROOT + "/session",
                json={"username": username, "password": accounts[username]["password"]},
            )
            results.check(
                session.status_code == 200
                and session.json() == {"username": username, "role": role},
                f"{role} login",
                "authentication",
            )
            if session.status_code != 200:
                continue
            visible_labels = (
                {"Internal", "Restricted"}
                if role == "Manager"
                else {"Internal"}
                if role == "Staff"
                else set()
            )
            expected_projects = set()
            for index, project in enumerate(projects):
                project_id = project.text("project_id")
                topic, _, value, reason = TOPICS[index % len(TOPICS)]
                documents = [
                    row for row in batch.rows["Documents"] if row.text("project_id") == project_id
                ]
                active = next(row for row in documents if row.text("title") == "Decision record v2")
                active_id = active.text("doc_id")
                allowed = active.text("visibility") in visible_labels
                if allowed:
                    expected_projects.add(project_id)
                start = perf_counter_ns()
                result = await client.post(
                    ROOT + "/query",
                    json={
                        "question": f"What is the approved {topic}?",
                        "project_id": project_id,
                        "as_of": NOW,
                    },
                )
                results.observe(
                    "query_allowed" if allowed else "query_denied",
                    (perf_counter_ns() - start) / 1_000_000,
                )
                history = await client.get(
                    ROOT + "/history",
                    params={
                        "project_id": project_id,
                        "topic": topic,
                        "as_of": NOW,
                    },
                )
                source = await client.get(
                    ROOT + "/sources/" + active_id,
                    params={
                        "project_id": project_id,
                        "as_of": NOW,
                    },
                )
                graph = await client.get(ROOT + "/graph/" + project_id, params={"as_of": NOW})
                catalog = await client.get(
                    ROOT + "/decisions", params={"project_id": project_id, "as_of": NOW}
                )
                label = f"{role}/{project_id}"
                body = result.json()
                if allowed:
                    decisions = catalog.json().get("decisions", [])
                    results.check(
                        catalog.status_code == 200
                        and any(
                            item["topic"] == topic
                            and item["value"] == value
                            and item["source_id"] == active_id
                            and item["business_reason"] == reason
                            for item in decisions
                        ),
                        label + " decision catalog",
                        "answer_and_evidence",
                    )
                    results.check(
                        result.status_code == 200
                        and body["status"] == "answered"
                        and body["value"] == value
                        and body["business_reason"] == reason
                        and body["citations"][0]["source_id"] == active_id,
                        label + " query",
                        "answer_and_evidence",
                    )
                    results.check(
                        history.status_code == 200
                        and history.json()["versions"][-1]["source_id"] == active_id
                        and history.json()["versions"][-1]["state"] == "active",
                        label + " history",
                        "temporal_authority",
                    )
                    results.check(
                        source.status_code == 200
                        and source.json()["source_id"] == active_id
                        and source.json()["excerpt"] == active.text("body"),
                        label + " source",
                        "source_fidelity",
                    )
                    evidence_ids = set()
                    actor_ids = set()
                    for sheet, id_field, actor_field in (
                        ("Documents", "doc_id", "author_id"),
                        ("Messages", "message_id", "author_id"),
                        ("Meetings", "meeting_id", "chair_id"),
                    ):
                        for row in batch.rows[sheet]:
                            if (
                                row.text("project_id") == project_id
                                and row.text("visibility") in visible_labels
                            ):
                                evidence_ids.add(row.text(id_field))
                                actor_ids.add(row.text(actor_field))
                    graph_body = graph.json()
                    nodes = {node["id"] for node in graph_body.get("nodes", [])}
                    results.check(
                        graph.status_code == 200
                        and nodes == evidence_ids | actor_ids | {project_id}
                        and all(
                            {edge["source_id"], edge["target_id"], edge["evidence_id"]} <= nodes
                            and edge["evidence_id"] in evidence_ids
                            for edge in graph_body.get("edges", [])
                        ),
                        label + " graph",
                        "graph_evidence",
                    )
                else:
                    results.check(
                        result.status_code == 200
                        and body["status"] == "unavailable"
                        and body["project_id"] is None
                        and body["value"] is None
                        and body["business_reason"] is None
                        and body["snapshot_id"] is None
                        and not body["citations"]
                        and not body["alternatives"],
                        label + " denial",
                        "authorization",
                    )
                    for name, response in (
                        ("history", history),
                        ("source", source),
                        ("graph", graph),
                        ("catalog", catalog),
                    ):
                        results.check(
                            response.status_code == 404 and response.json() == UNAVAILABLE,
                            label + " " + name + " denial",
                            "authorization",
                        )
            listing = await client.get(ROOT + "/projects", params={"as_of": NOW})
            results.check(
                listing.status_code == 200
                and {project["project_id"] for project in listing.json()["projects"]}
                == expected_projects,
                f"{role} project list",
                "authorization",
            )
            for row in batch.rows["Practice_Queries"]:
                if row.text("viewer_role") != role:
                    continue
                identifier = row.text("query_id")
                expected = EXPECTED[identifier]
                response = await client.post(
                    ROOT + "/query",
                    json={
                        "question": row.text("question"),
                        "as_of": row.text("as_of"),
                        "project_id": row.text("project_id"),
                    },
                )
                body = response.json()
                if expected is None:
                    passed = (
                        body["status"] == "unavailable"
                        and not body["citations"]
                        and not body["alternatives"]
                        and all(
                            body[key] is None
                            for key in (
                                "project_id",
                                "project",
                                "topic",
                                "value",
                                "previous_value",
                                "business_reason",
                                "author_id",
                                "snapshot_id",
                            )
                        )
                    )
                else:
                    passed = (
                        body["status"] == "answered"
                        and body["project_id"] == row.text("project_id")
                        and body["snapshot_id"] == batch.sha256
                        and body["value"] == expected.value
                        and body["business_reason"] == expected.reason
                        and body["business_reason_source_id"] == expected.current
                        and {
                            citation["source_id"]: citation["relationship"]
                            for citation in body["citations"]
                        }
                        == {
                            expected.current: "approved_decision",
                            expected.previous: "previous_approved_decision",
                            expected.meeting: "confirmation",
                        }
                        and all(
                            parse_as_of(citation["timestamp"]).seconds
                            <= parse_as_of(row.text("as_of")).seconds
                            for citation in body["citations"]
                        )
                    )
                results.check(
                    response.status_code == 200 and passed,
                    identifier,
                    "authorization" if expected is None else "practice_api",
                )
            print(f"{role}: completed role matrix and matching practice cases")
    print(f"Authenticated API checks: {results.passed}/{results.total}")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify G3 against the official participant workbook"
    )
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--credentials", type=Path, default=Path("data/raw/demo-credentials.json"))
    parser.add_argument("--env-file", type=Path, default=Path(".env.local"))
    args = parser.parse_args()
    return int(not asyncio.run(evaluate(args.workbook, args.credentials, args.env_file)).ok)


if __name__ == "__main__":
    raise SystemExit(main())
