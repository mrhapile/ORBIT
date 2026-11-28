"""Server-side authentication and request-origin validation."""

from fastapi import HTTPException, Request

from continuum.application.sessions import RateLimited, SessionService
from continuum.domain.identity import Principal

SESSION_COOKIE = "continuum_session"


def session_service(request: Request) -> SessionService:
    service: SessionService | None = request.app.state.sessions
    if service is None:
        raise HTTPException(503, "Authentication is unavailable.")
    return service


def check_origin(request: Request, service: SessionService, *, required: bool) -> None:
    origin = request.headers.get("origin")
    if (required or origin is not None) and origin not in service.settings.origins:
        raise HTTPException(403, "Request origin is not allowed.")


def authenticated(request: Request) -> Principal:
    service = session_service(request)
    check_origin(request, service, required=request.method not in {"GET", "HEAD"})
    principal = service.authenticate(request.cookies.get(SESSION_COOKIE))
    if principal is None:
        raise HTTPException(401, "Authentication required.")
    try:
        service.check_request(principal)
    except RateLimited as exc:
        raise HTTPException(429, "Too many requests.", headers={"Retry-After": "60"}) from exc
    return principal
