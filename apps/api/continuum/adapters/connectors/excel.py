"""Read the participant workbook without executing formulas or resolving external links."""

import hashlib
from collections.abc import Iterable
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from continuum.domain.records import SCHEMAS, Cell, IngestionError, SourceBatch, SourceRow

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_EXPANDED_BYTES = 50 * 1024 * 1024
MAX_ROWS = 10_000
MAX_COLUMNS = 64
MAX_CELL_LENGTH = 32_000


def _cell(value: object, sheet: str, row: int) -> Cell:
    if value is None:
        return None
    if isinstance(value, str) and len(value) <= MAX_CELL_LENGTH:
        return value
    if type(value) is int:
        return value
    raise IngestionError(f"{sheet}!{row}: unsupported or oversized cell")


class ExcelConnector:
    def read(self, source: Path) -> SourceBatch:
        if source.suffix.lower() != ".xlsx":
            raise IngestionError("Excel connector requires an .xlsx file")
        try:
            with source.open("rb") as stream:
                payload = stream.read(MAX_FILE_BYTES + 1)
            if len(payload) > MAX_FILE_BYTES:
                raise IngestionError("Workbook exceeds compressed size limit")
            with ZipFile(BytesIO(payload)) as archive:
                if sum(item.file_size for item in archive.infolist()) > MAX_EXPANDED_BYTES:
                    raise IngestionError("Workbook exceeds expanded size limit")
            workbook = load_workbook(
                BytesIO(payload), read_only=True, data_only=False, keep_links=False
            )
        except (OSError, BadZipFile, InvalidFileException, KeyError) as exc:
            raise IngestionError("Unable to open workbook") from exc
        try:
            missing = (set(SCHEMAS) | {"Readme"}) - set(workbook.sheetnames)
            if missing:
                raise IngestionError(f"Missing worksheets: {', '.join(sorted(missing))}")
            rows = {}
            for name, headers in SCHEMAS.items():
                sheet = workbook[name]
                # Some source sheets omit dimensions in the XML.
                sheet.reset_dimensions()
                iterator = iter(sheet.iter_rows())
                first = next(iterator, ())
                actual = tuple(cell.value for cell in first)
                if len(actual) > MAX_COLUMNS or len(set(actual)) != len(actual):
                    raise IngestionError(f"{name}!1: duplicate or excessive headers")
                if set(actual) != set(headers):
                    raise IngestionError(f"{name}!1: unexpected schema; expected {headers}")
                positions = [actual.index(field) for field in headers]
                records = []
                for number, cells in enumerate(iterator, 2):
                    if number > MAX_ROWS + 1 or len(cells) > MAX_COLUMNS:
                        raise IngestionError(f"{name}!{number}: worksheet size limit exceeded")
                    if all(cell.value is None for cell in cells):
                        continue
                    if any(cell.data_type == "f" for cell in cells):
                        raise IngestionError(f"{name}!{number}: formulas are not source literals")
                    if any(cell.value is not None for cell in cells[len(actual) :]):
                        raise IngestionError(f"{name}!{number}: values outside the source schema")
                    values = {
                        field: _cell(
                            cells[index].value if index < len(cells) else None, name, number
                        )
                        for field, index in zip(headers, positions, strict=True)
                    }
                    records.append(SourceRow(name, number, values))
                rows[name] = tuple(records)
            readme = workbook["Readme"]
            readme.reset_dimensions()
            self._validate_readme(readme.values, rows)
            return SourceBatch("excel", hashlib.sha256(payload).hexdigest(), rows)
        finally:
            workbook.close()

    @staticmethod
    def _validate_readme(
        rows: Iterable[tuple[object, ...]], tables: dict[str, tuple[SourceRow, ...]]
    ) -> None:
        # Workbook metadata is intentionally separate from runtime evidence.
        manifest: dict[str, int] = {}
        for number, row in enumerate(rows, 1):
            if number > MAX_ROWS + 1 or len(row) > MAX_COLUMNS:
                raise IngestionError("Readme: worksheet size limit exceeded")
            if len(row) < 2:
                continue
            name, count = row[:2]
            if isinstance(name, str) and name in SCHEMAS:
                if type(count) is not int or name in manifest:
                    raise IngestionError(f"Readme: invalid count for {name}")
                manifest[name] = count
        for name, records in tables.items():
            if manifest.get(name) != len(records):
                raise IngestionError(f"Readme: row-count mismatch for {name}")
