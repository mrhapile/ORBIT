"""Serve the packaged application with a synthetic browser-test snapshot."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from openpyxl import Workbook
from tools.orbit_showcase import seed_showcase

from continuum.adapters.connectors.registry import get_connector
from continuum.adapters.persistence.snapshot import publish_snapshot
from continuum.application.ingestion import validate_batch
from continuum.bootstrap import create_app
from continuum.config import Settings
from continuum.domain.identity import AuthSettings, DemoAccount
from continuum.domain.records import SCHEMAS

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "http://127.0.0.1:8765"


def build_workbook(path: Path) -> None:
    records: dict[str, list[tuple[str | None, ...]]] = {
        "People": [("U001", "Test manager", "Product", "Manager")],
        "Projects": [("P001", "Atlas checkout"), ("P005", "Ember mobile")],
        "Documents": [
            (
                "D001",
                "P001",
                "Draft proposal",
                "Draft",
                "2026-08-04 09:00:00",
                "U001",
                "Internal",
                None,
                "Proposed release window Friday 18:00.",
            ),
            (
                "D002",
                "P001",
                "Decision record v1",
                "Approved",
                "2026-08-05 09:00:00",
                "U001",
                "Internal",
                None,
                "release window approved as Friday 18:00 for the initial pilot.",
            ),
            (
                "D003",
                "P001",
                "Decision record v2",
                "Approved",
                "2026-08-08 09:00:00",
                "U001",
                "Internal",
                "D002",
                "Final revision: release window is Tuesday 10:00, replacing Friday 18:00; "
                "reason: customer acceptance criteria changed.",
            ),
            (
                "D004",
                "P001",
                "Working note",
                "Unapproved",
                "2026-08-10 09:00:00",
                "U001",
                "Internal",
                None,
                "Friday 20:00 remains unapproved.",
            ),
            (
                "D021",
                "P005",
                "Draft proposal",
                "Draft",
                "2026-08-16 09:00:00",
                "U001",
                "Restricted",
                None,
                "Proposed business-hour support coverage.",
            ),
            (
                "D022",
                "P005",
                "Decision record v1",
                "Approved",
                "2026-08-17 09:00:00",
                "U001",
                "Restricted",
                None,
                "support coverage approved as business hours for the initial pilot.",
            ),
            (
                "D023",
                "P005",
                "Decision record v2",
                "Approved",
                "2026-08-20 09:00:00",
                "U001",
                "Restricted",
                "D022",
                "Final revision: support coverage is 24-hour coverage, replacing business hours; "
                "reason: pilot feedback exposed capacity limits.",
            ),
        ],
        "Messages": [
            ("M001", "P001", "2026-08-10 10:00:00", "U001", "chat", "Internal", "See D003."),
        ],
        "Tasks": [
            ("T001", "P001", "U001", "Update runbook", "Open", "2026-08-12", "D003", "Internal"),
        ],
        "Meetings": [
            (
                "N001",
                "P001",
                "2026-08-08 11:00:00",
                "U001",
                "Internal",
                "Review of Atlas checkout: customer acceptance criteria changed. "
                "The manager confirmed Tuesday 10:00 for release window; "
                "alternative Friday 20:00 remains unapproved. See D003.",
            ),
            (
                "N005",
                "P005",
                "2026-08-20 11:00:00",
                "U001",
                "Restricted",
                "Review of Ember mobile: pilot feedback exposed capacity limits. "
                "The manager confirmed 24-hour coverage for support coverage; "
                "alternative weekends only remains unapproved. See D023.",
            ),
        ],
        "Practice_Queries": [
            (
                "Q001",
                "P001",
                "Staff",
                "What is the approved release window?",
                "2026-08-12 09:00:00",
            ),
            ("Q005", "P005", "External", "What is the support coverage?", "2026-08-24 09:00:00"),
        ],
        "Access_Rules": [
            ("External", "None"),
            ("Staff", "Internal"),
            ("Manager", "Internal; Restricted"),
        ],
    }
    workbook = Workbook()
    workbook.remove(workbook["Sheet"])
    readme = workbook.create_sheet("Readme")
    readme.append(("Sheet", "Rows (excluding header)"))
    for name, headers in SCHEMAS.items():
        sheet = workbook.create_sheet(name)
        sheet.append(headers)
        for row in records[name]:
            sheet.append(row)
        readme.append((name, len(records[name])))
    workbook.save(path)
    workbook.close()


def main() -> None:
    with TemporaryDirectory(prefix="continuum-browser-") as directory:
        temporary = Path(directory)
        source = temporary / "participant.xlsx"
        snapshot = temporary / "snapshot.sqlite"
        build_workbook(source)
        batch = validate_batch(get_connector("excel").read(source))
        publish_snapshot(batch, snapshot, ROOT / "db/migrations/001_initial.sql")
        auth = AuthSettings(
            secret=b"browser-test-secret-not-for-prod-32",
            accounts=tuple(
                DemoAccount.create(username, role, "fixture-password")
                for username, role in (
                    ("staff", "Staff"),
                    ("manager", "Manager"),
                    ("external", "External"),
                )
            ),
            origins=frozenset({ORIGIN}),
            secure_cookie=False,
        )
        app = create_app(
            Settings(
                snapshot,
                ROOT / "apps/web/dist",
                auth,
                operations_db=temporary / "operations.sqlite",
                operations_secret=b"browser-operational-test-secret-32",
                operations_origins=frozenset({ORIGIN}),
                operations_secure_cookie=False,
            )
        )
        app.state.operations.provision("owner", "fixture-password-123")
        if os.environ.get("ORBIT_CAPTURE_MVP") == "1":
            account = app.state.operations.provision("showcase", "fixture-password-123")
            seed_showcase(app.state.operations, account, communications=True)
        # Browser tests share a loopback address and run several sign-in flows
        # in quick succession; production limits are verified by API tests.
        app.state.sessions.login_limiter.limit = 100
        uvicorn.run(app, host="127.0.0.1", port=8765, access_log=False)


if __name__ == "__main__":
    main()
