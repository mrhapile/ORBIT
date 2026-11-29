"""Application composition root."""

import os
import sqlite3
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from continuum.adapters.connectors.gmail import GmailConnector
from continuum.adapters.connectors.gmail_sync import GmailRecordReader
from continuum.adapters.connectors.jira import JiraConnector
from continuum.adapters.connectors.operations.readers import SelectedSourceReader
from continuum.adapters.connectors.slack import SlackConnector
from continuum.adapters.gemini_model import DEFAULT_MODEL, GeminiIntentModel
from continuum.adapters.local_model import LocalIntentModel
from continuum.adapters.persistence.knowledge import SQLiteKnowledgeRepository
from continuum.adapters.persistence.operations.sqlite import SQLiteOperationsRepository
from continuum.adapters.persistence.resolution import SQLiteResolutionRepository
from continuum.application.conversation import ConversationService
from continuum.application.knowledge import KnowledgeService
from continuum.application.live_connectors import ConnectorService, LiveConnector, RecordReader
from continuum.application.operations.service import Forbidden, OperationsService
from continuum.application.resolution import ContextResolver
from continuum.application.sessions import SessionService
from continuum.config import Settings
from continuum.http.boundary import ApiBoundaryMiddleware
from continuum.http.connectors import router as connectors_router
from continuum.http.health import router
from continuum.http.knowledge import router as knowledge_router
from continuum.http.operations.router import (
    OperationsHTTPSettings,
    operation_error,
)
from continuum.http.operations.router import (
    router as operations_router,
)
from continuum.http.sessions import router as sessions_router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    hosted = settings.auth is not None and settings.auth.secure_cookie
    operational_store = (
        SQLiteOperationsRepository(settings.operations_db)
        if settings.operations_db is not None
        else None
    )
    operations = (
        OperationsService(operational_store, settings.operations_secret)
        if operational_store is not None
        else None
    )
    stopped = threading.Event()

    def run_jobs() -> None:
        assert operations is not None
        while not stopped.is_set():
            try:
                if not operations.work_once("single-instance-worker"):
                    stopped.wait(0.25)
            except Exception:
                stopped.wait(1)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        worker = (
            threading.Thread(target=run_jobs, name="orbit-jobs", daemon=True)
            if operations
            else None
        )
        if worker:
            worker.start()
        try:
            yield
        finally:
            stopped.set()
            if worker:
                worker.join(timeout=10)
            if operational_store and (worker is None or not worker.is_alive()):
                operational_store.close()

    app = FastAPI(
        lifespan=lifespan,
        title="ORBIT",
        version="0.1.0",
        docs_url=None if hosted else "/docs",
        redoc_url=None if hosted else "/redoc",
        openapi_url=None if hosted else "/openapi.json",
    )
    app.state.operational_readers = {
        provider: SelectedSourceReader(provider) for provider in ("gmail", "slack", "jira")
    }
    app.state.operations = operations
    app.state.operations_http = OperationsHTTPSettings(
        settings.operations_secret, settings.operations_origins, settings.operations_secure_cookie
    )
    for error_type in (Forbidden, LookupError, ValueError, sqlite3.IntegrityError):
        app.add_exception_handler(error_type, operation_error)
    app.state.settings = settings
    app.state.sessions = SessionService(settings.auth) if settings.auth else None
    providers: dict[str, LiveConnector] = {}
    readers: dict[str, RecordReader] = {}
    if settings.gmail is not None:
        if settings.auth is None:
            raise ValueError("Gmail requires authentication")
        settings.gmail.validate(settings.auth.origins)
        providers["gmail"] = GmailConnector(settings.gmail)
        readers["gmail"] = GmailRecordReader()
    if settings.slack is not None:
        if settings.auth is None:
            raise ValueError("Slack requires authentication")
        settings.slack.validate(settings.auth.origins)
        providers["slack"] = SlackConnector(settings.slack)
    if settings.jira is not None:
        if settings.auth is None:
            raise ValueError("Jira requires authentication")
        settings.jira.validate(settings.auth.origins)
        providers["jira"] = JiraConnector(settings.jira)
    app.state.connectors = ConnectorService(providers, readers=readers)
    app.state.resolver = ContextResolver(SQLiteResolutionRepository(settings.snapshot))
    model = os.environ.get("CONTINUUM_LOCAL_MODEL", "").strip()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    gemini_model = os.environ.get("CONTINUUM_GEMINI_MODEL", DEFAULT_MODEL).strip()
    app.state.conversation = ConversationService(
        app.state.resolver,
        LocalIntentModel(model) if model else None,
        GeminiIntentModel(gemini_key, gemini_model) if gemini_key else None,
    )
    app.state.knowledge = KnowledgeService(SQLiteKnowledgeRepository(settings.snapshot))
    app.state.read_slots = threading.BoundedSemaphore(8)
    app.add_middleware(ApiBoundaryMiddleware)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _exc: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": "Invalid request."}, status_code=422)

    app.include_router(operations_router, prefix="/api/v1")
    app.include_router(router, prefix="/api/v1")
    app.include_router(sessions_router, prefix="/api/v1")
    app.include_router(knowledge_router, prefix="/api/v1")
    app.include_router(connectors_router, prefix="/api/v1")
    if (settings.web_dist / "index.html").is_file():
        # Explicit SPA entry routes; unknown API and asset paths still return 404.
        @app.get("/login", include_in_schema=False)
        @app.get("/app", include_in_schema=False)
        @app.get("/operations", include_in_schema=False)
        def workspace_entry() -> FileResponse:
            return FileResponse(
                settings.web_dist / "index.html", headers={"Cache-Control": "no-store"}
            )

        app.mount("/", StaticFiles(directory=settings.web_dist, html=True), name="web")
    return app


app = create_app()
