# Single entry point for common tasks (CLAUDE.md section 4).
# setup, dev, check, docs and release are added with plan step P0.03.

.PHONY: plan test lint-imports

## plan: regenerate docs/plan/PROJECT_PLAN.docx from docs/plan/plan.yaml
plan:
	uv run python tools/plan/build_plan_docx.py

## test: run all Python and web tests
test:
	uv run pytest
	pnpm -r test

## lint-imports: check the architecture contracts (validator never imports the engine)
lint-imports:
	uv run lint-imports
