"""Selected-resource adapter fixtures; no live provider accuracy claims."""

import base64
import io

import pytest
from openpyxl import Workbook

from continuum.adapters.connectors.operations.readers import SelectedSourceReader
from continuum.application.live_connectors import ConnectorError, Grant
from continuum.application.operations.importing import FileImport, decode_file
from continuum.domain.operations.engine import validate_sop


class FixtureReader(SelectedSourceReader):
    def __init__(self, provider: str, responses: list[dict[str, object]]):
        super().__init__(provider)
        self.responses = iter(responses)
        self.urls: list[str] = []

    def _json(self, url: str, token: str) -> dict[str, object]:
        self.urls.append(url)
        return next(self.responses)


def active() -> None:
    pass


def test_slack_selected_public_channel_and_thread_provenance() -> None:
    reader = FixtureReader(
        "slack",
        [
            {"channel": {"is_private": False, "is_member": True}},
            {
                "messages": [
                    {
                        "ts": "1795920000.000001",
                        "text": "I will approve tomorrow",
                        "user": "U1",
                        "thread_ts": "1795900000.000001",
                    }
                ]
            },
        ],
    )
    batch = reader.read(Grant("secret", 3600, "test"), "C123", active)
    assert len(batch.records) == 1
    assert batch.records[0].evidence_class == "planned"
    assert batch.records[0].metadata["thread_ts"] == "1795900000.000001"
    assert all("C123" in url for url in reader.urls)


@pytest.mark.parametrize("selection", ["D123", "G123", "https://evil.example", "C123&token=evil"])
def test_slack_rejects_non_public_channel_ids(selection: str) -> None:
    with pytest.raises(ConnectorError):
        FixtureReader("slack", []).read(Grant("secret", 3600, "test"), selection, active)


def test_slack_rejects_private_channel_even_when_accessible() -> None:
    reader = FixtureReader("slack", [{"channel": {"is_private": True, "is_member": True}}])
    with pytest.raises(ConnectorError):
        reader.read(Grant("secret", 3600, "test"), "C123", active)


def test_jira_preserves_actual_changelog_without_inventing_events() -> None:
    reader = FixtureReader(
        "jira",
        [
            {
                "issues": [
                    {
                        "id": "12",
                        "key": "OPS-12",
                        "fields": {"summary": "Test incident", "status": {"name": "Done"}},
                    }
                ]
            },
            {
                "values": [
                    {
                        "created": "2026-11-29T10:00:00Z",
                        "items": [{"field": "status", "fromString": "Open", "toString": "Done"}],
                    }
                ],
                "isLast": True,
            },
            {"comments": []},
        ],
    )
    batch = reader.read(
        Grant("secret", 3600, "test", resource_id="12345678-1234-1234-1234-123456789abc"),
        "OPS",
        active,
    )
    assert len(batch.records) == 1
    assert batch.records[0].metadata["status_is_not_complete_lifecycle"] is True
    assert '"toString": "Done"' in batch.records[0].content
    assert all(url.startswith("https://api.atlassian.com/ex/jira/") for url in reader.urls)


def test_gmail_selected_label_metadata_and_modality() -> None:
    reader = FixtureReader(
        "gmail",
        [
            {"labels": [{"id": "Label_1", "type": "user", "name": "Operational"}]},
            {"messages": [{"id": "abc"}]},
            {
                "id": "abc",
                "threadId": "thread1",
                "internalDate": "1795920000000",
                "labelIds": ["Label_1"],
                "payload": {
                    "mimeType": "text/plain",
                    "headers": [{"name": "From", "value": "sender@example.test"}],
                    "body": {"data": base64.urlsafe_b64encode(b"I approved yesterday").decode()},
                },
            },
        ],
    )
    batch = reader.read(Grant("secret", 3600, "test"), "Operational", active)
    assert batch.records[0].metadata["sender"] == "sender@example.test"
    assert batch.records[0].evidence_class == "reported"
    assert batch.records[0].metadata["thread_id"] == "thread1"


def test_revoked_read_cancels_before_fetch() -> None:
    def revoked() -> None:
        raise ConnectorError("connection_changed")

    reader = FixtureReader("slack", [])
    with pytest.raises(ConnectorError):
        reader.read(Grant("secret", 3600, "test"), "C123", revoked)
    assert reader.urls == []


