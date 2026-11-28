"""Session API; the browser supplies credentials, never an authorization role."""

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from continuum.application.sessions import InvalidCredentials, RateLimited
from continuum.http.dependencies import SESSION_COOKIE, check_origin, session_service

router = APIRouter(tags=["session"])


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=32)
    password: SecretStr = Field(min_length=1, max_length=128)


class SessionResponse(BaseModel):
    username: str
    role: str


@router.post("/session", response_model=SessionResponse)
def start_session(payload: LoginRequest, request: Request, response: Response) -> SessionResponse:
    service = session_service(request)
    check_origin(request, service, required=True)
    remote = request.client.host if request.client else "unknown"
    try:
        session = service.sign_in(
            payload.username,
            payload.password.get_secret_value(),
            remote,
            request.cookies.get(SESSION_COOKIE),
        )
    except InvalidCredentials as exc:
        raise HTTPException(401, "Invalid credentials.") from exc
    except RateLimited as exc:
        raise HTTPException(429, "Too many requests.", headers={"Retry-After": "60"}) from exc
    response.set_cookie(
        SESSION_COOKIE,
        session.token,
        max_age=service.settings.ttl_seconds,
        httponly=True,
        secure=service.settings.secure_cookie,
        samesite="strict",
        path="/api/v1",
    )
    prior = request.cookies.get(SESSION_COOKIE)
    if prior:
        request.app.state.connectors.disconnect(prior)
    return SessionResponse(username=session.principal.username, role=session.principal.role)


@router.get("/session", response_model=SessionResponse)
def current_session(request: Request) -> SessionResponse:
    service = session_service(request)
    check_origin(request, service, required=False)
    principal = service.authenticate(request.cookies.get(SESSION_COOKIE))
    if principal is None:
        raise HTTPException(401, "Authentication required.")
    return SessionResponse(username=principal.username, role=principal.role)


@router.delete("/session", status_code=204)
def end_session(request: Request) -> Response:
    service = session_service(request)
    check_origin(request, service, required=True)
    service.revoke(request.cookies.get(SESSION_COOKIE))
    prior = request.cookies.get(SESSION_COOKIE)
    if prior:
        request.app.state.connectors.disconnect(prior)
    response = Response(status_code=204)
    response.delete_cookie(
        SESSION_COOKIE,
        path="/api/v1",
        secure=service.settings.secure_cookie,
        httponly=True,
        samesite="strict",
    )
    return response
