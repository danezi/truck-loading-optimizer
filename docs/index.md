# Truck Loading Optimizer

TLO computes **optimal, safe and legal load plans** for trucks, vans and containers, and guides
the user step by step in an interactive 3D simulation. One engine serves large logistics
companies, small delivery firms and private people who want to know which rental van their
belongings fit into.

!!! warning "Decision support, not certification"
    A load plan must be checked by a trained person before the vehicle leaves. TLO does not
    certify load securing.

## Principles

| Principle | What it means in practice |
| --- | --- |
| Safety first | The optimizer never returns a plan that violates a hard constraint (geometry, payload, axle loads, stacking, packaging strength, delivery order, dangerous goods, temperature). |
| Independent validation | Every plan is re-checked by a second, independent implementation of the rules before it is shown. |
| Determinism | Same input, parameters and seed give a byte-identical plan. |
| Explainability | Every unplaced item has a precise reason; every rule traces to a requirement ID. |
| Robustness | All inputs are validated at the boundary; missing or estimated data is flagged, never hidden. |
| AI assists, never decides | AI only proposes data that the user confirms; it never computes or approves a plan. |
| Privacy by design | Minimal personal data, no individual worker performance tracking. |

## Where to start

- **Understand the system:** [architecture](architecture.md), [domain model](domain-model.md),
  [algorithms](algorithms.md).
- **Work on the code:** [development guide](development.md), [testing](testing.md).
- **Connect another system:** the [integration guide](integration/index.md) (API keys,
  requests, webhooks, tested samples) and the [API reference](api.md).
- **Trust and compliance:** [security](security.md), [privacy](privacy.md).
- **Use the product:** user guide in [English](user-guide/en.md),
  [français](user-guide/fr.md) or [Deutsch](user-guide/de.md).
- **Requirements:** the [English requirements index](requirements.md) lists all 172 requirement
  IDs with priority and phase; the authoritative text is the
  specification in [English](SPECIFICATION_EN.md), [Deutsch](SPECIFICATION_DE.md) and [Français](SPECIFICATION_FR.md) (the French version is authoritative). Vocabulary: [glossary](glossary.md).

## Project status

Phase 0 (foundation) is in progress: tooling, CI, security scanning, release process and this
site. The optimizer is built in Phase 1. The plan with the status of every step is in
[`docs/plan/plan.yaml`](https://github.com/danezi/truck-loading-optimizer/blob/main/docs/plan/plan.yaml).