def test_csv_column_mapping_and_timezone() -> None:
    raw = (
        "Case,Opened,Status,Event,Activity,Step,Phase,Time\n"
        "C1,2026-11-29T09:00:00,complete,E1,A,S1,Start,2026-11-29T09:10:00\n"
    )
    data = decode_file(
        FileImport(
            format="csv",
            content_base64=base64.b64encode(raw.encode()).decode(),
            source_id="source",
            process_id="process",
            timezone="Asia/Kolkata",
            mapping={
                "case_id": "Case",
                "opened_at": "Opened",
                "case_status": "Status",
                "event_id": "Event",
                "activity": "Activity",
                "step_instance": "Step",
                "lifecycle": "Phase",
                "timestamp": "Time",
            },
        )
    )
    assert len(data.cases) == len(data.events) == 1
    assert (
        data.events[0].occurred_at is not None
        and data.events[0].occurred_at.utcoffset() is not None
    )
    assert data.cases[0].status == "complete"


def test_invalid_base64_fails_safely() -> None:
    with pytest.raises(ValueError):
        decode_file(
            FileImport(format="csv", content_base64="!!!", source_id="source", process_id="process")
        )


def test_xlsx_sop_combines_standard_and_approved_alternative_with_required_and_mandatory() -> None:
    workbook = Workbook()
    cases_ws = workbook.active
    assert cases_ws is not None
    cases_ws.title = "Cases"
    cases_ws.append(
        [
            "case_id",
            "priority",
            "complexity",
            "opened_at",
            "status",
            "route_authorization",
            "channel",
            "site",
        ]
    )
    cases_ws.append(
        ["C001", "High", "Standard", "2026-08-19 16:21:00", "Completed", "Approved", "Portal", "NY"]
    )
    cases_ws.append(
        ["C002", "Medium", "Low", "2026-08-20 09:00:00", "In progress", "Standard", "Email", "LA"]
    )

    events_ws = workbook.create_sheet("Event_Log")
    events_ws.append(
        [
            "event_id",
            "case_id",
            "activity",
            "lifecycle",
            "timestamp",
            "actor_id",
            "department",
            "system",
            "step_instance",
        ]
    )
    events_ws.append(
        ["E1", "C001", "Intake", "Start", "2026-08-19 16:30:00", "A001", "Delivery", "CRM", "S1"]
    )
    events_ws.append(
        ["E2", "C001", "Intake", "Complete", "2026-08-19 16:45:00", "A001", "Delivery", "CRM", "S1"]
    )

    employees_ws = workbook.create_sheet("Employees")
    employees_ws.append(["actor_id", "department", "role", "site"])
    employees_ws.append(["A001", "Delivery", "Lead", "NY"])

    sop_ws = workbook.create_sheet("SOP")
    sop_ws.append(["route", "sequence", "activity", "control"])
    for seq, (activity, control) in enumerate(
        [("Intake", "Required"), ("Design", "Required"), ("QA", "Mandatory")], start=1
    ):
        sop_ws.append(["Standard", seq, activity, control])
    for seq, (activity, control) in enumerate(
        [("Intake", "Required"), ("Expedited design", "Required"), ("QA", "Mandatory")], start=1
    ):
        sop_ws.append(["Approved alternative", seq, activity, control])

    buf = io.BytesIO()
    workbook.save(buf)
    dataset = decode_file(
        FileImport(
            format="xlsx",
            content_base64=base64.b64encode(buf.getvalue()).decode(),
            source_id="src",
            process_id="proc",
            timezone="UTC",
        )
    )
    assert len(dataset.sops) == 1
    sop = dataset.sops[0]
    assert sop.route == ["Intake", "Design", "QA"]
    assert len(sop.alternatives) == 1
    assert sop.alternatives[0].name == "Approved alternative"
    assert sop.alternatives[0].authorization == "Approved"
    assert sop.alternatives[0].route == ["Intake", "Expedited design", "QA"]
    by_id = {act.id: act for act in sop.activities}
    assert by_id["Intake"].required and not by_id["Intake"].control
    assert by_id["Design"].required and not by_id["Design"].control
    assert by_id["Expedited design"].required and not by_id["Expedited design"].control
    assert by_id["QA"].required and by_id["QA"].control
    assert validate_sop(sop) == []
    assert dataset.cases[0].status == "complete"
    assert dataset.cases[0].authorization == "Approved"
    assert dataset.cases[0].attributes["priority"] == "High"
    assert dataset.cases[1].status == "open"
