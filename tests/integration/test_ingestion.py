import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from openpyxl import Workbook, load_workbook

from continuum.adapters.connectors.registry import get_connector
from continuum.adapters.persistence.snapshot import inspect_snapshot, publish_snapshot, readonly
from continuum.application.ingestion import validate_batch
from continuum.bootstrap import create_app
from continuum.config import Settings
from continuum.domain.records import SCHEMAS, IngestionError

MIGRATION = Path(__file__).resolve().parents[2] / "db/migrations/001_initial.sql"


@pytest.fixture
def workbook(tmp_path: Path) -> Path:
    path = tmp_path / "participant.xlsx"
    records: dict[str, list[tuple[str | None, ...]]] = {
        "People": [("U001", "Example Manager", "Product", "Manager")],
        "Projects": [("P001", "Example project"), ("P002", "Second project")],
        # Put the successor first to exercise deferred foreign keys and row ordering.
        "Documents": [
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
                "D004",
                "P001",
                "Working note",
                "Unapproved",
                "2026-08-10 09:00:00",
                "U001",
                "Internal",
                None,
                "Friday 20:00 was discussed but not approved.",
            ),
        ],
        "Messages": [
            (
                "M001",
                "P001",
                "2026-08-10 10:00:00",
                "U001",
                "chat",
                "Internal",
                "Please check D003.",
            ),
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
                "The manager confirmed Tuesday 10:00 for release window; see D003.",
            ),
        ],
        "Practice_Queries": [
            ("Q001", "P001", "Staff", "What changed?", "2026-08-12 09:00:00"),
        ],
        "Access_Rules": [
            ("External", "None"),
            ("Staff", "Internal"),
            ("Manager", "Internal; Restricted"),
        ],
    }
    wb = Workbook()
    wb.remove(wb["Sheet"])
    metadata = wb.create_sheet("Readme")
    metadata.append(("Sheet", "Rows (excluding header)"))
    for name, fields in SCHEMAS.items():
        sheet = wb.create_sheet(name)
        sheet.append(fields)
        for row in records[name]:
            sheet.append(row)
        metadata.append((name, len(records[name])))
    wb.save(path)
    wb.close()
    return path


def ingest(source: Path, destination: Path) -> None:
    connector = get_connector("excel")
    publish_snapshot(validate_batch(connector.read(source)), destination, MIGRATION)


def dump(path: Path) -> tuple[str, ...]:
    with closing(readonly(path)) as connection:
        return tuple(connection.iterdump())


def test_workbook_to_snapshot_and_repeatability(workbook: Path, tmp_path: Path) -> None:
    first = tmp_path / "first.sqlite"
    second = tmp_path / "second.sqlite"
    ingest(workbook, first)
    ingest(workbook, second)
    assert dump(first) == dump(second)
    info = inspect_snapshot(first)
    assert info.versions == 2
    assert info.edges == 17
    with closing(readonly(first)) as connection:
        active = connection.execute(
            "SELECT value, previous_value, rationale, previous_doc_id, effective_at "
            "FROM decision_versions WHERE doc_id = 'D003'"
        ).fetchone()
        assert active == (
            "Tuesday 10:00",
            "Friday 18:00",
            "customer acceptance criteria changed",
            "D002",
            int(datetime.fromisoformat("2026-08-08T03:30:00+00:00").timestamp()),
        )
        assert connection.execute(
            "SELECT derivation FROM edges WHERE source_id = 'N001' AND target_id = 'D003' "
            "AND relation = 'CONFIRMS'"
        ).fetchone() == ("text_inferred",)
        assert connection.execute(
            "SELECT COUNT(*) FROM access_policy WHERE viewer_role = 'External'"
        ).fetchone() == (0,)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute(
            "SELECT source_sheet, source_row FROM entities WHERE entity_id = 'D003'"
        ).fetchone() == ("Documents", 2)
        assert connection.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE name = 'practice_queries'"
        ).fetchone() == (0,)


