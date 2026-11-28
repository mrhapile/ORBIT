"""Source integration boundary."""

from pathlib import Path
from typing import Protocol

from continuum.domain.records import SourceBatch


class SourceConnector(Protocol):
    def read(self, source: Path) -> SourceBatch:
        """Return canonical rows from a consistent source snapshot."""
        ...
