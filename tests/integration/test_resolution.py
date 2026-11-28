from dataclasses import asdict
from pathlib import Path

import pytest
from openpyxl import load_workbook

from continuum.adapters.connectors.registry import get_connector
from continuum.adapters.persistence.resolution import SQLiteResolutionRepository
from continuum.adapters.persistence.snapshot import publish_snapshot
from continuum.application.ingestion import validate_batch
from continuum.application.resolution import ContextResolver, DecisionAnswer, DecisionQuery
from continuum.domain.query import QueryInputError
from continuum.domain.resolution import ResolutionStatus

MIGRATION = Path(__file__).resolve().parents[2] / "db/migrations/001_initial.sql"
QUESTION = "What is the approved release window for Example project, and why did it change?"
NOW = "2026-08-12 09:00:00"


def import_workbook(workbook: Path, output: Path) -> ContextResolver:
    batch = validate_batch(get_connector("excel").read(workbook))
    publish_snapshot(batch, output, MIGRATION)
    return ContextResolver(SQLiteResolutionRepository(output))


@pytest.fixture
def resolver(workbook: Path, tmp_path: Path) -> ContextResolver:
    return import_workbook(workbook, tmp_path / "snapshot.sqlite")


def answer(
    resolver: ContextResolver,
    when: str = NOW,
    role: str = "Staff",
    question: str = QUESTION,
    project: str | None = "P001",
) -> DecisionAnswer:
    return resolver.resolve(DecisionQuery(question, when, project), role)


def source_ids(result: DecisionAnswer) -> list[str]:
    return [citation.source_id for citation in result.citations]


def update_cell(workbook: Path, sheet: str, row: int, column: int, value: str) -> None:
    wb = load_workbook(workbook)
    wb[sheet].cell(row, column).value = value
    wb.save(workbook)
    wb.close()


def add_document(workbook: Path, row: tuple[str | None, ...]) -> None:
    wb = load_workbook(workbook)
    wb["Documents"].append(row)
    for metadata in wb["Readme"].iter_rows():
        if metadata[0].value == "Documents":
            metadata[1].value = wb["Documents"].max_row - 1
    wb.save(workbook)
    wb.close()


@pytest.mark.parametrize(
    ("cutoff", "value", "status", "ids"),
    [
        ("2026-08-05 09:00:00", "Friday 18:00", ResolutionStatus.PARTIAL, ["D002"]),
        ("2026-08-08 08:59:59", "Friday 18:00", ResolutionStatus.PARTIAL, ["D002"]),
        ("2026-08-08 09:00:00", "Tuesday 10:00", ResolutionStatus.ANSWERED, ["D003", "D002"]),
        ("2026-08-08T03:30:00Z", "Tuesday 10:00", ResolutionStatus.ANSWERED, ["D003", "D002"]),
        ("2026-08-08 10:59:59", "Tuesday 10:00", ResolutionStatus.ANSWERED, ["D003", "D002"]),
        (
            "2026-08-08 11:00:00",
            "Tuesday 10:00",
            ResolutionStatus.ANSWERED,
            ["D003", "D002", "N001"],
        ),
        (NOW, "Tuesday 10:00", ResolutionStatus.ANSWERED, ["D003", "D002", "N001"]),
    ],
)
def test_historical_resolution_and_citations(
    resolver: ContextResolver, cutoff: str, value: str, status: ResolutionStatus, ids: list[str]
) -> None:
    result = answer(resolver, cutoff)
    assert result.status == status
    assert result.value == value
    assert source_ids(result) == ids
    if status == ResolutionStatus.ANSWERED:
        assert result.business_reason == "customer acceptance criteria changed"
        assert result.business_reason_source_id == "D003"
        assert result.previous_value == "Friday 18:00"
        assert result.author_id == "U001"
    else:
        assert result.business_reason is None
        assert result.previous_value is None


def test_no_approved_decision_and_later_draft(workbook: Path, tmp_path: Path) -> None:
    add_document(
        workbook,
        (
            "D001",
            "P001",
            "Draft",
            "Draft",
            "2026-08-04 09:00:00",
            "U001",
            "Internal",
            None,
            "Proposed release window: Saturday.",
        ),
    )
    add_document(
        workbook,
        (
            "D005",
            "P001",
            "Draft",
            "Draft",
            "2026-08-11 09:00:00",
            "U001",
            "Internal",
            None,
            "New proposal: release window Sunday.",
        ),
    )
    instance = import_workbook(workbook, tmp_path / "db.sqlite")
    assert answer(instance, "2026-08-04 12:00:00").status == ResolutionStatus.INSUFFICIENT
    assert answer(instance).value == "Tuesday 10:00"
    assert "D005" not in source_ids(answer(instance))


