"""Authenticated connector endpoints; provider-specific Lax transaction cookies."""

import logging
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from continuum.application.live_connectors import ConnectorError, ConnectorService
from continuum.config import Settings
from continuum.http.dependencies import SESSION_COOKIE, authenticated, session_service

router = APIRouter(tags=["connectors"])
TRANSACTION_COOKIE = "continuum_gmail_transaction"
LOGGER = logging.getLogger("continuum.connectors")
Provider = Literal["gmail", "slack", "jira"]


def transaction_cookie(provider: Provider) -> str:
    return f"continuum_{provider}_transaction"


def callback_path(provider: Provider) -> str:
    return f"/api/v1/connectors/{provider}/callback"


def connection_origin(request: Request, provider: Provider) -> str | None:
    settings: Settings = request.app.state.settings
    config = {"gmail": settings.gmail, "slack": settings.slack, "jira": settings.jira}[provider]
    if config is None:
        return None
    parsed = urlsplit(config.redirect_uri)
    return f"{parsed.scheme}://{parsed.netloc}"


class ConnectorStatus(BaseModel):
    provider: Provider
    configured: bool
    account: str | None = None
    origin: str | None = None


class AuthorizationStart(BaseModel):
    authorization_url: str


def service(request: Request) -> ConnectorService:
    result: ConnectorService = request.app.state.connectors
    return result


def session(request: Request) -> str:
    principal = authenticated(request)
    if principal.role not in {"Staff", "Manager"}:
        raise HTTPException(403, "Connectors are not available for this account.")
    token = request.cookies.get(SESSION_COOKIE)
    if token is None:
        raise HTTPException(401, "Authentication required.")
    return token


@router.get("/connectors/{provider}", response_model=ConnectorStatus)
def status(provider: Provider, request: Request) -> ConnectorStatus:
    token = session(request)
    connectors = service(request)
    return ConnectorStatus(
        provider=provider,
        configured=provider in connectors.providers,
        account=connectors.account(token, provider),
        origin=connection_origin(request, provider),
    )


@router.post("/connectors/{provider}/start", response_model=AuthorizationStart)
def start(provider: Provider, request: Request, response: Response) -> AuthorizationStart:
    token = session(request)
    connectors = service(request)
    if provider not in connectors.providers:
        raise HTTPException(503, "Connector is not configured.")
    if request.headers.get("origin") != connection_origin(request, provider):
        raise HTTPException(409, "Use the configured connector origin.")
    try:
        url, browser = connectors.start(token, provider)
    except ConnectorError:
        raise HTTPException(429, "Try again later.") from None
    response.set_cookie(
        transaction_cookie(provider),
        browser,
        max_age=300,
        httponly=True,
        secure=session_service(request).settings.secure_cookie,
        samesite="lax",
        path=callback_path(provider),
    )
    return AuthorizationStart(authorization_url=url)


@router.get("/connectors/{provider}/callback", include_in_schema=False)
def callback(provider: Provider, request: Request) -> Response:
    sessions = session_service(request)
    browser = request.cookies.get(transaction_cookie(provider), "")
    state = request.query_params.get("state", "")
    code = request.query_params.get("code", "")
    result = "failed"
    reason = "invalid_callback_parameters"
    if (
        len(browser) == 43
        and browser.isascii()
        and len(state) == 43
        and state.isascii()
        and len(code) <= 4096
        and code.isascii()
        and len(request.query_params.getlist("state")) == 1
        and len(request.query_params.getlist("code")) <= 1
    ):
        try:
            service(request).complete(
                provider,
                browser,
                state,
                code if "error" not in request.query_params else "",
                lambda token: sessions.authenticate(token) is not None,
            )
            result = "connected"
        except ConnectorError as exc:
            reason = exc.reason
    if result == "failed":
        LOGGER.warning("provider=%s authorization_failed reason=%s", provider, reason)
    suffix = "" if provider == "gmail" else f"&provider={provider}"
    response = RedirectResponse(f"/app?connector={result}{suffix}#connectors", status_code=303)
    response.delete_cookie(
        transaction_cookie(provider),
        path=callback_path(provider),
        secure=sessions.settings.secure_cookie,
        httponly=True,
        samesite="lax",
    )
    return response


@router.delete("/connectors/{provider}", status_code=204)
def disconnect(provider: Provider, request: Request) -> Response:
    service(request).disconnect(session(request), provider)
    return Response(status_code=204)
