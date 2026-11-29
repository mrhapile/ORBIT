"""Bounded CSV/XLSX/JSON decoding into the operational import contract."""

import base64
import binascii
import csv
import io
import json
import zipfile
from datetime import datetime
from zoneinfo import ZoneInfo

from openpyxl import load_workbook
from pydantic import JsonValue

from continuum.domain.operations.models import SOP, Activity, Case, Dataset, Event, Model, Person

MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_EXPANDED_BYTES = 32 * 1024 * 1024
MAX_ROWS = 50000


class FileImport(Model):
    format: str
    content_base64: str
    source_id: str
    process_id: str
    timezone: str | None = None
    mapping: dict[str, str] = {}


def timestamp(value: object, timezone: str | None) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        instant = value
    else:
        instant = datetime.fromisoformat(str(value))
    if instant.tzinfo is None:
        if timezone is None:
            raise ValueError("Naive timestamps require an explicit import timezone")
        # Ambiguous and nonexistent wall times require explicit offsets.
        zone = ZoneInfo(timezone)
        first, second = instant.replace(tzinfo=zone, fold=0), instant.replace(tzinfo=zone, fold=1)
        if first.utcoffset() != second.utcoffset():
            raise ValueError("Ambiguous or nonexistent local time requires explicit offset")
        instant = first
    return instant


def decode_file(payload: FileImport) -> Dataset:
    if len(payload.content_base64) > MAX_FILE_BYTES * 4 // 3 + 8:
        raise ValueError("File exceeds import limit")
    try:
        raw = base64.b64decode(payload.content_base64, validate=True)
    except binascii.Error as exc:
        raise ValueError("Invalid file encoding") from exc
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError("File exceeds import limit")
    if payload.format == "json":
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("Dataset must be a JSON object")
        parsed["source_id"], parsed["process_id"] = payload.source_id, payload.process_id
        return Dataset.model_validate(parsed)
    rows: list[dict[str, object]] = []
    case_rows: list[dict[str, object]] = []
    employee_rows: list[dict[str, object]] = []
    sop_rows: list[dict[str, object]] = []
    if payload.format == "csv":
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        for index, row in enumerate(reader):
            if index >= MAX_ROWS:
                raise ValueError("Too many event rows")
            rows.append(dict(row))
    elif payload.format == "xlsx":
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if (
                len(archive.infolist()) > 1000
                or sum(i.file_size for i in archive.infolist()) > MAX_EXPANDED_BYTES
            ):
                raise ValueError("Expanded workbook exceeds import limit")
        workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True, keep_links=False)
        try:
            if "Event_Log" not in workbook.sheetnames or "Cases" not in workbook.sheetnames:
                raise ValueError("Workbook requires Cases and Event_Log worksheets")
            for name, destination in (
                ("Cases", case_rows),
                ("Event_Log", rows),
                ("Employees", employee_rows),
                ("SOP", sop_rows),
            ):
                if name not in workbook.sheetnames:
                    continue
                iterator = workbook[name].iter_rows(values_only=True)
                headers = [str(cell) for cell in next(iterator)]
                for index, values in enumerate(iterator):
                    if index >= MAX_ROWS:
                        raise ValueError("Too many worksheet rows")
                    destination.append(dict(zip(headers, values, strict=False)))
        finally:
            workbook.close()
    else:
        raise ValueError("Supported formats: json, csv, xlsx")

    def field(row: dict[str, object], name: str, default: object = None) -> object:
        return row.get(payload.mapping.get(name, name), default)

    cases: dict[str, Case] = {}
    for row in case_rows:
        key = str(field(row, "case_id", ""))
        opened = timestamp(field(row, "opened_at"), payload.timezone)
        if not key or opened is None:
            raise ValueError("Cases require case_id and opened_at")
        cases[key] = Case(
            source_id=payload.source_id,
            process_id=payload.process_id,
            external_id=key,
            opened_at=opened,
            status="complete"
            if str(field(row, "status", "open")).lower() in {"complete", "completed", "closed"}
            else "open",
            authorization=str(field(row, "route_authorization"))
            if field(row, "route_authorization")
            else None,
        )
    events: list[Event] = []
    for index, row in enumerate(rows):
        key = str(field(row, "case_id", ""))
        if key not in cases:
            opened = timestamp(field(row, "opened_at"), payload.timezone)
            if not key or opened is None:
                raise ValueError("CSV rows require case_id and explicit opened_at for each case")
            cases[key] = Case(
                source_id=payload.source_id,
                process_id=payload.process_id,
                external_id=key,
                opened_at=opened,
                status="complete"
                if str(field(row, "case_status", "open")).lower()
                in {"complete", "completed", "closed"}
                else "open",
                authorization=str(field(row, "route_authorization"))
                if field(row, "route_authorization")
                else None,
            )
        lifecycle = str(field(row, "lifecycle", "")).lower()
        if lifecycle not in {"start", "complete"}:
            raise ValueError("Lifecycle must be Start or Complete")
        events.append(
            Event(
                source_id=payload.source_id,
                external_id=str(field(row, "event_id", "")),
                case_ids=[key],
                activity=str(field(row, "activity", "")),
                step_instance=str(field(row, "step_instance", "")),
                lifecycle=lifecycle,  # type: ignore[arg-type]
                occurred_at=timestamp(
                    field(row, "timestamp", field(row, "occurred_at")), payload.timezone
                ),
                actor_id=str(field(row, "actor_id")) if field(row, "actor_id") else None,
                original_timezone=payload.timezone,
                source_record=json.dumps({"row": index + 2, "fields": row}, default=str),
                attributes={"import_row": index + 2},
            )
        )
    people = [
        Person(
            name=str(field(row, "name", field(row, "actor_id", ""))),
            external_id=str(field(row, "actor_id", "")),
            attributes={key: str(field(row, key, "")) for key in ("department", "role", "site")},
        )
        for row in employee_rows
    ]
    routes: dict[str, list[dict[str, object]]] = {}
    for row in sop_rows:
        routes.setdefault(str(field(row, "route", "standard")), []).append(row)
    imported_sops = []
    for route_name, route_rows in routes.items():
        ordered = sorted(route_rows, key=lambda row: float(str(field(row, "sequence", "0"))))
        activities: dict[str, Activity] = {}
        route_ids = []
        for row in ordered:
            activity_id = str(field(row, "activity", ""))
            control = str(field(row, "control", "false")).lower()
            if control not in {
                "true",
                "false",
                "yes",
                "no",
                "1",
                "0",
                "mandatory",
                "optional",
                "none",
                "",
            }:
                raise ValueError("Unrecognized control flag; provide an explicit mapping")
            activities[activity_id] = Activity(
                id=activity_id,
                name=activity_id,
                control=control in {"true", "yes", "1", "mandatory"},
            )
            route_ids.append(activity_id)
        imported_sops.append(
            SOP(
                process_id=payload.process_id,
                name=f"Imported {route_name}",
                activities=list(activities.values()),
                route=route_ids,
            )
        )
    return Dataset(
        people=people,
        sops=imported_sops,
        source_id=payload.source_id,
        process_id=payload.process_id,
        timezone=payload.timezone,
        cases=list(cases.values()),
        events=events,
    )


