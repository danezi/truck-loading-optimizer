# Architecture

This page describes the system with the [C4 model](https://c4model.com/): the context (who uses
TLO and which systems it talks to) and the containers (the deployable parts). Architecture
decisions are recorded as [ADRs](adr/index.md).

## System context

```mermaid
flowchart TB
    planner([Load planner<br/>logistics company])
    loader([Loader at the bay<br/>tablet])
    private([Private person<br/>moving house])
    tlo[Truck Loading Optimizer<br/>computes and validates load plans,<br/>guides loading in 3D]
    erp[Customer ERP / TMS / WMS<br/>orders, articles, vehicles]
    ai[AI services, optional<br/>vision and assistant]

    planner -- "orders, vehicles, rules" --> tlo
    loader -- "follows the steps, confirms" --> tlo
    private -- "list of belongings, rental van" --> tlo
    tlo -- "plans, loading lists" --> erp
    erp -- "orders, master data" --> tlo
    tlo -. "data proposals only" .-> ai
```

AI services are optional: when they are unavailable TLO keeps working in a degraded mode, and
their output is always a proposal that the user confirms. They sit behind ports in the API
(see [AI assistant and vision](ai.md), ADR-0031).

## Containers

```mermaid
flowchart LR
    subgraph browser [Browser or tablet]
        web[Web app<br/>React, TypeScript, Vite,<br/>react-three-fiber, PWA]
    end
    subgraph server [Server]
        api[API<br/>Python, FastAPI]
        engine[Engine<br/>pure Python optimizer]
        validator[Validator<br/>pure Python, independent]
        domain[Domain<br/>shared models and units]
    end
    db[(PostgreSQL<br/>SQLAlchemy 2, Alembic)]

    web -- "HTTPS, JSON" --> api
    api -- "optimise" --> engine
    api -- "re-check every plan" --> validator
    api -- "SQL" --> db
    engine --> domain
    validator --> domain
```

| Container | Responsibility | Code |
| --- | --- | --- |
| Web app | Input of loads and vehicles, 3D plan view, step-by-step guide, offline use | `apps/web` |
| API | Boundary: input validation, persistence, calls engine then validator | `services/api` |
| Engine | Computes the load plan; pure functions, no I/O, seeded randomness | `packages/engine` |
| Validator | Re-checks every plan against the rules with its own implementation | `packages/validator` |
| Domain | Shared models and units (cm, kg, N); the only code shared by engine and validator | `packages/domain` |
| Database | Fleet, articles, orders, plans, rule sets | PostgreSQL 17 |

## Architecture rules enforced in CI

The rules below are [import-linter](https://import-linter.readthedocs.io/) contracts in
`pyproject.toml`, checked by `make lint-imports` on every pull request:

1. **N-version principle** ([ADR-0004](adr/0004-independent-validator.md)): the validator never
   imports the engine, and the engine never imports the validator. A bug in one cannot hide in
   the other.
2. **Domain is the base:** `packages/domain` imports no other project package.
3. **Pure packages:** domain, engine and validator import no web framework, database or HTTP
   library.

A plan that fails validation is never shown as valid.

## Coordinate system and units

- x: length from the front wall (headboard) toward the doors; y: width from the left wall in
  driving direction; z: height from the floor.
- Lengths in **cm** (float), masses in **kg**, forces in **N** internally; conversion happens only
  at the boundary.
