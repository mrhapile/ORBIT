FROM node:24-alpine AS web-build

WORKDIR /app

COPY package.json package-lock.json ./
COPY apps/web/package.json apps/web/package.json
RUN npm ci --workspace @continuum/web --include-workspace-root=false

COPY apps/web ./apps/web
RUN npm run build --workspace @continuum/web

FROM python:3.15.2-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CONTINUUM_SNAPSHOT=/app/data/snapshots/continuum.sqlite \
    CONTINUUM_WEB_DIST=/app/apps/web/dist

WORKDIR /app

COPY pyproject.toml ./
COPY apps/api ./apps/api
RUN pip install --no-cache-dir .

COPY --from=web-build /app/apps/web/dist ./apps/web/dist
COPY deploy/logging.json ./deploy/logging.json

RUN useradd --system --uid 10001 --create-home appuser \
    && mkdir -p /app/data/snapshots

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/api/v1/live', timeout=2)"

CMD ["uvicorn", "continuum.bootstrap:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--log-config", "deploy/logging.json"]
