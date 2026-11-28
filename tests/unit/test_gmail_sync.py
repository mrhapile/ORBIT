import base64
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from continuum.adapters.connectors.gmail_sync import GmailRecordReader, normalize_message
from continuum.application.connected_evidence import ConnectedBatch, ConnectedRecord, search_batch
from continuum.application.live_connectors import ConnectorError, ConnectorService, Grant


def body(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def message(
    source_id: str, timestamp: datetime, text: str, labels: list[str] | None = None
) -> dict[str, object]:
    return {
        "id": source_id,
        "labelIds": labels or ["Label_1"],
        "internalDate": str(int(timestamp.timestamp() * 1000)),
        "payload": {
            "mimeType": "multipart/mixed",
            "headers": [{"name": "Subject", "value": "Release plan"}],
            "parts": [
                {"mimeType": "text/plain", "body": {"data": body(text)}},
                {"mimeType": "text/html", "body": {"data": body("hidden markup")}},
                {
                    "mimeType": "text/plain",
                    "filename": "private.txt",
                    "body": {"data": body("attachment text")},
                },
            ],
        },
    }


def test_sync_only_selected_label_and_temporal_search(monkeypatch: pytest.MonkeyPatch) -> None:
    reader = GmailRecordReader()
    calls: list[str] = []
    older = datetime(2025, 5, 12, tzinfo=UTC)
    newer = datetime(2025, 5, 15, tzinfo=UTC)

    def fake_json(request: Request) -> dict[str, object]:
        calls.append(request.full_url)
        assert request.get_header("Authorization") == "Bearer fixture"
        path = urlsplit(request.full_url).path
        if path.endswith("/labels"):
            return {
                "labels": [
                    {"id": "INBOX", "name": "INBOX", "type": "system"},
                    {"id": "Label_1", "name": "Continuum Demo", "type": "user"},
                ]
            }
        if path.endswith("/messages"):
            params = parse_qs(urlsplit(request.full_url).query)
            assert params == {
                "labelIds": ["Label_1"],
                "maxResults": ["20"],
                "includeSpamTrash": ["false"],
            }
            return {
                "messages": [{"id": "one"}, {"id": "one"}, {"id": "two"}, {"id": "revoked"}],
                "nextPageToken": "more",
            }
        source_id = path.rsplit("/", 1)[-1]
        if source_id == "one":
            return message(source_id, older, "Release moved to Monday.")
        if source_id == "two":
            return message(source_id, newer, "Release postponed for review.")
        return message(source_id, newer, "Do not leak", ["INBOX"])

    monkeypatch.setattr(reader, "_json", fake_json)
    batch = reader.read(
        Grant("fixture", 100, "fixture@example.test"), "Continuum Demo", lambda: None
    )
    assert batch.scanned == 3 and batch.skipped == 1 and batch.limited
    assert len(calls) == 5 and len(batch.records) == 2
    assert all(
        "attachment text" not in record.text and "hidden markup" not in record.text
        for record in batch.records
    )
    hits = search_batch(batch, "Why was the release postponed?", datetime(2025, 5, 13, tzinfo=UTC))
    assert [hit.source_id for hit in hits] == ["one"]
    assert [hit.source_id for hit in search_batch(batch, "postponed", newer)] == ["two"]
    assert not search_batch(batch, "what is the", newer)
    with pytest.raises(ConnectorError, match="gmail_label_not_found"):
        reader.read(Grant("fixture", 100, "fixture@example.test"), "INBOX", lambda: None)
    assert len(calls) == 6


def test_normalization_fails_closed_and_bounds_plain_text() -> None:
    current = datetime(2025, 5, 15, tzinfo=UTC)
    normalized = normalize_message(message("one", current, "x" * 7000), "one", "Label_1")
    assert normalized and len(normalized.text) == 6000 and normalized.truncated
    assert (
        normalize_message(message("one", current, "test", ["Label_1", "TRASH"]), "one", "Label_1")
        is None
    )
    assert normalize_message(message("one", current, "test"), "wrong", "Label_1") is None


def test_disconnect_or_revocation_cancels_late_search() -> None:
    now = datetime(2025, 5, 15, tzinfo=UTC)

    class Adapter:
        def authorization_url(self, state: str, challenge: str) -> str:
            return state

        def exchange(self, code: str, verifier: str) -> Grant:
            return Grant("private-token", 3600, "fixture@example.test")

    class Reader:
        def read(
            self, grant: Grant, selection: str, check_active: Callable[[], None]
        ) -> ConnectedBatch:
            if selection == "revoked":
                raise ConnectorError("provider_authorization_expired")
            service.disconnect("session", "gmail")
            return ConnectedBatch((ConnectedRecord("one", now, "Release", "release"),), 1, 0, False)

    service = ConnectorService({"gmail": Adapter()}, readers={"gmail": Reader()})
    state, browser = service.start("session", "gmail")
    service.complete("gmail", browser, state, "code", lambda _: True)
    with pytest.raises(ConnectorError, match="connection_changed"):
        service.search_records("session", "gmail", "test", "release", now, lambda _: True)
    assert service.account("session", "gmail") is None
    state, browser = service.start("session", "gmail")
    service.complete("gmail", browser, state, "code", lambda _: True)
    with pytest.raises(ConnectorError, match="provider_authorization_expired"):
        service.search_records("session", "gmail", "revoked", "release", now, lambda _: True)
    assert service.account("session", "gmail") is None
