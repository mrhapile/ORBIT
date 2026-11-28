"""Health endpoints with read-only snapshot verification."""

import sqlite3

from fastapi import APIRouter, Request, Response, status

from continuum.adapters.persistence.snapshot import inspect_snapshot
from continuum.config import Settings

router = APIRouter(tags=["health"])


@router.get("/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", responses={503: {"description": "Snapshot unavailable"}})
def ready(request: Request, response: Response) -> dict[str, str]:
    settings: Settings = request.app.state.settings
    response.headers["Cache-Control"] = "no-store"
    try:
        inspect_snapshot(settings.snapshot)
    except (OSError, sqlite3.Error, ValueError):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "reason": "snapshot_unavailable"}
    return {"status": "ready"}