def test_project_and_topic_routing(resolver: ContextResolver) -> None:
    result = answer(resolver, question="Why did the window change?", project="Example project")
    assert result.value == "Tuesday 10:00"
    assert answer(resolver, project=None).value == "Tuesday 10:00"
    assert answer(resolver, question="What is the budget?").status == ResolutionStatus.INSUFFICIENT
    assert (
        answer(resolver, question="release window and retry limit").status
        == ResolutionStatus.CLARIFY
    )
    assert (
        answer(resolver, project=None, question="release window").status == ResolutionStatus.CLARIFY
    )
    assert (
        resolver.resolve(
            DecisionQuery("What changed?", NOW, "P001", "release schedule"), "Staff"
        ).value
        == "Tuesday 10:00"
    )
    assert (
        resolver.resolve(
            DecisionQuery("retry limit?", NOW, "P001", "release window"), "Staff"
        ).status
        == ResolutionStatus.CLARIFY
    )


def test_conflicting_project_mentions(workbook: Path, tmp_path: Path) -> None:
    add_document(
        workbook,
        (
            "D008",
            "P002",
            "Draft",
            "Draft",
            "2026-08-06 09:00:00",
            "U001",
            "Internal",
            None,
            "Proposed deployment schedule.",
        ),
    )
    instance = import_workbook(workbook, tmp_path / "db.sqlite")
    result = answer(instance, question="Release window for Example project and Second project?")
    assert result.status == ResolutionStatus.CLARIFY
    assert result.citations == ()


def test_explicit_unknown_project_id_in_question(resolver: ContextResolver) -> None:
    assert answer(resolver, question="Release window for P999?").status == ResolutionStatus.CLARIFY
    assert (
        answer(resolver, project=None, question="Release window for P999?").status
        == ResolutionStatus.UNAVAILABLE
    )


def test_external_and_unknown_project_have_no_disclosed_metadata(resolver: ContextResolver) -> None:
    external = answer(resolver, role="External")
    missing = answer(resolver, project="P999")
    assert external == missing
    assert external.status == ResolutionStatus.UNAVAILABLE
    assert external.citations == ()
    assert external.project is None and external.snapshot_id is None
    assert external.alternatives == ()


def test_hidden_successor_does_not_disclose_or_fall_back(workbook: Path, tmp_path: Path) -> None:
    update_cell(workbook, "Documents", 2, 7, "Restricted")
    instance = import_workbook(workbook, tmp_path / "db.sqlite")
    assert answer(instance, "2026-08-07 09:00:00").value == "Friday 18:00"
    denied = answer(instance)
    assert denied == answer(instance, project="P999")
    assert denied.status == ResolutionStatus.UNAVAILABLE
    assert "D003" not in str(asdict(denied))
    manager = answer(instance, role="Manager")
    assert manager.value == "Tuesday 10:00"
    assert source_ids(manager) == ["D003", "D002", "N001"]


def test_visible_revision_with_hidden_predecessor_redacts_history(
    workbook: Path, tmp_path: Path
) -> None:
    update_cell(workbook, "Documents", 3, 7, "Restricted")
    instance = import_workbook(workbook, tmp_path / "db.sqlite")
    result = answer(instance)
    assert result.status == ResolutionStatus.PARTIAL
    assert result.value == "Tuesday 10:00"
    assert result.previous_value is None and result.business_reason is None
    assert source_ids(result) == ["D003"]
    assert "D002" not in str(asdict(result))


