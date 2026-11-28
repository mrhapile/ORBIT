"""Gemini contract and failure tests use synthetic responses, never a real key."""

import json
from unittest.mock import MagicMock

import pytest

from continuum.adapters import gemini_model


@pytest.mark.parametrize(
    "text,expected",
    [
        ('{"topic":"release window"}', "release window"),
        ('{"topic":"unknown"}', None),
        ('{"topic":"release window","value":"invented"}', None),
        ("malformed", None),
    ],
)
def test_gemini_strict_topic_and_minimal_payload(
    monkeypatch: pytest.MonkeyPatch, text: str, expected: str | None
) -> None:
    opener = MagicMock()
    opener.open.return_value.__enter__.return_value.read.return_value = json.dumps(
        {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}]}
    ).encode()
    monkeypatch.setattr(gemini_model, "build_opener", lambda *args: opener)
    assert gemini_model.GeminiIntentModel("test-key").topic("Synthetic launch timing?") == expected
    request = opener.open.call_args.args[0]
    assert request.full_url.startswith("https://generativelanguage.googleapis.com/")
    assert request.get_header("X-goog-api-key") == "test-key"
    payload = json.loads(request.data)
    assert payload["contents"] == [
        {"role": "user", "parts": [{"text": "Synthetic launch timing?"}]}
    ]
    assert "tools" not in payload


def test_gemini_errors_are_safe_and_budget_is_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    opener = MagicMock()
    opener.open.side_effect = TimeoutError()
    monkeypatch.setattr(gemini_model, "build_opener", lambda *args: opener)
    model = gemini_model.GeminiIntentModel("test-key")
    for _ in range(31):
        assert model.topic("Synthetic question") is None
    assert opener.open.call_count == 30


def test_gemini_model_config_rejects_untrusted_path() -> None:
    with pytest.raises(ValueError):
        gemini_model.GeminiIntentModel("test-key", "../unexpected")