def classify_statement(text: str) -> str:
    normalized = text.lower().strip()
    if any(term in normalized for term in ("i will", "we will", "tomorrow", "plan to")):
        return "planned"
    if any(term in normalized for term in ("please approve", "could you", "request approval")):
        return "requested"
    if any(
        term in normalized for term in ("i approved", "we approved", "i completed", "yesterday")
    ):
        return "reported"
    return "unknown"


def validate_extraction(
    proposal: dict[str, JsonValue],
    allowed_activities: set[str],
    authorized_evidence: set[str],
    known_people: set[str],
) -> dict[str, JsonValue]:
    required = {"activity", "evidence_id", "actor_id", "evidence_class", "supporting_span"}
    if set(proposal) != required:
        raise ValueError("Invalid structured extraction fields")
    if (
        proposal["activity"] not in allowed_activities
        or proposal["evidence_id"] not in authorized_evidence
    ):
        raise ValueError("Unsupported activity or evidence")
    if proposal["actor_id"] is not None and proposal["actor_id"] not in known_people:
        raise ValueError("Unknown actor")
    if proposal["evidence_class"] not in {
        "reported",
        "planned",
        "requested",
        "inferred",
        "unknown",
    }:
        raise ValueError("Extraction cannot establish observed facts")
    if not isinstance(proposal["supporting_span"], str) or not proposal["supporting_span"]:
        raise ValueError("Supporting text span is required")
    return proposal
