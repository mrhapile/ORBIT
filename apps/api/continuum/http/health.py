"""Health endpoints. Readiness is intentionally disabled until G1 validates a snapshot."""

from fastapi import APIRouter, Response, status

router = APIRouter(tags=["health"])


@router.get("/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", responses={503: {"description": "Snapshot unavailable"}})
def ready(response: Response) -> dict[str, str]:
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "unavailable", "reason": "snapshot_validation_pending"}
