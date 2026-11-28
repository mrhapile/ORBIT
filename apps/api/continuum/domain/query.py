"""Deterministic topic detection and explicit time interpretation."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime

from continuum.domain.temporal import IST

TOPIC_ALIASES: dict[str, tuple[str, ...]] = {
    "release window": ("release window", "deployment window", "release schedule", "window"),
    "retention period": ("retention period", "data retention", "retention"),
    "review requirement": ("review requirement", "reviewers", "reviewer count"),
    "retry limit": ("retry limit", "maximum retries", "retry count", "retries"),
    "support coverage": ("support coverage", "support hours", "coverage"),
    "pilot size": ("pilot size", "pilot accounts", "pilot cohort"),
    "approval owner": ("approval owner", "approver", "approval authority", "who approves"),
    "export format": ("export format", "file format", "export type"),
    "rollout region": ("rollout region", "deployment region", "rollout location"),
    "fallback policy": ("fallback policy", "fallback mode", "fallback strategy", "fallback"),
}

_LOCAL = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
_OFFSET = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})")


class QueryInputError(ValueError):
    """The caller must correct invalid request parameters."""


@dataclass(frozen=True)
class QueryTime:
    seconds: int
    normalized: str


def parse_as_of(value: str) -> QueryTime:
    try:
        if _LOCAL.fullmatch(value):
            instant = datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST)
        elif _OFFSET.fullmatch(value):
            if not value.endswith("Z") and (int(value[-5:-3]) > 23 or int(value[-2:]) > 59):
                raise ValueError("invalid offset")
            instant = datetime.fromisoformat(value)
        else:
            raise ValueError("explicit instant required")
        localized = instant.astimezone(IST)
        elapsed = instant.astimezone(UTC) - datetime(1970, 1, 1, tzinfo=UTC)
        return QueryTime(elapsed.days * 86400 + elapsed.seconds, localized.isoformat())
    except (ValueError, OverflowError, OSError) as exc:
        raise QueryInputError(
            "as_of must be a valid IST workbook timestamp or offset ISO instant"
        ) from exc


def normalize(value: str) -> str:
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", value).casefold()))


def contains_phrase(text: str, phrase: str) -> bool:
    return f" {normalize(phrase)} " in f" {normalize(text)} "


def mentioned_project_ids(question: str) -> frozenset[str]:
    return frozenset(re.findall(r"\bp\d{3,}\b", normalize(question)))


def detect_topics(question: str) -> tuple[str, ...]:
    return tuple(
        topic
        for topic, aliases in TOPIC_ALIASES.items()
        if any(contains_phrase(question, alias) for alias in aliases)
    )


def exact_topic(value: str) -> str | None:
    matches = [
        topic
        for topic, aliases in TOPIC_ALIASES.items()
        if normalize(value) in {normalize(alias) for alias in aliases}
    ]
    return matches[0] if len(matches) == 1 else None
