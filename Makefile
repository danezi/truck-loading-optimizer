# Single entry point for common tasks (CLAUDE.md section 4).
# `make check` is exactly what CI runs. Run `make help` for the list of targets.
#
# Works in the devcontainer, on Linux/macOS/WSL2, and on Windows with Git Bash (POSIX shell).

SHELL := /bin/sh
.DEFAULT_GOAL := help

API_PORT ?= 8000

.PHONY: help setup dev dev-api dev-web db-up db-down check test test-py test-web \
        typecheck build lint-imports plan docker-build docs release

## help: list the available targets
help:
	@grep -E '^## ' $(MAKEFILE_LIST) | sed 's/^## /  /'

## setup: install locked Python and web dependencies, create .env from the example
setup:
	@command -v uv >/dev/null || { echo "uv is missing: https://docs.astral.sh/uv/"; exit 1; }
	@command -v pnpm >/dev/null || { echo "pnpm is missing: run 'corepack enable pnpm'"; exit 1; }
	@test -f .env || { cp .env.example .env && echo "Created .env from .env.example"; }
	uv sync --locked
	pnpm install --frozen-lockfile

## dev: start PostgreSQL, then the API (port 8000) and the web app (port 5173) with reload
dev: db-up
	$(MAKE) -j2 dev-api dev-web

dev-api:
	uv run uvicorn tlo_api.main:app --reload --port $(API_PORT)

dev-web:
	pnpm --filter @tlo/web dev

## db-up / db-down: start or stop the local PostgreSQL container
db-up:
	docker compose up -d --wait db

db-down:
	docker compose down

## check: everything CI checks (architecture contracts, types, tests, builds)
check: lint-imports typecheck test build

## test: run all Python and web tests
test: test-py test-web

test-py:
	uv run pytest

test-web:
	pnpm -r test

## typecheck: type-check the web app
typecheck:
	pnpm -r typecheck

## build: build the web app
build:
	pnpm -r build

## lint-imports: check the architecture contracts (validator never imports the engine)
lint-imports:
	uv run lint-imports

## plan: regenerate docs/plan/PROJECT_PLAN.docx from docs/plan/plan.yaml
plan:
	uv run python tools/plan/build_plan_docx.py

## docker-build: build the API container image
docker-build:
	docker build -f services/api/Dockerfile -t tlo-api:dev .

## docs: build the documentation site (available from plan step P0.12)
docs:
	@echo "make docs is added with plan step P0.12"; exit 1

## release: tag and publish a release (available from plan step P0.10)
release:
	@echo "make release is added with plan step P0.10"; exit 1
