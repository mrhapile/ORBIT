"""Local ORBIT provisioning, reproducible synthetic demos, jobs and SQLite backup."""

import argparse
import getpass
import os
import secrets
import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Literal, cast

from dotenv import load_dotenv

from continuum.adapters.persistence.operations.sqlite import SQLiteOperationsRepository
from continuum.application.operations.service import OperationsService
from continuum.domain.operations.models import (
    SOP,
    Activity,
    Assignment,
    Case,
    Dataset,
    Event,
    Organization,
    Person,
    Process,
    Scenario,
    Source,
    Target,
    now,
)


def seed(service: OperationsService, user: str) -> list[str]:
    created: list[str] = []
    domains = [
        ("Synthetic · Meridian Services", "Client delivery", ["intake", "quality", "approval"]),
        (
            "Synthetic · Northstar Technology",
            "Incident response",
            ["triage", "diagnosis", "resolution"],
        ),
        (
            "Synthetic · Cedar Administration",
            "Procure to pay",
            ["request", "validation", "authorization"],
        ),
    ]
    for name, process_name, activities in domains:
        existing = next(
            (o for o in service.organizations(user) if o.name == name and o.synthetic), None
        )
        if existing:
            created.append(existing.id)
            continue
        with service.repo.transaction():
            org = service.create_organization(user, Organization(name=name, synthetic=True))
            person = service.save(
                org.id, user, "people", Person(name="Synthetic process steward", user_id=user)
            )
            process = service.save(
                org.id,
                user,
                "processes",
                Process(
                    name=process_name, objective="Explicitly synthetic operational demonstration"
                ),
            )
            for relationship in (
                "accountable",
                "process_owner",
                "approver",
                "responsible",
                "resolution_owner",
            ):
                service.save(
                    org.id,
                    user,
                    "assignments",
                    Assignment(
                        person_id=person.id,
                        scope_id=process.id,
                        relationship=relationship,
                        valid_from=now() - timedelta(days=1),
                    ),
                )
            sop = service.save(
                org.id,
                user,
                "sops",
                SOP(
                    process_id=process.id,
                    name=f"{process_name} procedure",
                    activities=[
                        Activity(
                            id=activity,
                            name=activity.title(),
                            control=index == 1,
                            approval=index == 2,
                        )
                        for index, activity in enumerate(activities)
                    ],
                    route=activities,
                ),
            )
            service.sop_action(
                org.id, user, sop.id, "submit-review", "Synthetic reviewed procedure"
            )
            service.sop_action(
                org.id,
                user,
                sop.id,
                "approve",
                "Synthetic demonstration authorization",
                now() - timedelta(days=1),
            )
            service.sop_action(org.id, user, sop.id, "activate", "")
            source = service.save(
                org.id,
                user,
                "sources",
                Source(
                    name="Synthetic lifecycle fixture",
                    complete_logging=True,
                    retention_consent=True,
                    sharing_consent=True,
                ),
            )
            # Synthetic clock deliberately starts after recorded SOP approval.
            base = now() + timedelta(minutes=1)
            cases: list[Case] = []
            events: list[Event] = []
            for index in range(3):
                key = f"SYN-{index + 1:03d}"
                cases.append(
                    Case(
                        source_id=source.id,
                        process_id=process.id,
                        external_id=key,
                        opened_at=base,
                        status="complete",
                        attributes={"synthetic": True},
                    )
                )
                spans = [(10, 30), (60, 75), (80, 100)]
                for step, (start, end) in enumerate(spans):
                    if index == 1 and step == 1:
                        continue
                    for lifecycle, offset in (("start", start), ("complete", end)):
                        events.append(
                            Event(
                                source_id=source.id,
                                external_id=f"{key}-{step}-{lifecycle}",
                                case_ids=[key],
                                activity=activities[step],
                                step_instance=f"step-{step}",
                                lifecycle=cast(Literal["start", "complete"], lifecycle),
                                occurred_at=base + timedelta(minutes=offset + index * 10),
                                actor_id=person.id,
                                source_record="Explicitly synthetic demonstration fixture",
                            )
                        )
            staged = service.preview_import(
                org.id,
                user,
                Dataset(process_id=process.id, source_id=source.id, cases=cases, events=events),
            )
            service.execute_import(org.id, user, staged.id)
            service.analyze(org.id, user, process.id, base + timedelta(hours=3))
            service.save(
                org.id,
                user,
                "targets",
                Target(
                    process_id=process.id,
                    name="Synthetic daily completion target",
                    value=5,
                    period_start=base - timedelta(hours=1),
                    period_end=base + timedelta(days=1),
                    owner_id=person.id,
                    assumptions="Synthetic small sample; capacity estimate should abstain",
                ),
            )
            service.save(
                org.id,
                user,
                "scenarios",
                Scenario(
                    process_id=process.id,
                    name="Reduce waiting before second stage",
                    activity=activities[1],
                    reduction_fraction=0.25,
                    assumptions="Assume scheduling reduces eligible waiting by 25%. "
                    "Review the effect on controls.",
                ),
            )
            created.append(org.id)
    return created


