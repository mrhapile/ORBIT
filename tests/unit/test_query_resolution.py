from datetime import datetime

import pytest

from continuum.domain.query import QueryInputError, detect_topics, exact_topic, parse_as_of
from continuum.domain.resolution import ResolutionStatus, VersionPointer, select_version

VISIBLE = frozenset({"Internal"})
MANAGER = frozenset({"Internal", "Restricted"})


def pointer(
    doc_id: str,
    timestamp: int,
    predecessor: str | None = None,
    visibility: str = "Internal",
    project: str = "P001",
    topic: str = "release window",
) -> VersionPointer:
    return VersionPointer(doc_id, project, topic, timestamp, predecessor, visibility)


def select(
    versions: tuple[VersionPointer, ...], cutoff: int, allowed: frozenset[str] = VISIBLE
) -> tuple[ResolutionStatus, str | None]:
    result = select_version(versions, "P001", "release window", cutoff, allowed)
    return result.status, result.active.doc_id if result.active else None


def test_inclusive_cutoff_and_order_independence() -> None:
    first = pointer("D001", 10)
    second = pointer("D002", 20, "D001")
    third = pointer("D003", 30, "D002")
    assert select((third, first, second), 9) == (ResolutionStatus.INSUFFICIENT, None)
    assert select((third, first, second), 19) == (ResolutionStatus.ANSWERED, "D001")
    assert select((third, first, second), 20) == (ResolutionStatus.ANSWERED, "D002")
    assert select((first, second, third), 30) == (ResolutionStatus.ANSWERED, "D003")
    assert select((first, second, third), 20) == select((second, first), 20)


def test_competing_approved_heads_are_not_broken_by_time_or_id() -> None:
    older = pointer("D001", 10)
    independent = pointer("D002", 20)
    same_time = pointer("D003", 20)
    assert select((older, independent), 20) == (ResolutionStatus.AMBIGUOUS, None)
    assert select((independent, same_time), 20) == (ResolutionStatus.AMBIGUOUS, None)


def test_hidden_head_never_falls_back_to_visible_predecessor() -> None:
    first = pointer("D001", 10)
    hidden = pointer("D002", 20, "D001", "Restricted")
    assert select((hidden, first), 19) == (ResolutionStatus.ANSWERED, "D001")
    assert select((hidden, first), 20) == (ResolutionStatus.UNAVAILABLE, None)
    assert select((hidden, first), 20, MANAGER) == (ResolutionStatus.ANSWERED, "D002")
    independent = pointer("D003", 20, visibility="Restricted")
    assert select((first, independent), 20) == (ResolutionStatus.UNAVAILABLE, None)


def test_scope_and_invalid_chains() -> None:
    first = pointer("D001", 10)
    other_project = pointer("D002", 20, project="P002")
    other_topic = pointer("D003", 20, topic="retry limit")
    assert select((first, other_project, other_topic), 20) == (ResolutionStatus.ANSWERED, "D001")
    assert select((pointer("D001", 10, "D999"),), 20) == (ResolutionStatus.UNAVAILABLE, None)
    assert select((first, first), 20) == (ResolutionStatus.UNAVAILABLE, None)
    assert select((pointer("D001", 10, "D001"),), 20) == (ResolutionStatus.UNAVAILABLE, None)


@pytest.mark.parametrize(
    "value",
    [
        "2026-08-08",
        "2026-08-08T09:00:00",
        "2026-02-30 09:00:00",
        "2026-08-08 25:00:00",
        "tomorrow",
        "2026-08-08T09:00:00+25:00",
        "2026-08-08T09:00:00+05:60",
    ],
)
def test_invalid_times_are_rejected(value: str) -> None:
    with pytest.raises(QueryInputError):
        parse_as_of(value)


def test_offset_and_local_time_agree() -> None:
    expected = int(datetime.fromisoformat("2026-08-08T03:30:00+00:00").timestamp())
    local = parse_as_of("2026-08-08 09:00:00")
    utc = parse_as_of("2026-08-08T03:30:00Z")
    assert local == utc
    assert local.seconds == expected
    assert parse_as_of("2026-08-08T03:29:59.999999Z").seconds == expected - 1
    assert parse_as_of("2026-08-08T03:30:00.000001Z").seconds == expected


def test_topic_aliases_and_conflicting_intent() -> None:
    assert detect_topics("What’s the DEPLOYMENT-window?") == ("release window",)
    assert detect_topics("What is the reviewer count?") == ("review requirement",)
    assert detect_topics("How many retries?") == ("retry limit",)
    assert set(detect_topics("release window and retry limit")) == {"release window", "retry limit"}
    assert detect_topics("Explain the budget") == ()
    assert exact_topic("release schedule") == "release window"
    assert exact_topic("release schedule plus budget") is None
