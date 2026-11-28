from pathlib import Path

import pytest
from openpyxl import Workbook

from continuum.domain.records import SCHEMAS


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