def main() -> None:
    load_dotenv(".env.local")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["init", "seed", "worker-once", "backup", "restore"])
    parser.add_argument(
        "--database",
        type=Path,
        default=Path(os.environ.get("ORBIT_OPERATIONS_DB", "data/operations/orbit.sqlite")),
    )
    parser.add_argument(
        "--showcase", action="store_true", help="Seed three historical demo workspaces"
    )
    parser.add_argument(
        "--communications",
        action="store_true",
        help="Add synthetic communication and review fixtures to the showcase",
    )
    parser.add_argument("--username", default="owner")
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--write-local-config", action="store_true")
    args = parser.parse_args()
    if (args.showcase and args.command != "seed") or (args.communications and not args.showcase):
        parser.error("--showcase requires seed and --communications requires --showcase")
    if args.command == "restore":
        if args.backup is None or args.database.exists():
            parser.error(
                "restore requires --backup and a new, nonexistent --database path; "
                "stop the server first"
            )
        args.database.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(f"file:{args.backup.resolve()}?mode=ro", uri=True) as source:
            if source.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Backup failed integrity check")
            with sqlite3.connect(args.database) as target:
                source.backup(target)
        print("Restored backup into new database path.")
        return
    secret_text = os.environ.get("ORBIT_SESSION_SECRET", "")
    if args.command == "init" and args.write_local_config:
        config = Path(".env.local")
        existing = config.read_text() if config.exists() else ""
        if "ORBIT_OPERATIONS_DB=" in existing or "ORBIT_SESSION_SECRET=" in existing:
            parser.error("Operational configuration already exists; it will not be overwritten")
        secret_text = secrets.token_hex(32)
        descriptor = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(descriptor, "a") as output:
            output.write(
                f"\nORBIT_OPERATIONS_DB={args.database}\nORBIT_SESSION_SECRET={secret_text}\n"
                "ORBIT_ALLOWED_ORIGINS=http://127.0.0.1:8000,http://127.0.0.1:5173\nORBIT_SECURE_COOKIE=0\n"
            )
        config.chmod(0o600)
    if not secret_text:
        parser.error("Set ORBIT_SESSION_SECRET or use init --write-local-config")
    repository = SQLiteOperationsRepository(args.database)
    try:
        service = OperationsService(repository, bytes.fromhex(secret_text))
        if args.command == "init":
            password = os.environ.get("ORBIT_INITIAL_PASSWORD") or getpass.getpass(
                "Initial owner password (12+ characters): "
            )
            service.provision(args.username, password)
            print("Provisioned operational user. Sign in at /operations and create a workspace.")
        elif args.command == "seed":
            account = repository.user(args.username)
            if account is None:
                parser.error("Provision the owner first")
            if args.showcase:
                from tools.orbit_showcase import seed_showcase

                orgs = seed_showcase(service, account[0], communications=args.communications)
            else:
                orgs = seed(service, account[0])
            print(f"Seeded {len(orgs)} explicitly synthetic organizations.")
        elif args.command == "worker-once":
            print("Processed one job." if service.work_once("cli-worker") else "No eligible jobs.")
        elif args.command == "backup":
            if args.backup is None or args.backup.exists():
                parser.error("backup requires a new --backup destination")
            with sqlite3.connect(args.backup) as destination:
                with repository.lock:
                    repository.db.backup(destination)
            args.backup.chmod(0o600)
            print("Created consistent SQLite backup.")
    finally:
        repository.close()


if __name__ == "__main__":
    main()
