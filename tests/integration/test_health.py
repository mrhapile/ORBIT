from pathlib import Path

import httpx
import pytest

from continuum.bootstrap import create_app
from continuum.config import Settings


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_liveness_and_readiness(tmp_path: Path) -> None:
    app = create_app(Settings(tmp_path / "missing.db", tmp_path / "web"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/live")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        response = await client.get("/api/v1/ready")
        assert response.status_code == 503
        assert response.json()["status"] == "unavailable"


@pytest.mark.anyio
async def test_static_frontend_and_api_share_origin(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>Continuum</h1>", encoding="utf-8")
    app = create_app(Settings(tmp_path / "missing.db", tmp_path))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for path in ("/", "/login", "/app"):
            response = await client.get(path)
            assert response.status_code == 200
            assert "Continuum" in response.text
        assert (await client.get("/api/v1/unknown")).status_code == 404
        assert (await client.get("/missing-asset.js")).status_code == 404
        assert (await client.get("/api/v1/live")).json() == {"status": "ok"}
