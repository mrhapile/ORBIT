"""Authenticated connector endpoints; Google callback uses a separate Lax transaction cookie."""

import logging
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from continuum.adapters.connectors.gmail import CALLBACK
from continuum.application.live_connectors import ConnectorError, ConnectorService
from continuum.http.dependencies import SESSION_COOKIE, authenticated, session_service

router = APIRouter(tags=["connectors"])
TRANSACTION_COOKIE = "continuum_gmail_transaction"
LOGGER = logging.getLogger("continuum.connectors")


class ConnectorStatus(BaseModel):
    provider: Literal["gmail"] = "gmail"
    configured: bool
    account: str | None = None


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


@router.get("/connectors/gmail", response_model=ConnectorStatus)
def status(request: Request) -> ConnectorStatus:
    token = session(request)
    connectors = service(request)
    return ConnectorStatus(
        configured="gmail" in connectors.providers, account=connectors.account(token, "gmail")
    )


@router.post("/connectors/gmail/start", response_model=AuthorizationStart)
def start(request: Request, response: Response) -> AuthorizationStart:
    token = session(request)
    connectors = service(request)
    if "gmail" not in connectors.providers:
        raise HTTPException(503, "Gmail connector is not configured.")
    try:
        url, browser = connectors.start(token, "gmail")
    except ConnectorError:
        raise HTTPException(429, "Try again later.") from None
    response.set_cookie(
        TRANSACTION_COOKIE,
        browser,
        max_age=300,
        httponly=True,
        secure=session_service(request).settings.secure_cookie,
        samesite="lax",
        path=CALLBACK,
    )
    return AuthorizationStart(authorization_url=url)


@router.get("/connectors/gmail/callback", include_in_schema=False)
def callback(request: Request) -> Response:
    sessions = session_service(request)
    browser = request.cookies.get(TRANSACTION_COOKIE, "")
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
                "gmail",
                browser,
                state,
                code if "error" not in request.query_params else "",
                lambda token: sessions.authenticate(token) is not None,
            )
            result = "connected"
        except ConnectorError as exc:
            reason = exc.reason
    if result == "failed":
        LOGGER.warning("provider=gmail authorization_failed reason=%s", reason)
    response = RedirectResponse(f"/app?connector={result}#connectors", status_code=303)
    response.delete_cookie(
        TRANSACTION_COOKIE,
        path=CALLBACK,
        secure=sessions.settings.secure_cookie,
        httponly=True,
        samesite="lax",
    )
    return response


@router.delete("/connectors/gmail", status_code=204)
def disconnect(request: Request) -> Response:
    service(request).disconnect(session(request), "gmail")
    return Response(status_code=204)
