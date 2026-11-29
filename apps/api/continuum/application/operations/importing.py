"""Bounded CSV/XLSX/JSON decoding into the operational import contract."""

import base64
import binascii
import csv
import io
import json
import zipfile
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from openpyxl import load_workbook
from pydantic import JsonValue

from continuum.domain.operations.models import (
    SOP,
    Activity,
    Alternative,
    Case,
    Dataset,
    Event,
    Model,
    Person,
)

MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_EXPANDED_BYTES = 32 * 1024 * 1024
MAX_ROWS = 50000


def _field_reader(
    mapping: dict[str, str],
) -> Callable[[dict[str, object], str, object], object]:
    def field(row: dict[str, object], name: str, default: object = None) -> object:
        return row.get(mapping.get(name, name), default)

    return field


def _row_attributes(
    row: dict[str, object],
    field: Callable[[dict[str, object], str, object], object],
    keys: tuple[str, ...],
) -> dict[str, JsonValue]:
    attrs: dict[str, JsonValue] = {}
    for key in keys:
        value = field(row, key, None)
        if value not in (None, ""):
            attrs[key] = str(value)
    return attrs


def _decode_sop_rows(
    sop_rows: list[dict[str, object]],
    process_id: str,
    mapping: dict[str, str],
) -> list[SOP]:
    if not sop_rows:
        return []
    field = _field_reader(mapping)
    routes: dict[str, list[dict[str, object]]] = {}
    for row in sop_rows:
        route_label = str(field(row, "route", "Standard") or "Standard")
        routes.setdefault(route_label, []).append(row)
    primary_name = next(
        (name for name in routes if name.strip().lower() == "standard"),
        next(iter(routes)),
    )
    ordered_route_names = [primary_name, *(name for name in routes if name != primary_name)]
    activities: dict[str, Activity] = {}
    route_paths: dict[str, list[str]] = {}
    route_authorizations: dict[str, str] = {}
    for route_name in ordered_route_names:
        ordered = sorted(
            routes[route_name],
            key=lambda row: float(str(field(row, "sequence", "0"))),
        )
        route_ids: list[str] = []
        explicit_auth: str | None = None
        for row in ordered:
            activity_id = str(field(row, "activity", ""))
            raw_control = field(row, "control", None)
            control = "false" if raw_control is None else str(raw_control).strip().lower()
            if control not in {
                "true",
                "false",
                "yes",
                "no",
                "1",
                "0",
                "mandatory",
                "required",
                "optional",
                "none",
                "",
            }:
                raise ValueError("Unrecognized control flag; provide an explicit mapping")
            is_control = control in {"true", "yes", "1", "mandatory"}
            is_required = is_control or raw_control is None or control not in {"optional", "none"}
            existing = activities.get(activity_id)
            if existing is None:
                activities[activity_id] = Activity(
                    id=activity_id,
                    name=activity_id,
                    required=is_required,
                    control=is_control,
                )
            else:
                existing.control = existing.control or is_control
                existing.required = existing.required or is_required
            route_ids.append(activity_id)
            auth_val = field(row, "authorization", None)
            if auth_val not in (None, "") and explicit_auth is None:
                explicit_auth = str(auth_val)
        route_paths[route_name] = route_ids
        if explicit_auth is not None:
            route_authorizations[route_name] = explicit_auth
        elif route_name.strip().lower() in {"approved alternative", "approved"}:
            route_authorizations[route_name] = "Approved"
        else:
            route_authorizations[route_name] = route_name
    alternatives = [
        Alternative(
            name=route_name,
            route=route_paths[route_name],
            authorization=route_authorizations[route_name],
        )
        for route_name in ordered_route_names
        if route_name != primary_name and route_paths[route_name]
    ]
    return [
        SOP(
            process_id=process_id,
            name=f"Imported {primary_name}",
            activities=list(activities.values()),
            route=route_paths[primary_name],
            alternatives=alternatives,
        )
    ]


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

    field = _field_reader(payload.mapping)

    cases: dict[str, Case] = {}
    for row in case_rows:
        key = str(field(row, "case_id", ""))
        opened = timestamp(field(row, "opened_at", None), payload.timezone)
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
            authorization=str(field(row, "route_authorization", None))
            if field(row, "route_authorization", None)
            else None,
            attributes=_row_attributes(
                row, field, ("priority", "complexity", "channel", "site")
            ),
        )
    events: list[Event] = []
    for index, row in enumerate(rows):
        key = str(field(row, "case_id", ""))
        if key not in cases:
            opened = timestamp(field(row, "opened_at", None), payload.timezone)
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
                authorization=str(field(row, "route_authorization", None))
                if field(row, "route_authorization", None)
                else None,
            )
        lifecycle = str(field(row, "lifecycle", "")).lower()
        if lifecycle not in {"start", "complete"}:
            raise ValueError("Lifecycle must be Start or Complete")
        attrs = _row_attributes(row, field, ("department", "system"))
        attrs["import_row"] = index + 2
        events.append(
            Event(
                source_id=payload.source_id,
                external_id=str(field(row, "event_id", "")),
                case_ids=[key],
                activity=str(field(row, "activity", "")),
                step_instance=str(field(row, "step_instance", "")),
                lifecycle=lifecycle,  # type: ignore[arg-type]
                occurred_at=timestamp(
                    field(row, "timestamp", field(row, "occurred_at", None)), payload.timezone
                ),
                actor_id=(
                    str(field(row, "actor_id", None)) if field(row, "actor_id", None) else None
                ),
                original_timezone=payload.timezone,
                source_record=json.dumps({"row": index + 2, "fields": row}, default=str),
                attributes=attrs,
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
    imported_sops = _decode_sop_rows(sop_rows, payload.process_id, payload.mapping)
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
