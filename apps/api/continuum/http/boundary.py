"""Bounded API bodies, private responses and content-free request telemetry."""

import logging
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

LOGGER = logging.getLogger("continuum.requests")
MAX_BODY_BYTES = 16 * 1024
STATIC_ROUTES = frozenset(
    {
        "/api/v1/live",
        "/api/v1/ready",
        "/api/v1/session",
        "/api/v1/query",
        "/api/v1/chat",
        "/api/v1/chat/capabilities",
        "/api/v1/projects",
        "/api/v1/decisions",
        "/api/v1/history",
        "/api/v1/connectors/gmail",
        "/api/v1/connectors/gmail/start",
        "/api/v1/connectors/gmail/callback",
        "/api/v1/connectors/gmail/search",
        "/api/v1/connectors/slack",
        "/api/v1/connectors/slack/start",
        "/api/v1/connectors/slack/callback",
        "/api/v1/connectors/jira",
        "/api/v1/connectors/jira/start",
        "/api/v1/connectors/jira/callback",
    }
)


def route_label(path: str) -> str:
    if path in STATIC_ROUTES:
        return path
    for prefix, parameter in (
        ("/api/v1/sources/", "source_id"),
        ("/api/v1/graph/", "project_id"),
    ):
        if path.startswith(prefix) and path[len(prefix) :] and "/" not in path[len(prefix) :]:
            return f"{prefix}{{{parameter}}}"
    return "unmatched"


class ApiBoundaryMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not (
            scope["path"] == "/api/v1" or scope["path"].startswith("/api/v1/")
        ):
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex
        start = time.monotonic()
        outcome = 500
        response_started = False

        async def safe_send(message: Message) -> None:
            nonlocal outcome, response_started
            if message["type"] == "http.response.start":
                response_started = True
                outcome = message["status"]
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "private, no-store"
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["X-Frame-Options"] = "DENY"
                headers["X-Request-ID"] = request_id
            await send(message)

        try:
            if scope["method"] in {"POST", "PUT", "PATCH", "DELETE"}:
                body = bytearray()
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    body.extend(message.get("body", b""))
                    limit = (
                        6 * 1024 * 1024
                        if scope["path"].startswith("/api/v1/operations/organizations/")
                        and scope["path"].endswith(
                            ("/imports/file", "/imports/preview", "/structure/import")
                        )
                        else (
                            64 * 1024
                            if scope["path"].startswith("/api/v1/operations/")
                            else MAX_BODY_BYTES
                        )
                    )
                    if len(body) > limit:
                        await JSONResponse(
                            {"detail": "Request body is too large."}, status_code=413
                        )(scope, receive, safe_send)
                        return
                    if not message.get("more_body", False):
                        break
                consumed = False

                async def replay() -> Message:
                    nonlocal consumed
                    if not consumed:
                        consumed = True
                        return {"type": "http.request", "body": bytes(body), "more_body": False}
                    return await receive()

                await self.app(scope, replay, safe_send)
            else:
                await self.app(scope, receive, safe_send)
        except Exception:
            if response_started:
                raise
            LOGGER.error("request_id=%s unhandled_application_error", request_id)
            await JSONResponse({"detail": "Service unavailable."}, status_code=500)(
                scope, receive, safe_send
            )
        finally:
            LOGGER.info(
                "request_id=%s route=%s method=%s status=%d elapsed_ms=%.1f",
                request_id,
                route_label(scope["path"]),
                scope["method"],
                outcome,
                (time.monotonic() - start) * 1000,
            )
