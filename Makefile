# Single entry point for common tasks (CLAUDE.md section 4).
# Only the plan targets exist yet; setup, dev, check, test, docs and release come with step P0.03.

.PHONY: plan plan-test

PLAN_DEPS := --with "python-docx>=1.1" --with "pyyaml>=6.0" --with pytest

## plan: regenerate docs/plan/PROJECT_PLAN.docx from docs/plan/plan.yaml
plan:
	uv run --script tools/plan/build_plan_docx.py

## plan-test: run the plan generator tests (validation and determinism)
plan-test:
	uv run --no-project $(PLAN_DEPS) pytest -q tools/plan/tests
