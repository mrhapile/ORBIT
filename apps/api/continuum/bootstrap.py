"""Application composition root."""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from continuum.config import Settings
from continuum.http.health import router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(title="Continuum", version="0.1.0")
    app.state.settings = settings
    app.include_router(router, prefix="/api/v1")
    if (settings.web_dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=settings.web_dist, html=True), name="web")
    return app


app = create_app()