@pytest.mark.parametrize(
    ("sheet", "row", "column", "value", "message"),
    [
        ("People", 2, 1, None, "required text"),
        ("Documents", 3, 1, "D003", "duplicate identifier"),
        ("Documents", 2, 5, "2026-08-32 09:00:00", "expected YYYY"),
        ("Documents", 2, 7, "Public", "unknown visibility"),
        ("Documents", 2, 6, "U999", "unknown People"),
        ("Documents", 2, 8, "D999", "unknown Documents"),
        ("Documents", 2, 8, "D004", "both versions must be approved"),
        ("Documents", 2, 5, "2026-08-04 09:00:00", "strictly earlier"),
        ("Documents", 2, 9, "Unstructured approved statement", "supported source format"),
        (
            "Documents",
            2,
            9,
            "Final revision: release window is Tuesday 10:00, replacing Monday 18:00; "
            "reason: new review.",
            "predecessor topic or value mismatch",
        ),
        ("Tasks", 2, 2, "P002", "cross-project reference"),
        ("Tasks", 2, 6, "2026-02-30", "expected YYYY-MM-DD"),
        ("Messages", 2, 7, "Check D999", "unknown textual document reference"),
        ("Access_Rules", 2, 2, "Public", "unknown role or visibility"),
        ("Practice_Queries", 2, 3, "Other", "unknown viewer role"),
        ("Documents", 2, 9, "=1+1", "formulas"),
        ("Documents", 1, 2, "doc_id", "duplicate"),
        ("Documents", 2, 10, "unexpected", "outside the source schema"),
        ("Readme", 2, 2, 999, "row-count mismatch"),
    ],
)
def test_invalid_inputs_preserve_published_snapshot(
    workbook: Path,
    tmp_path: Path,
    sheet: str,
    row: int,
    column: int,
    value: str | int | None,
    message: str,
) -> None:
    destination = tmp_path / "snapshot.sqlite"
    ingest(workbook, destination)
    previous = destination.read_bytes()
    wb = load_workbook(workbook)
    wb[sheet].cell(row, column).value = value
    wb.save(workbook)
    wb.close()
    with pytest.raises(IngestionError, match=message):
        ingest(workbook, destination)
    assert destination.read_bytes() == previous
    assert inspect_snapshot(destination).versions == 2


def test_missing_sheet_and_corrupt_workbook(workbook: Path, tmp_path: Path) -> None:
    wb = load_workbook(workbook)
    wb.remove(wb["Messages"])
    wb.save(workbook)
    wb.close()
    with pytest.raises(IngestionError, match="Missing worksheets"):
        get_connector("excel").read(workbook)
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"not a workbook")
    with pytest.raises(IngestionError, match="Unable to open workbook"):
        get_connector("excel").read(bad)


def test_reordered_headers_are_mapped_by_name(workbook: Path, tmp_path: Path) -> None:
    wb = load_workbook(workbook)
    sheet = wb["Documents"]
    for row in sheet.iter_rows():
        first, second = row[:2]
        first.value, second.value = second.value, first.value
    wb.save(workbook)
    wb.close()
    destination = tmp_path / "snapshot.sqlite"
    ingest(workbook, destination)
    with closing(readonly(destination)) as connection:
        assert connection.execute(
            "SELECT project_id FROM documents WHERE doc_id = 'D003'"
        ).fetchone() == ("P001",)


def test_snapshot_read_only_and_manifest_validation(workbook: Path, tmp_path: Path) -> None:
    destination = tmp_path / "snapshot.sqlite"
    ingest(workbook, destination)
    with closing(readonly(destination)) as connection:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            connection.execute("DELETE FROM edges")
    with closing(sqlite3.connect(destination)) as connection, connection:
        connection.execute("DELETE FROM edges WHERE relation = 'CONFIRMS'")
    with pytest.raises(IngestionError, match="derived row counts"):
        inspect_snapshot(destination)


def test_failed_atomic_publication_preserves_current_file(workbook: Path, tmp_path: Path) -> None:
    destination = tmp_path / "snapshot.sqlite"
    ingest(workbook, destination)
    previous = destination.read_bytes()
    batch = validate_batch(get_connector("excel").read(workbook))
    with (
        patch(
            "continuum.adapters.persistence.snapshot.os.replace", side_effect=OSError("interrupted")
        ),
        pytest.raises(OSError, match="interrupted"),
    ):
        publish_snapshot(batch, destination, MIGRATION)
    assert destination.read_bytes() == previous
    assert not list(tmp_path.glob("*.staging"))
    assert inspect_snapshot(destination).versions == 2


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_readiness_valid_and_corrupt_snapshot(workbook: Path, tmp_path: Path) -> None:
    destination = tmp_path / "snapshot.sqlite"
    ingest(workbook, destination)
    app = create_app(Settings(destination, tmp_path / "web"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.get("/api/v1/ready")).json() == {"status": "ready"}
        destination.write_bytes(b"corrupt")
        response = await client.get("/api/v1/ready")
        assert response.status_code == 503
        assert response.json() == {"status": "unavailable", "reason": "snapshot_unavailable"}
