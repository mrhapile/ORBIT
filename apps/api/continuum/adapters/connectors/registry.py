"""Resolve configured connector names at the composition boundary."""

from continuum.adapters.connectors.excel import ExcelConnector
from continuum.application.ports import SourceConnector
from continuum.domain.records import IngestionError


def get_connector(name: str) -> SourceConnector:
    if name == "excel":
        return ExcelConnector()
    raise IngestionError(f"Unknown source connector: {name}")
