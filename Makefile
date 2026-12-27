# Single entry point for common tasks (CLAUDE.md section 4).
# `make check` is exactly what CI runs (the python job runs check-py and trace-check, the web job
# check-web, the docs workflow docs). Run `make help` for the list of targets.
#
# Works in the devcontainer, on Linux/macOS/WSL2, and on Windows with Git Bash (POSIX shell).

SHELL := /bin/sh
.DEFAULT_GOAL := help

API_PORT ?= 8000

.PHONY: help setup dev dev-api dev-web db-up db-down db-migrate audit-check check check-py check-web lint lint-py lint-web \
        format hooks test test-py test-web e2e lighthouse storybook storybook-test typecheck typecheck-py typecheck-web build \
        lint-imports plan step requirements traceability trace-check api-docs api-check api-client-check golden bench docker-build docs docs-serve release release-dry release-prepare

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
	pnpm --filter @tlo/web e2e:install
	@sh tools/dev/ensure_playwright_deps.sh
	@if [ -d .git ]; then uv run pre-commit install; fi

## dev: start PostgreSQL, then the API (port 8000) and the web app (port 5173) with reload
dev: db-up
	$(MAKE) -j2 dev-api dev-web

dev-api:
	uv run uvicorn tlo_api.main:create_app --factory --no-access-log --reload --port $(API_PORT)

dev-web:
	pnpm --filter @tlo/web dev

## db-migrate: apply the API database migrations (needs TLO_DATABASE_URL)
db-migrate:
	uv run python -m tlo_api.db.migrate upgrade

## audit-check: check every tenant's audit chain (TLO_AUDIT_DATABASE_URL; ANCHORS=old file, NEW_ANCHORS=new file)
audit-check:
	@uv run python -m tlo_api.db.audit_check $(if $(ANCHORS),--anchors "$(ANCHORS)") \
		$(if $(NEW_ANCHORS),--write-anchors "$(NEW_ANCHORS)")

## db-up / db-down: start or stop the local PostgreSQL container
db-up:
	docker compose up -d --wait db

db-down:
	docker compose down

## check: everything CI checks (Python half, web half, traceability and the documentation site)
check: check-py check-web trace-check api-check docs

## check-py: Python lint, format check, architecture contracts, mypy, tests with coverage gates
check-py: lint-py lint-imports typecheck-py test-py

## check-web: web lint, format check, API client sync, types, unit tests, build, Lighthouse, e2e, Storybook axe
check-web: lint-web api-client-check typecheck-web test-web build lighthouse e2e storybook-test

## lint: ruff lint and format check (Python), eslint and prettier check (web)
lint: lint-py lint-web

lint-py:
	uv run ruff check .
	uv run ruff format --check .

lint-web:
	pnpm -r lint
	pnpm -r format:check

## format: apply formatters and safe lint fixes (Python and web)
format:
	uv run ruff check --fix .
	uv run ruff format .
	pnpm -r format

## hooks: run every pre-commit hook (format, lint, secret scan) on all files
hooks:
	uv run pre-commit run --all-files

## test: run all Python and web tests
test: test-py test-web

# Coverage gates (CLAUDE.md section 7): 85 % for the core packages, 70 % elsewhere. Each package
# is measured on its own, so a well-tested package cannot hide an untested one.
CORE_PACKAGES := packages/domain packages/engine packages/validator
OTHER_PACKAGES := services/api tools

## test-py: Python tests with per-package coverage gates
test-py:
	uv run pytest --cov --cov-report=term --cov-report=xml
	@for p in $(CORE_PACKAGES); do printf 'coverage %-20s ' "$$p"; 		uv run coverage report --include="$$p/*" --format=total --fail-under=85 || exit 1; done
	@for p in $(OTHER_PACKAGES); do printf 'coverage %-20s ' "$$p"; 		uv run coverage report --include="$$p/*" --format=total --fail-under=70 || exit 1; done

## test-web: web unit tests with coverage gate (70 %)
test-web:
	pnpm -r test

## e2e: Playwright end-to-end tests against the production build
e2e:
	pnpm -r e2e

## lighthouse: Lighthouse CI on the production build (desktop gate, phone report; run build first)
lighthouse:
	pnpm --filter @tlo/web lighthouse

## storybook: start Storybook (design system) on port 6006
storybook:
	pnpm --filter @tlo/web storybook

## storybook-test: build Storybook and check every story with axe in both themes
storybook-test:
	pnpm --filter @tlo/web storybook:test

