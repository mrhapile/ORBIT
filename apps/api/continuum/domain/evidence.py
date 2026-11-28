"""Explicit source-reference checks shared by authorized read surfaces."""

import re

SOURCE_REFERENCE = re.compile(r"\b[DMNTPU]\d{3,}\b", re.IGNORECASE)


def references_visible(text: str, visible_ids: frozenset[str]) -> bool:
    return all(reference.upper() in visible_ids for reference in SOURCE_REFERENCE.findall(text))