def test_restricted_meeting_and_unapproved_alternative(workbook: Path, tmp_path: Path) -> None:
    update_cell(
        workbook,
        "Meetings",
        2,
        6,
        "Review of Example project: customer acceptance criteria changed. "
        "The manager confirmed Tuesday 10:00 for release window; "
        "alternative Friday 20:00 remains unapproved. See D003.",
    )
    update_cell(workbook, "Meetings", 2, 5, "Restricted")
    instance = import_workbook(workbook, tmp_path / "db.sqlite")
    staff = answer(instance)
    assert source_ids(staff) == ["D003", "D002"]
    assert staff.alternatives == ()
    manager = answer(instance, role="Manager")
    assert manager.value == "Tuesday 10:00"
    assert [(item.value, item.source_id) for item in manager.alternatives] == [
        ("Friday 20:00", "N001")
    ]


def test_meeting_can_supply_missing_initial_rationale(workbook: Path, tmp_path: Path) -> None:
    update_cell(workbook, "Meetings", 2, 3, "2026-08-05 11:00:00")
    update_cell(
        workbook,
        "Meetings",
        2,
        6,
        "Review of Example project: pilot feedback supported the schedule. "
        "The manager confirmed Friday 18:00 for release window; "
        "alternative Saturday remains unapproved. See D002.",
    )
    instance = import_workbook(workbook, tmp_path / "db.sqlite")
    before = answer(instance, "2026-08-05 10:59:59")
    assert before.status == ResolutionStatus.PARTIAL
    after = answer(instance, "2026-08-05 11:00:00")
    assert after.status == ResolutionStatus.ANSWERED
    assert after.business_reason == "pilot feedback supported the schedule"
    assert after.business_reason_source_id == "N001"
    assert source_ids(after) == ["D002", "N001"]


def test_meeting_with_hidden_additional_reference_is_excluded(
    workbook: Path, tmp_path: Path
) -> None:
    update_cell(workbook, "Documents", 4, 7, "Restricted")
    update_cell(
        workbook,
        "Meetings",
        2,
        6,
        "The manager confirmed Tuesday 10:00 for release window; see D003 and D004.",
    )
    instance = import_workbook(workbook, tmp_path / "db.sqlite")
    assert source_ids(answer(instance)) == ["D003", "D002"]
    assert source_ids(answer(instance, role="Manager")) == ["D003", "D002", "N001"]
    assert source_ids(answer(instance, "2026-08-08 11:00:00", role="Manager")) == [
        "D003",
        "D002",
    ]


def test_unknown_or_invalid_inputs(resolver: ContextResolver) -> None:
    with pytest.raises(QueryInputError):
        answer(resolver, question="  ")
    with pytest.raises(QueryInputError):
        answer(resolver, question="x" * 2001)
    with pytest.raises(QueryInputError):
        answer(resolver, role="Administrator")
    with pytest.raises(QueryInputError):
        answer(resolver, when="2026-08-08")


def test_multiple_heads_and_later_revision(workbook: Path, tmp_path: Path) -> None:
    add_document(
        workbook,
        (
            "D006",
            "P001",
            "Independent approved record",
            "Approved",
            "2026-08-09 09:00:00",
            "U001",
            "Internal",
            None,
            "release window approved as Wednesday 09:00 for the initial pilot.",
        ),
    )
    instance = import_workbook(workbook, tmp_path / "db.sqlite")
    result = answer(instance)
    assert result.status == ResolutionStatus.AMBIGUOUS
    assert result.value is None
    assert source_ids(result) == ["D003", "D006"]
    assert answer(instance, "2026-08-08 09:00:00").value == "Tuesday 10:00"


def test_snapshot_replacement_preserves_read_transaction(workbook: Path, tmp_path: Path) -> None:
    path = tmp_path / "db.sqlite"
    instance = import_workbook(workbook, path)
    repository = SQLiteResolutionRepository(path)
    with repository.read() as reader:
        original_id = reader.snapshot_id
        add_document(
            workbook,
            (
                "D006",
                "P001",
                "Decision record v3",
                "Approved",
                "2026-08-11 09:00:00",
                "U001",
                "Internal",
                "D003",
                "Final revision: release window is Thursday 09:00, replacing Tuesday 10:00; "
                "reason: new review.",
            ),
        )
        import_workbook(workbook, path)
        assert reader.snapshot_id == original_id
        assert len(reader.versions("P001", "release window", 2_000_000_000)) == 2
    latest = answer(instance)
    assert latest.value == "Thursday 09:00"
    assert latest.snapshot_id != original_id
    assert latest.previous_value == "Tuesday 10:00"
    assert answer(instance, "2026-08-10 09:00:00").value == "Tuesday 10:00"
