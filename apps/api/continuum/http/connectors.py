"""Authenticated connector endpoints; provider-specific Lax transaction cookies."""

import logging
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from continuum.application.connected_evidence import terms
from continuum.application.live_connectors import ConnectorError, ConnectorService
from continuum.application.sessions import InvalidCredentials, RateLimited, SessionService
from continuum.config import Settings
from continuum.http.dependencies import SESSION_COOKIE, authenticated, session_service

router = APIRouter(tags=["connectors"])
TRANSACTION_COOKIE = "continuum_gmail_transaction"
LOGGER = logging.getLogger("continuum.connectors")
Provider = Literal["gmail", "slack", "jira"]


def transaction_cookie(provider: Provider, *, operational: bool = False) -> str:
    namespace = "orbit" if operational else "continuum"
    return f"{namespace}_{provider}_transaction"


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


class GmailSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=120)
    query: str = Field(min_length=2, max_length=200)
    as_of: AwareDatetime
    confirm_read: Literal[True]


class GmailEvidenceHit(BaseModel):
    source_id: str
    occurred_at: datetime
    title: str
    excerpt: str
    truncated: bool
    matched_terms: int


class GmailSearchResponse(BaseModel):
    provider: Literal["gmail"] = "gmail"
    as_of: datetime
    scanned: int
    skipped: int
    limited: bool
    hits: list[GmailEvidenceHit]


@router.post("/connectors/gmail/search", response_model=GmailSearchResponse)
def gmail_search(payload: GmailSearchRequest, request: Request) -> GmailSearchResponse:
    token = session(request)
    if not terms(payload.query):
        raise HTTPException(422, "Enter a meaningful search term.")
    if payload.as_of > datetime.now(UTC):
        raise HTTPException(422, "Choose a cutoff no later than now.")
    sessions = session_service(request)
    try:
        result = service(request).search_records(
            token,
            "gmail",
            payload.label,
            payload.query,
            payload.as_of,
            lambda current: sessions.authenticate(current) is not None,
        )
    except ConnectorError as exc:
        LOGGER.warning("provider=gmail evidence_search_failed reason=%s", exc.reason)
        if exc.reason == "gmail_label_not_found":
            raise HTTPException(
                404, "Create or select an exact user-created Gmail label."
            ) from None
        if exc.reason in {
            "connection_required",
            "connection_changed",
            "provider_authorization_expired",
        }:
            raise HTTPException(409, "Reconnect Gmail and retry the search.") from None
        if exc.reason == "sync_busy":
            raise HTTPException(429, "Another connected search is in progress.") from None
        raise HTTPException(503, "Gmail search is temporarily unavailable.") from None
    return GmailSearchResponse(
        as_of=payload.as_of,
        scanned=result.scanned,
        skipped=result.skipped,
        limited=result.limited,
        hits=[GmailEvidenceHit.model_validate(hit, from_attributes=True) for hit in result.hits],
    )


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
    settings: Settings = request.app.state.settings
    sessions: SessionService | None = request.app.state.sessions
    state = request.query_params.get("state", "")
    code = request.query_params.get("code", "")
    operational_browser = request.cookies.get(transaction_cookie(provider, operational=True), "")
    legacy_browser = request.cookies.get(transaction_cookie(provider), "")
    connector = service(request)
    operational = bool(operational_browser) and (
        not legacy_browser or connector.matches_pending(provider, operational_browser, state)
    )
    if sessions is None and settings.operations_db is not None:
        operational = True
    if sessions is None and settings.operations_db is None:
        raise HTTPException(503, "Authentication is unavailable.")
    browser = operational_browser if operational else legacy_browser

    def active(token: str) -> bool:
        if token.startswith("orbit:") != operational:
            return False
        if operational:
            operations = getattr(request.app.state, "operations", None)
            if operations is None:
                return False
            try:
                operations.authenticate(token[6:])
                return True
            except (InvalidCredentials, RateLimited):
                return False
        return sessions is not None and sessions.authenticate(token) is not None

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
            connector.complete(
                provider,
                browser,
                state,
                code if "error" not in request.query_params else "",
                active,
            )
            result = "connected"
        except ConnectorError as exc:
            reason = exc.reason
    if result == "failed":
        LOGGER.warning("provider=%s authorization_failed reason=%s", provider, reason)
    suffix = "" if provider == "gmail" else f"&provider={provider}"
    target = (
        f"/operations?connector={result}&provider={provider}"
        if operational
        else f"/app?connector={result}{suffix}#connectors"
    )
    response = RedirectResponse(target, status_code=303)
    response.delete_cookie(
        transaction_cookie(provider, operational=operational),
        path=callback_path(provider),
        secure=(
            settings.operations_secure_cookie
            if operational
            else bool(sessions and sessions.settings.secure_cookie)
        ),
        httponly=True,
        samesite="lax",
    )
    return response


@router.delete("/connectors/{provider}", status_code=204)
def disconnect(provider: Provider, request: Request) -> Response:
    service(request).disconnect(session(request), provider)
    return Response(status_code=204)
