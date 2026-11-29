"""Bounded, selected-resource reads. No refresh tokens or automatic evidence promotion."""

import hashlib
import json
import re
import ssl
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import cast
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener
from uuid import UUID

import certifi

from continuum.adapters.connectors.gmail_sync import SAFE_ID, _header, normalize_message
from continuum.adapters.local_model import NoRedirect
from continuum.application.live_connectors import ConnectorError, Grant
from continuum.application.operations.connector_ports import OperationalBatch
from continuum.application.operations.importing import classify_statement
from continuum.domain.operations.models import EvidenceRecord

MAX_RECORDS = 100


class SelectedSourceReader:
    def __init__(self, provider: str):
        self.provider = provider

    def _json(self, url: str, token: str) -> dict[str, object]:
        context = ssl.create_default_context(cafile=certifi.where())
        request = Request(
            url, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}
        )
        try:
            with build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoRedirect()).open(
                request, timeout=5
            ) as response:
                raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ConnectorError("response_too_large")
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError()
            if value.get("ok") is False:
                reason = (
                    "additional_scopes_required"
                    if value.get("error") == "missing_scope"
                    else "provider_read_failed"
                )
                raise ConnectorError(reason)
            return cast(dict[str, object], value)
        except HTTPError as exc:
            exc.close()
            if exc.code in {401, 403}:
                raise ConnectorError("provider_authorization_expired") from None
            if exc.code == 429:
                raise ConnectorError("provider_rate_limited") from None
            raise ConnectorError("provider_read_failed") from None
        except (ValueError, OSError):
            raise ConnectorError("provider_read_failed") from None

    def read(
        self, grant: Grant, selection: str, check_active: Callable[[], None]
    ) -> OperationalBatch:
        deadline = time.monotonic() + 25

        def fetch(url: str) -> dict[str, object]:
            check_active()
            if time.monotonic() > deadline:
                raise ConnectorError("sync_deadline")
            return self._json(url, grant.access_token)

        records: list[EvidenceRecord] = []
        cursor: str | None = None
        limited = False
        if self.provider == "gmail":
            root = "https://gmail.googleapis.com/gmail/v1/users/me"
            labels = fetch(root + "/labels").get("labels", [])
            if not isinstance(labels, list):
                raise ConnectorError("invalid_source")
            ids = [
                r.get("id")
                for r in labels
                if isinstance(r, dict) and r.get("type") == "user" and r.get("name") == selection
            ]
            if len(ids) != 1 or not isinstance(ids[0], str) or not SAFE_ID.fullmatch(ids[0]):
                raise ConnectorError("selected_label_unavailable")
            label = ids[0]
            for _ in range(3):
                query = {"labelIds": label, "maxResults": "20", "includeSpamTrash": "false"}
                if cursor:
                    query["pageToken"] = cursor
                page = fetch(root + "/messages?" + urlencode(query))
                items = page.get("messages", [])
                if not isinstance(items, list):
                    raise ConnectorError("provider_read_failed")
                for item in items[:20]:
                    key = item.get("id") if isinstance(item, dict) else None
                    if not isinstance(key, str) or not SAFE_ID.fullmatch(key):
                        continue
                    raw = fetch(root + f"/messages/{key}?format=full")
                    normalized = normalize_message(raw, key, label)
                    if normalized:
                        payload = raw.get("payload", {})
                        records.append(
                            EvidenceRecord(
                                source_id="",
                                external_id=key,
                                title=normalized.title,
                                content=normalized.text,
                                occurred_at=normalized.occurred_at,
                                evidence_class=classify_statement(normalized.text),  # type: ignore[arg-type]
                                metadata={
                                    "thread_id": str(raw.get("threadId", "")),
                                    "sender": _header(payload, "from")
                                    if isinstance(payload, dict)
                                    else "",
                                    "selection": selection,
                                    "truncated": normalized.truncated,
                                },
                            )
                        )
                next_page = page.get("nextPageToken")
                cursor = (
                    next_page if isinstance(next_page, str) and len(next_page) <= 2048 else None
                )
                if not cursor:
                    break
            limited = cursor is not None
        elif self.provider == "slack":
            if not re.fullmatch(r"C[A-Z0-9]{1,30}", selection):
                raise ConnectorError("public_channel_required")
            root = "https://slack.com/api/"
            info = fetch(root + "conversations.info?" + urlencode({"channel": selection})).get(
                "channel"
            )
            if not isinstance(info, dict) or info.get("is_private") or not info.get("is_member"):
                raise ConnectorError("selected_channel_unavailable")
            for _ in range(3):
                query = {"channel": selection, "limit": "15"}
                if cursor:
                    query["cursor"] = cursor
                page = fetch(root + "conversations.history?" + urlencode(query))
                items = page.get("messages", [])
                if not isinstance(items, list):
                    raise ConnectorError("provider_read_failed")
                for item in items[:15]:
                    if not isinstance(item, dict) or not isinstance(item.get("text"), str):
                        continue
                    stamp = str(item.get("ts", ""))
                    if not re.fullmatch(r"\d{9,12}\.\d{1,6}", stamp):
                        continue
                    body = str(item["text"])[:10000]
                    records.append(
                        EvidenceRecord(
                            source_id="",
                            external_id=f"{selection}:{stamp}",
                            title=f"Channel {selection}",
                            content=body,
                            occurred_at=datetime.fromtimestamp(float(stamp), UTC),
                            evidence_class=classify_statement(body),  # type: ignore[arg-type]
                            metadata={
                                "actor_external_id": str(item.get("user", "")),
                                "thread_ts": str(item.get("thread_ts", stamp)),
                                "channel": selection,
                            },
                        )
                    )
                metadata = page.get("response_metadata", {})
                next_page = metadata.get("next_cursor") if isinstance(metadata, dict) else None
                cursor = (
                    next_page
                    if isinstance(next_page, str) and next_page and len(next_page) <= 2048
                    else None
                )
                if not cursor:
                    break
            limited = cursor is not None
        elif self.provider == "jira":
            if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,30}", selection) or grant.resource_id is None:
                raise ConnectorError("selected_project_required")
            try:
                cloud = str(UUID(grant.resource_id))
            except ValueError:
                raise ConnectorError("invalid_site") from None
            root = f"https://api.atlassian.com/ex/jira/{cloud}/rest/api/3"
            for _ in range(3):
                query = {
                    "jql": f'project = "{selection}" ORDER BY key',
                    "maxResults": "15",
                    "fields": "summary,status,created,updated,assignee,reporter,duedate,issuelinks",
                }
                if cursor:
                    query["nextPageToken"] = cursor
                page = fetch(root + "/search/jql?" + urlencode(query))
                issues = page.get("issues", [])
                if not isinstance(issues, list):
                    raise ConnectorError("provider_read_failed")
                for issue in issues[:15]:
                    if not isinstance(issue, dict) or not re.fullmatch(
                        r"\d{1,30}", str(issue.get("id", ""))
                    ):
                        continue
                    key, issue_id = str(issue.get("key", "")), str(issue["id"])
                    if not key.startswith(selection + "-"):
                        continue
                    fields = issue.get("fields", {})
                    fields = fields if isinstance(fields, dict) else {}
                    histories = fetch(root + f"/issue/{issue_id}/changelog?maxResults=100")
                    comments = fetch(root + f"/issue/{issue_id}/comment?maxResults=20")
                    payload = {
                        "fields": fields,
                        "changelog": histories.get("values", []),
                        "comments": comments.get("comments", []),
                    }
                    body = json.dumps(payload, ensure_ascii=False)[:10000]
                    records.append(
                        EvidenceRecord(
                            source_id="",
                            external_id=key,
                            title=str(fields.get("summary", key))[:500],
                            content=body,
                            evidence_class="reported",
                            metadata={
                                "issue_id": issue_id,
                                "project": selection,
                                "history_limited": not bool(histories.get("isLast", False)),
                                "status_is_not_complete_lifecycle": True,
                            },
                        )
                    )
                next_page = page.get("nextPageToken")
                cursor = (
                    next_page if isinstance(next_page, str) and len(next_page) <= 2048 else None
                )
                if not cursor:
                    break
            limited = cursor is not None
        else:
            raise ConnectorError("provider_unavailable")
        check_active()
        for record in records:
            record.content_hash = hashlib.sha256(record.content.encode()).hexdigest()
        return OperationalBatch(tuple(records[:MAX_RECORDS]), limited, cursor)
