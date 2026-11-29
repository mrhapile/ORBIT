"""Selected-source readers are separate from OAuth and canonical workbook ports."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from continuum.application.live_connectors import Grant
from continuum.domain.operations.models import EvidenceRecord


@dataclass(frozen=True)
class OperationalBatch:
    records: tuple[EvidenceRecord, ...]
    limited: bool
    cursor: str | None = None


class OperationalReader(Protocol):
    def read(
        self, grant: Grant, selection: str, check_active: Callable[[], None]
    ) -> OperationalBatch: ...
