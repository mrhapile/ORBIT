.PHONY: bootstrap check test build api web ingest verify-practice verify-history provision-demo verify-api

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
	.venv/bin/uvicorn continuum.bootstrap:app --host 127.0.0.1 --port 8000 --reload --no-access-log --log-config deploy/logging.json $(if $(wildcard .env.local),--env-file .env.local)

web:
	npm run dev

ingest:
	.venv/bin/python tools/ingest/main.py "$(WORKBOOK)"

verify-practice:
	.venv/bin/python eval/verify_practice.py "$(WORKBOOK)"

verify-history:
	.venv/bin/python eval/verify_history.py "$(WORKBOOK)"

provision-demo:
	.venv/bin/python -m tools.provision_demo

verify-api:
	.venv/bin/python -m eval.verify_api "$(WORKBOOK)"
