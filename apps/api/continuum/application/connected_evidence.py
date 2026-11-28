"""Ephemeral, unapproved connected evidence. Never joins the decision ledger."""

import re
from dataclasses import dataclass, field
from datetime import datetime

MAX_RECORDS = 20
MAX_TEXT = 6000
MAX_RESULTS = 10
STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "i",
        "in",
        "is",
        "it",
        "me",
        "of",
        "on",
        "or",
        "our",
        "s",
        "that",
        "the",
        "their",
        "this",
        "to",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
    }
)


@dataclass(frozen=True)
class ConnectedRecord:
    source_id: str
    occurred_at: datetime
    title: str = field(repr=False)
    text: str = field(repr=False)
    truncated: bool = False


@dataclass(frozen=True)
class ConnectedBatch:
    records: tuple[ConnectedRecord, ...] = field(repr=False)
    scanned: int
    skipped: int
    limited: bool


@dataclass(frozen=True)
class ConnectedHit:
    source_id: str
    occurred_at: datetime
    title: str = field(repr=False)
    excerpt: str = field(repr=False)
    truncated: bool
    matched_terms: int


@dataclass(frozen=True)
class ConnectedSearch:
    scanned: int
    skipped: int
    limited: bool
    hits: tuple[ConnectedHit, ...] = field(repr=False)


def terms(text: str) -> frozenset[str]:
    return frozenset(
        token
        for token in re.findall(r"[^\W_]+", text.casefold())
        if len(token) >= 2 and token not in STOP_WORDS
    )


def search_batch(batch: ConnectedBatch, query: str, as_of: datetime) -> tuple[ConnectedHit, ...]:
    """Build a transient lexical index; no model, embeddings, or persistence."""
    requested = terms(query)
    if not requested:
        return ()
    candidates: list[tuple[int, ConnectedRecord]] = []
    for record in batch.records:
        if record.occurred_at > as_of:
            continue
        score = len(requested & terms(f"{record.title} {record.text}"))
        if score:
            candidates.append((score, record))
    candidates.sort(
        key=lambda item: (item[0], item[1].occurred_at, item[1].source_id), reverse=True
    )
    hits: list[ConnectedHit] = []
    for score, record in candidates[:MAX_RESULTS]:
        # Show a bounded exact excerpt around the first matching word rather than
        # inventing a summary. Only the selected user's browser sees these excerpts.
        start = 0
        for match in re.finditer(r"[^\W_]+", record.text):
            if match.group().casefold() in requested:
                start = max(0, match.start() - 100)
                break
        end = min(len(record.text), start + 1200)
        hits.append(
            ConnectedHit(
                record.source_id,
                record.occurred_at,
                record.title,
                record.text[start:end],
                record.truncated or start > 0 or end < len(record.text),
                score,
            )
        )
    return tuple(hits)
