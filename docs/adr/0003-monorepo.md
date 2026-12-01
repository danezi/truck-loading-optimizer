---
status: accepted
date: 2026-12-02
---

# 0003 Monorepo with uv and pnpm workspaces

## Context and Problem Statement

TLO has a web app, an API, three pure Python packages (domain, engine, validator), tools and
documentation. They change together: a new loading rule touches the domain model, the engine,
the validator, the API and often the 3D view in one step. How do we organise the code?

## Decision Drivers

- One plan step = one pull request (CLAUDE.md section 6.1), including every package it touches.
- Architecture rules (validator independent of the engine) must be checkable automatically.
- One `make check` that runs exactly what CI runs.
- Reproducible installs with committed lock files.

## Considered Options

- One repository with a uv workspace (Python) and a pnpm workspace (TypeScript)
- One repository per component (web, API, engine, validator)
- One repository, Python packages without a workspace (path dependencies)

## Decision Outcome

Chosen option: "One repository with a uv workspace and a pnpm workspace", because a change that
spans several packages stays one reviewable pull request with one CI run, while each package
keeps its own `pyproject.toml` or `package.json`, its own tests and its own coverage gate.

```text
apps/web            React + TypeScript web app (pnpm workspace)
services/api        FastAPI service
packages/domain     Shared models and units, the only code shared by engine and validator
packages/engine     Pure Python optimizer
packages/validator  Pure Python independent plan checker
tools               Plan generator, requirements index, authorship and release scripts
docs                Specification, plan, documentation site
```

### Consequences

- Good, because one lock file per ecosystem (`uv.lock`, `pnpm-lock.yaml`) pins every dependency.
- Good, because import-linter can check the boundaries between packages in one place.
- Bad, because CI builds everything on every pull request; the jobs are split (python, web,
  docker, docs) to keep it fast.
- Bad, because a component cannot be released independently; all components share the version of
  the repository (see the release process in the development guide).

### Confirmation

The workspace members are declared in `pyproject.toml` and `pnpm-workspace.yaml`; `uv sync
--locked` and `pnpm install --frozen-lockfile` fail in CI when a lock file is out of date.

## More Information

CLAUDE.md section 3 (layout).
