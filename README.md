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

Python packages form a [uv](https://docs.astral.sh/uv/) workspace; the web app is a
[pnpm](https://pnpm.io/) workspace. With uv and pnpm installed:

```sh
uv sync            # Python 3.12 environment from uv.lock
pnpm install       # web dependencies from pnpm-lock.yaml
make test          # all Python and web tests
make lint-imports  # architecture contracts
```

Load plans are decision support only and must be validated by a trained person.

© All rights reserved. See [LICENSE](LICENSE).
