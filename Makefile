.PHONY: bootstrap check test build api web ingest verify-practice verify-history provision-demo verify-api contracts check-contracts test-e2e benchmark release prepare-release-snapshot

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
	npm run check:web-format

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

benchmark:
	.venv/bin/python -m eval.benchmark "$(WORKBOOK)"

release:
	.venv/bin/python -m tools.build_release "$(WORKBOOK)"

prepare-release-snapshot:
	.venv/bin/python -m tools.build_release "$(WORKBOOK)" --docker-input

contracts:
	.venv/bin/python -m tools.export_openapi | node_modules/.bin/openapi-typescript --output apps/web/src/api/schema.ts

check-contracts:
	.venv/bin/python -m tools.export_openapi | node_modules/.bin/openapi-typescript --check --output apps/web/src/api/schema.ts

test-e2e:
	node_modules/.bin/playwright test

.PHONY: orbit-init orbit-seed orbit-worker orbit-backup
orbit-init:
	.venv/bin/python -m tools.orbit init --write-local-config

orbit-seed:
	.venv/bin/python -m tools.orbit seed

orbit-worker:
	.venv/bin/python -m tools.orbit worker-once

orbit-backup:
	.venv/bin/python -m tools.orbit backup --backup "$(BACKUP)"
