ARG SERVICE_TARGET=hosted
FROM node:24.11.0-alpine@sha256:f36fed0b2129a8492535e2853c64fbdbd2d29dc1219ee3217023ca48aebd3787 AS web-build

WORKDIR /app

COPY package.json package-lock.json ./
COPY apps/web/package.json apps/web/package.json
RUN npm ci --workspace @continuum/web --include-workspace-root=false

COPY apps/web ./apps/web
RUN npm run build --workspace @continuum/web

FROM python:3.14.5-slim@sha256:c845af9399020c7e562969a13689e929074a10fd057acd1b1fad06a2fb068e97 AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CONTINUUM_SNAPSHOT=/app/data/snapshots/continuum.sqlite \
    CONTINUUM_WEB_DIST=/app/apps/web/dist \
    CONTINUUM_LOG_CONFIG=/app/deploy/logging.json \
    CONTINUUM_HOST=0.0.0.0 \
    CONTINUUM_REQUIRE_AUTH=1 \
    PORT=8000

WORKDIR /app

COPY requirements.runtime.lock pyproject.toml ./
COPY apps/api/continuum ./apps/api/continuum
RUN pip install --no-cache-dir -r requirements.runtime.lock setuptools==84.2.1 \
    && pip install --no-cache-dir --no-deps --no-build-isolation . \
    && pip check

COPY --from=web-build /app/apps/web/dist ./apps/web/dist
COPY deploy/logging.json ./deploy/logging.json

RUN useradd --system --uid 10001 --create-home appuser
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import os; from urllib.request import urlopen; urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/api/v1/ready', timeout=2).close()"

CMD ["python", "-m", "continuum.serve"]

# Explicit operational-only target: requires a writable persistent volume and ORBIT secrets.
FROM runtime AS operations
ENV CONTINUUM_REQUIRE_AUTH=0
USER root
RUN mkdir -p /app/data/operations && chown appuser:appuser /app/data/operations
USER appuser
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/api/v1/operations/ready', timeout=2).close()"
CMD ["uvicorn", "continuum.bootstrap:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log", "--log-config", "/app/deploy/logging.json"]

FROM operations AS orbit-render
ENV PORT=10000 \
    ORBIT_OPERATIONS_DB=/var/data/orbit/orbit.sqlite \
    ORBIT_SECURE_COOKIE=1
COPY tools/__init__.py tools/orbit.py tools/orbit_showcase.py ./tools/
COPY deploy/orbit_render.py ./deploy/orbit_render.py
USER root
EXPOSE 10000
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import os; from urllib.request import urlopen; urlopen('http://127.0.0.1:'+os.environ['PORT']+'/api/v1/operations/ready', timeout=2).close()"
CMD ["python", "/app/deploy/orbit_render.py"]

# Local Docker builds explicitly select the baked snapshot target.
FROM runtime AS local-release
USER root
COPY release-input/continuum.sqlite ./data/snapshots/continuum.sqlite
RUN python -c "from pathlib import Path; from continuum.adapters.persistence.snapshot import inspect_snapshot; inspect_snapshot(Path('/app/data/snapshots/continuum.sqlite'))" \
    && chmod 0444 /app/data/snapshots/continuum.sqlite
USER appuser

# Render builds the final target from Git, with no snapshot in its layers.
FROM runtime AS hosted
ENV CONTINUUM_HOSTED=1 \
    CONTINUUM_SECURE_COOKIE=1 \
    CONTINUUM_SNAPSHOT_SECRET_FILE=/etc/secrets/continuum-snapshot.b64

# Render sets the non-secret build argument for the separate ORBIT service.
FROM ${SERVICE_TARGET} AS service
