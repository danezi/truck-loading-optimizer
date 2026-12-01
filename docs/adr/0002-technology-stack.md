---
status: accepted
date: 2026-12-02
---

# 0002 Technology stack

## Context and Problem Statement

The specification (§10.1) recommends technologies per layer and sometimes leaves a choice open
(Java Spring Boot or Python FastAPI for the API; Python, Rust or C++ for the engine). The product
is built by a very small team, must be easy to follow and must run on a laptop, in CI and later
on European cloud hosting. Which stack do we use for the first phases?

## Decision Drivers

- One language for the optimizer, the validator and the API, so domain models are shared without
  code generation.
- Strong typing and validation at the boundary (principle 5, robustness).
- A mature 3D ecosystem in the browser for the simulation (SI-01 to SI-05, NF-03).
- Offline use at the loading dock (NF-04): a progressive web app.
- Reproducible builds (OP-05): locked dependencies and pinned tool versions.

## Considered Options

- Python (FastAPI, SQLAlchemy 2, Pydantic) for the backend; React + TypeScript + Vite +
  react-three-fiber for the web app; PostgreSQL
- Java Spring Boot for the API, Python for the engine
- Node.js/TypeScript for the API, Python for the engine

## Decision Outcome

Chosen option: "Python backend, React/TypeScript web app, PostgreSQL", because a single backend
language lets the API, the engine and the validator share the Pydantic domain models of
`packages/domain`, and FastAPI is one of the two API options the specification recommends.

| Layer | Choice | Tooling |
| --- | --- | --- |
| Web app | React, TypeScript (strict), Vite, react-three-fiber (Three.js), PWA | pnpm, eslint, prettier, Vitest, Playwright |
| API | Python 3.12, FastAPI, SQLAlchemy 2, Alembic | uv, ruff, mypy `--strict`, pytest, Hypothesis |
| Engine, validator, domain | Pure Python packages (see [ADR-0006](0006-pure-python-engine.md)) | same as API |
| Database | PostgreSQL 17 | Docker Compose locally |
| Documentation | MkDocs with Material (see [ADR-0007](0007-documentation-site.md)) | `make docs` |

Redis, S3-compatible storage, a message broker (RabbitMQ or Kafka), Kubernetes and OpenTelemetry
from §10.1 are added when the step that needs them arrives (integrations and operations in
Phase 2), each with its own ADR if it changes the architecture.

### Consequences

- Good, because the domain models are written once and validated the same way everywhere.
- Good, because the whole backend runs with one toolchain (`uv`) and one test runner.
- Bad, because Python is slower than the JVM or native code for the optimizer; ADR-0006 handles
  this risk with measurable triggers.
- Bad, because enterprise customers that standardise on Java get a Python service; the public
  REST API (IN-01) is the integration point, not the language.

### Confirmation

The lock files (`uv.lock`, `pnpm-lock.yaml`), the pinned versions (`.python-version`, `.nvmrc`,
`packageManager`) and `make check` in CI enforce the stack. A change of stack needs a new ADR.

## More Information

Specification §10.1 (technology recommendations); CLAUDE.md sections 3 and 4.
