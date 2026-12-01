# Truck Loading Optimizer (TLO)

A trustworthy system that computes optimal, safe and legal load plans for trucks, vans and
containers, and guides the user step by step in an interactive 3D simulation.

> **Status:** Phase 0 (foundation) in progress. See the [project plan](docs/plan/plan.yaml).

- Specification (French, authoritative): [docs/SPECIFICATION_FR.md](docs/SPECIFICATION_FR.md)
- Project plan: [docs/plan/plan.yaml](docs/plan/plan.yaml), rendered with `make plan` to
  `docs/plan/PROJECT_PLAN.docx`
- Reference prototype: [docs/prototype/index.html](docs/prototype/index.html)

## Repository layout

| Path | Content |
| --- | --- |
| `apps/web` | React + TypeScript + Vite web app |
| `services/api` | Python FastAPI service |
| `packages/domain` | Shared models and units (cm, kg, N), the only shared code |
| `packages/engine` | Pure-Python optimizer |
| `packages/validator` | Independent plan checker, never imports the engine |
| `tools` | Plan generator, authorship checks |
| `docs` | Specification, plan, documentation |

## Quick start

Python packages form a [uv](https://docs.astral.sh/uv/) workspace and the web app a
[pnpm](https://pnpm.io/) workspace. Tool versions are pinned (`.python-version`, `.nvmrc`,
`packageManager`, uv `required-version`) and lock files are committed.

**Option A – VS Code devcontainer (recommended).** Open the folder in VS Code and choose
*Reopen in Container*. On Windows, clone the repository inside WSL2 for fast file access.
Everything below is already installed.

**Option B – local tools.** Install uv, Node.js 24 and Docker, run `corepack enable pnpm`, then:

```sh
make setup   # locked dependencies, creates .env from .env.example
make dev     # PostgreSQL (port 5433), API on :8000, web app on :5173
make check   # what CI runs: architecture contracts, type check, tests, build
```

`docker compose up -d --build` runs PostgreSQL and the API container alone
(`http://127.0.0.1:8000/health`). Run `make help` for all targets.

## Quality gates

`make check` runs what CI runs:

- **Python:** ruff (lint including Google-style docstrings on every public function, plus format
  check), mypy `--strict`, pytest with Hypothesis, coverage gates per package (85 % for domain,
  engine and validator, 70 % elsewhere), import-linter architecture contracts.
- **Web:** eslint (strict type-aware rules, React hooks, TSDoc on every exported symbol),
  prettier check, TypeScript type check, Vitest with a 70 % coverage gate, production build,
  Playwright end-to-end tests against the production build (Chromium).

`make format` applies the Python and web formatters and safe lint fixes. Tests that cover a requirement
carry `@pytest.mark.req("EM-03")`; malformed IDs stop the test run.

See the [development guide](docs/development.md) for the Git workflow and the protection of
`main` (pull request and green CI required).

Load plans are decision support only and must be validated by a trained person.

© All rights reserved. See [LICENSE](LICENSE).
