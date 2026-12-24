# Truck Loading Optimizer (TLO)

[![CI](https://github.com/danezi/truck-loading-optimizer/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/danezi/truck-loading-optimizer/actions/workflows/ci.yml)
[![Security](https://github.com/danezi/truck-loading-optimizer/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/danezi/truck-loading-optimizer/actions/workflows/security.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![License: proprietary](https://img.shields.io/badge/license-all%20rights%20reserved-lightgrey)

A trustworthy system that computes optimal, safe and legal load plans for trucks, vans and
containers, and guides the user step by step in an interactive 3D simulation.

> **Status:** Phase 1 (MVP pilot) complete, waiting for the owner's gate approval: the
> optimizer, the independent validator, the API and the web app with the 3D loading guide work
> end to end; see the [Phase 1 gate report](docs/reports/phase-1-gate.md) for what is met and
> what is open, such as computation times for large loads. Progress is tracked in the
> [project plan](docs/plan/plan.yaml) (rendered to `docs/plan/PROJECT_PLAN.docx` with `make plan`).

## Why

Loading a vehicle well is a three-way trade-off between space, safety and law: axle loads,
payload, stacking limits, load securing, delivery order and dangerous-goods segregation all
apply at once. TLO serves large logistics companies, small delivery firms and private people who
want to know which rental van their belongings fit into, with one engine.

## Features (target of Phase 1)

- 3D load plans for trucks, vans and containers with every hard constraint enforced: geometry,
  payload, axle loads, orientation, "nothing on top", packaging strength, delivery order,
  dangerous-goods compatibility and temperature.
- Independent validation: every plan is re-checked by a second implementation of the rules
  before it is shown.
- Explainability: every unplaced item has a precise reason, every rule traces to a requirement
  ID of the [specification](docs/SPECIFICATION_FR.md).
- Deterministic results: same input, parameters and seed give a byte-identical plan.
- Step-by-step 3D loading guide for desktop, tablet (loading bay) and mobile.

Load plans are **decision support only** and must be validated by a trained person. TLO does
not certify load securing.

## Architecture

```mermaid
flowchart LR
    user([User: planner, driver, private person])
    subgraph web [apps/web - React, TypeScript, react-three-fiber]
        ui[Load list, vehicle choice, 3D step-by-step guide]
    end
    subgraph api [services/api - FastAPI]
        routes[REST API, input validation]
    end
    subgraph pure [Pure Python packages, no I/O]
        domain[packages/domain<br/>shared models and units]
        engine[packages/engine<br/>optimizer]
        validator[packages/validator<br/>independent checker]
    end
    db[(PostgreSQL)]

    user --> ui
    ui -- HTTPS / JSON --> routes
    routes --> engine
    routes --> validator
    routes --> db
    engine --> domain
    validator --> domain
```

The engine and the validator are two independent implementations of the loading rules
(N-version principle): the validator never imports the engine, and the pure packages never
import a web framework, a database or an HTTP library. These rules are enforced in CI by
import-linter contracts.

| Path | Content |
| --- | --- |
| `apps/web` | React + TypeScript + Vite web app |
| `services/api` | Python FastAPI service |
| `packages/domain` | Shared models and units (cm, kg, N), the only shared code |
| `packages/engine` | Pure-Python optimizer |
| `packages/validator` | Independent plan checker, never imports the engine |
| `tools` | Plan generator, authorship checks, release script |
| `docs` | Specification, plan, documentation |

## Quick start

Prerequisites: Git, make, [uv](https://docs.astral.sh/uv/), Node.js 24 and Docker. Tool versions
are pinned (`.python-version`, `.nvmrc`, `packageManager`, uv `required-version`) and lock files
are committed.

```sh
git clone https://github.com/danezi/truck-loading-optimizer.git
cd truck-loading-optimizer
corepack enable pnpm
make setup
make check
```

`make setup` installs the locked dependencies and creates `.env` from `.env.example`; on Linux
and WSL2 it also installs the system libraries Chromium needs for the end-to-end tests, once,
with `sudo` (it says so before asking for a password). `make check` runs exactly what CI runs.
Then `make dev` starts PostgreSQL (port 5433), the API on `http://127.0.0.1:8000` and the web app
on `http://127.0.0.1:5173`. Run `make help` for all targets.

**VS Code devcontainer (recommended).** Open the folder in VS Code and choose
*Reopen in Container*: all tools are already installed, so only `make setup` and `make check`
remain. On Windows, clone the repository inside WSL2 for fast file access.

## Quality gates

`make check` runs what CI runs:

- **Python:** ruff (lint including Google-style docstrings on every public function, plus format
  check), mypy `--strict`, pytest with Hypothesis, coverage gates per package (85 % for domain,
  engine and validator, 70 % elsewhere), import-linter architecture contracts.
- **Web:** eslint (strict type-aware rules, React hooks, TSDoc on every exported symbol),
  prettier check, TypeScript type check, Vitest with a 70 % coverage gate, production build,
  Playwright end-to-end tests against the production build (Chromium).
- **Security (CI):** CodeQL, dependency review, gitleaks secret scanning and a CycloneDX SBOM.

Tests that cover a requirement carry `@pytest.mark.req("EM-03")`; malformed IDs stop the test
run.

## Documentation

The [documentation site](https://danezi.github.io/truck-loading-optimizer/) (architecture with C4
diagrams, domain model, algorithms, testing, security, privacy, user guides in English, French
and German) is built from `docs/` with `make docs` and previewed with `make docs-serve` on
`http://127.0.0.1:8001`.

- Specification: [English](docs/SPECIFICATION_EN.md), [Deutsch](docs/SPECIFICATION_DE.md), [Français](docs/SPECIFICATION_FR.md) (authoritative)
- [Project plan](docs/plan/plan.yaml)
- [Development guide](docs/development.md): setup, make targets, Git workflow, releases
- [Contributing](CONTRIBUTING.md) · [Security policy](SECURITY.md) ·
  [Code of conduct](CODE_OF_CONDUCT.md) · [Changelog](CHANGELOG.md)
- [Reference prototype](docs/prototype/index.html) (single HTML file)

## License

© All rights reserved. The repository is public so it can be viewed; no licence to use, copy or
distribute it is granted. See [LICENSE](LICENSE).