## typecheck: mypy --strict (Python) and tsc (web)
typecheck: typecheck-py typecheck-web

typecheck-py:
	uv run mypy

typecheck-web:
	pnpm -r typecheck
	# The TypeScript samples of the integration guide (P2.21) are typed and formatted too.
	pnpm --filter @tlo/web exec tsc -p ../../docs/integration/samples/typescript
	pnpm --filter @tlo/web exec prettier --check ../../docs/integration/samples/typescript

## build: build the web app
build:
	pnpm -r build

## lint-imports: check the architecture contracts (validator never imports the engine)
lint-imports:
	uv run lint-imports

## plan: regenerate docs/plan/PROJECT_PLAN.docx from docs/plan/plan.yaml
PLAN_DOCX := uv run python tools/plan/build_plan_docx.py

plan:
	$(PLAN_DOCX)

## step: set a plan step status, e.g. make step STEP=P1.04 STATUS=done PR=42
step:
	@test -n "$(STEP)" -a -n "$(STATUS)" || { echo "usage: make step STEP=P1.04 STATUS=todo|in_progress|done [PR=42]"; exit 2; }
	uv run python tools/plan/set_status.py $(STEP) $(STATUS) $(if $(PR),--pr $(PR))
	$(PLAN_DOCX)

## requirements: check docs/requirements/requirements.yaml and render docs/requirements.md
requirements:
	uv run python tools/requirements/build_requirements.py

## traceability: scan test markers and write docs/traceability.md
traceability:
	uv run python tools/traceability/traceability.py

## api-docs: regenerate docs/api.md, docs/api/openapi.json and the web app's API types
api-docs:
	uv run python tools/api/export_openapi.py
	pnpm --filter @tlo/web api:generate

## api-client-check: fail if the web app's generated API types are out of date with the schema
api-client-check:
	pnpm --filter @tlo/web api:check

## api-check: fail if docs/api.md or docs/api/openapi.json is out of date with the API, or if the
## web app calls a route outside the public contract (ADR-0052)
api-check:
	uv run python tools/api/export_openapi.py --check
	uv run python tools/api/web_contract.py

## trace-check: fail if a due must-have requirement has no test or docs/traceability.md is outdated
trace-check:
	uv run python tools/traceability/traceability.py --check

## golden: replay the golden scenarios of tests/scenarios and accept their current metrics
# The replay itself runs in `make test-py`; this target is for accepting an improvement, so that
# the change of tests/scenarios/expected.json is reviewed with the code that caused it.
golden:
	uv run python tools/scenarios/golden.py --update

## bench: time the engine on 300 and 1000 units and a minor change (OP-01, OP-02, OP-03)
# Fails on a validator error or any missed time target (ADR-0048, ADR-0050).
bench:
	uv run python tools/bench/benchmark.py --json bench.json --require OP-01 --require OP-02 --require OP-03

## docker-build: build the API container image
docker-build:
	docker build -f services/api/Dockerfile -t tlo-api:dev .

## docs: build the documentation site in strict mode (any warning or broken link fails)
# Material for MkDocs ends its support on 2027-05-05 (successor: Zensical, same mkdocs.yml); the
# migration is tracked in docs/development.md, so its banner is not repeated on every build.
MKDOCS := NO_MKDOCS_2_WARNING=1 uv run mkdocs

docs:
	$(MKDOCS) build --strict --site-dir site

## docs-serve: preview the documentation site with live reload on http://127.0.0.1:8001
docs-serve:
	$(MKDOCS) serve --dev-addr 127.0.0.1:8001

# Releases (CLAUDE.md section 6.0) are made by the owner, never by a bot. main is protected, so a
# release takes two steps; see docs/development.md, section "Releases".
RELEASE := uv run python tools/release/release.py

## release-dry: show the changelog of release VERSION=x.y.z without changing anything
release-dry:
	@test -n "$(VERSION)" || { echo "usage: make release-dry VERSION=x.y.z"; exit 2; }
	$(RELEASE) dry-run $(VERSION)

## release-prepare: open the pull request that updates CHANGELOG.md for VERSION=x.y.z
release-prepare:
	@test -n "$(VERSION)" || { echo "usage: make release-prepare VERSION=x.y.z"; exit 2; }
	$(RELEASE) prepare $(VERSION)

## release: after that pull request is merged, tag main and create the GitHub release
release:
	@test -n "$(VERSION)" || { echo "usage: make release VERSION=x.y.z"; exit 2; }
	$(RELEASE) publish $(VERSION)
