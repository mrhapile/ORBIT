"""Source time conversion; ISO local timestamps are in Asia/Kolkata."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from continuum.domain.records import SourceRow

IST = ZoneInfo("Asia/Kolkata")


def timestamp(row: SourceRow, field: str) -> int:
    raw = row.text(field)
    try:
        parsed = datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
        if parsed.strftime("%Y-%m-%d %H:%M:%S") != raw:
            raise ValueError("noncanonical timestamp")
    except ValueError as exc:
        raise row.error(field, "expected YYYY-MM-DD HH:MM:SS in IST") from exc
    return int(parsed.replace(tzinfo=IST).timestamp())


def validate_date(row: SourceRow, field: str) -> None:
    raw = row.text(field)
    try:
        if date.fromisoformat(raw).isoformat() != raw:
            raise ValueError("noncanonical date")
    except ValueError as exc:
        raise row.error(field, "expected YYYY-MM-DD") from exc
