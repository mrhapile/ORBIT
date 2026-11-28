"""Explicit Gmail label read: limited, plaintext, and transient."""

import base64
import binascii
import json
import re
import ssl
import time
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener

import certifi

from continuum.adapters.local_model import NoRedirect
from continuum.application.connected_evidence import (
    MAX_RECORDS,
    MAX_TEXT,
    ConnectedBatch,
    ConnectedRecord,
)
from continuum.application.live_connectors import ConnectorError, Grant

ROOT = "https://gmail.googleapis.com/gmail/v1/users/me"
SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
MAX_RESPONSE = 512 * 1024
MAX_PARTS = 100


def _plain(value: str, limit: int) -> str:
    clean = "".join(ch for ch in value if ch.isprintable() or ch in "\n\t")
    return clean.strip()[:limit]


def _header(payload: dict[str, object], name: str) -> str:
    headers = payload.get("headers")
    if not isinstance(headers, list):
        return ""
    for item in headers[:100]:
        if isinstance(item, dict) and str(item.get("name", "")).lower() == name:
            value = item.get("value")
            if isinstance(value, str):
                return value
    return ""


def _text_parts(payload: dict[str, object]) -> tuple[str, bool]:
    stack: list[tuple[dict[str, object], int]] = [(payload, 0)]
    parts: list[str] = []
    visited = 0
    size = 0
    truncated = False
    while stack:
        part, depth = stack.pop()
        visited += 1
        if visited > MAX_PARTS or depth > 12:
            truncated = True
            break
        if part.get("filename") or _header(part, "content-disposition").lower().startswith(
            "attachment"
        ):
            continue
        mime = part.get("mimeType")
        children = part.get("parts")
        if isinstance(mime, str) and mime.startswith("multipart/") and isinstance(children, list):
            if len(children) > MAX_PARTS:
                truncated = True
            stack.extend(
                (child, depth + 1)
                for child in reversed(children[:MAX_PARTS])
                if isinstance(child, dict)
            )
        elif mime == "text/plain":
            body = part.get("body")
            data = (
                body.get("data")
                if isinstance(body, dict) and not body.get("attachmentId")
                else None
            )
            if not isinstance(data, str):
                continue
            try:
                raw = base64.b64decode(data + "=" * (-len(data) % 4), altchars=b"-_", validate=True)
            except (ValueError, binascii.Error):
                continue
            value = raw.decode("utf-8", errors="replace")
            cleaned = _plain(value, MAX_TEXT + 1)
            remaining = MAX_TEXT - size - (1 if parts else 0)
            if remaining <= 0:
                truncated = True
                break
            if len(cleaned) > remaining:
                truncated = True
            if cleaned:
                parts.append(cleaned[:remaining])
                size += len(parts[-1]) + (1 if len(parts) > 1 else 0)
    return "\n".join(parts), truncated


def normalize_message(message: object, source_id: str, label: str) -> ConnectedRecord | None:
    if not isinstance(message, dict) or message.get("id") != source_id:
        return None
    labels = message.get("labelIds")
    if (
        not isinstance(labels, list)
        or label not in labels
        or any(value in labels for value in ("SPAM", "TRASH", "DRAFT"))
    ):
        return None
    stamp, payload = message.get("internalDate"), message.get("payload")
    if (
        not isinstance(stamp, str)
        or not stamp.isascii()
        or not stamp.isdigit()
        or not isinstance(payload, dict)
    ):
        return None
    try:
        occurred = datetime.fromtimestamp(int(stamp) / 1000, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None
    body, truncated = _text_parts(payload)
    if not body:
        return None
    title = _plain(_header(payload, "subject"), 300) or "(No subject)"
    return ConnectedRecord(source_id, occurred, title, body, truncated)


class GmailRecordReader:
    def read(
        self, grant: Grant, selection: str, check_active: Callable[[], None]
    ) -> ConnectedBatch:
        deadline = time.monotonic() + 25
        headers = {"Authorization": f"Bearer {grant.access_token}", "Accept": "application/json"}

        def fetch(path: str) -> dict[str, object]:
            check_active()
            if time.monotonic() >= deadline:
                raise ConnectorError("sync_deadline")
            return self._json(Request(ROOT + path, headers=headers))

        try:
            labels = fetch("/labels").get("labels")
            if not isinstance(labels, list):
                raise ConnectorError("gmail_labels_invalid")
            matching = [
                item.get("id")
                for item in labels
                if isinstance(item, dict)
                and item.get("type") == "user"
                and item.get("name") == selection
            ]
            if (
                len(matching) != 1
                or not isinstance(matching[0], str)
                or not SAFE_ID.fullmatch(matching[0])
            ):
                raise ConnectorError("gmail_label_not_found")
            label_id = matching[0]
            page = fetch(
                "/messages?"
                + urlencode(
                    {"labelIds": label_id, "maxResults": MAX_RECORDS, "includeSpamTrash": "false"}
                )
            )
            messages = page.get("messages", [])
            if not isinstance(messages, list):
                raise ConnectorError("gmail_messages_invalid")
            limited = bool(page.get("nextPageToken")) or len(messages) > MAX_RECORDS
            seen: set[str] = set()
            scanned = skipped = 0
            records: list[ConnectedRecord] = []
            for item in messages[:MAX_RECORDS]:
                source_id = item.get("id") if isinstance(item, dict) else None
                if (
                    not isinstance(source_id, str)
                    or not SAFE_ID.fullmatch(source_id)
                    or source_id in seen
                ):
                    continue
                seen.add(source_id)
                scanned += 1
                try:
                    detail = fetch(
                        f"/messages/{source_id}?format=full&fields=id,labelIds,internalDate,payload"
                    )
                    record = normalize_message(detail, source_id, label_id)
                except HTTPError as exc:
                    exc.close()
                    if exc.code != 404:
                        raise
                    record = None
                except ConnectorError as exc:
                    if exc.reason == "sync_deadline":
                        scanned -= 1
                        limited = True
                        break
                    if exc.reason != "gmail_response_too_large":
                        raise
                    record = None
                if record is None:
                    skipped += 1
                else:
                    records.append(record)
            return ConnectedBatch(tuple(records), scanned, skipped, limited)
        except HTTPError as exc:
            exc.close()
            if exc.code == 401:
                raise ConnectorError("provider_authorization_expired") from None
            raise ConnectorError(f"gmail_sync_http_{exc.code}") from None
        except (OSError, ValueError, TypeError):
            raise ConnectorError("gmail_sync_transport_or_response_failure") from None

    def _json(self, request: Request) -> dict[str, object]:
        context = ssl.create_default_context(cafile=certifi.where())
        with build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect()).open(
            request, timeout=5
        ) as response:
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ConnectorError("gmail_response_too_large")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ConnectorError("gmail_sync_invalid_response")
        return dict(data)
