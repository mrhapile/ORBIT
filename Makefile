.PHONY: bootstrap check test build api web ingest

WORKBOOK ?= data/raw/PS01_Missing_Context.xlsx

bootstrap:
	python3 -m venv .venv
	.venv/bin/python -m pip install -r requirements.lock
	.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
	npm ci

check:
	.venv/bin/ruff check .
	.venv/bin/mypy
	npm run typecheck

test:
	.venv/bin/python -m pytest

build:
	npm run build

api:
	.venv/bin/uvicorn continuum.bootstrap:app --host 127.0.0.1 --port 8000 --reload

web:
	npm run dev

ingest:
	.venv/bin/python tools/ingest/main.py "$(WORKBOOK)"
