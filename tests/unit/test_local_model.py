"""Contract tests for the optional local model; never contact an external service."""

import json
from unittest.mock import MagicMock

import pytest

from continuum.adapters import local_model


@pytest.mark.parametrize(
    "content,expected",
    [
        ('{"topic":"release window"}', "release window"),
        ('{"topic":null}', None),
        ('{"topic":"unknown"}', None),
        ('{"topic":"release window","answer":"invented"}', None),
        ("not JSON", None),
    ],
)
def test_model_projection_validates_response_and_only_sends_question(
    monkeypatch: pytest.MonkeyPatch, content: str, expected: str | None
) -> None:
    opener = MagicMock()
    opener.open.return_value.__enter__.return_value.read.return_value = json.dumps(
        {"message": {"content": content}}
    ).encode()
    monkeypatch.setattr(local_model, "build_opener", lambda *args: opener)
    model = local_model.LocalIntentModel("test-local-model")
    assert model.topic("What is our go-live timing?") == expected
    request = opener.open.call_args.args[0]
    assert request.full_url == "http://127.0.0.1:11434/api/chat"
    payload = json.loads(request.data)
    assert payload["messages"][-1] == {"role": "user", "content": "What is our go-live timing?"}
    assert payload["stream"] is False


def test_model_unavailable_falls_back_and_releases_slot(monkeypatch: pytest.MonkeyPatch) -> None:
    opener = MagicMock()
    opener.open.side_effect = TimeoutError()
    monkeypatch.setattr(local_model, "build_opener", lambda *args: opener)
    model = local_model.LocalIntentModel("test-local-model")
    assert model.topic("first") is None and model.topic("second") is None
    assert opener.open.call_count == 2


def test_cloud_model_name_rejected() -> None:
    with pytest.raises(ValueError):
        local_model.LocalIntentModel("model:cloud")
