---
status: accepted
date: 2026-12-30
---

# 0070 Pinned bulkhead positions in the plan request

## Context and Problem Statement

ADR-0062 lets the engine choose where the movable bulkheads stand and deferred "pinning in the
API request" (its section 8): a dispatcher whose crew has already set the bulkheads, or whose
customer fixes the compartment sizes, needs a plan for those positions, not for the engine's.
The engine has accepted pinned positions since P2.36 (`build_plan(bulkhead_positions_cm=...)`),
but the public request `POST /v1/plans` could not pass them. Plan step P2.76 adds the field; it
changes a public interface, so the rules of the field are recorded here.

Open points: what a refusal looks like, what an empty list means, and whether a later full
recomputation keeps positions the dispatcher set.

## Decision Drivers

- Safety first (CLAUDE.md 2.1): a pinned position never skips a check of the engine or of the
  independent validator.
- Explainability (2.4): a refused position says why, in the words of the rule.
- Determinism (2.3): plans without pinned positions keep their bytes.
- No silent change: a full recomputation must not move a bulkhead the crew has already set.

## Considered Options

- **R1: check in the API with the engine's own rule, answer 422 before the computation.**
- R2: let the engine raise during the computation and answer 409 like other engine refusals.
- R3: snap a position that is off the grid to the nearest admissible one.

Chosen option: "R1", because the caller learns at once, with the exact reason, that the request
cannot be used, and the computation (possibly a background job) never starts. R2 hides the
reason behind a job and calls a bad request a conflict. R3 is a silent fallback: the plan would
show a bulkhead where the crew did not set it.

## Decision Outcome

1. **Field.** `PlanRequest.bulkhead_positions_cm`: the front face x of each movable bulkhead in
   cm from the headboard, front to back; 1 to 20 finite values between 0 and 100 000. Omitted
   (or `null`) lets the engine choose. An empty list is refused by the schema (422): it has no
   meaning a caller could want, and a form that always sends the field must leave it out.
2. **Check.** `tlo_api.planning.require_bulkheads` applies the engine's own rule
   (`tlo_engine.compartments.admissible` on the vehicle with its air gaps, ADR-0069): the right
   number of positions, each on its grid and in its range, each compartment holding its
   evaporator, no slab in an air gap or a door clearance. A failure answers **422
   `validation_error`** with `bulkhead_positions_cm: <reason>`, for example "bulkhead B1 at
   605 cm is not one of its positions"; a vehicle without movable bulkheads answers "the
   vehicle has no movable bulkheads". The engine checks again when it builds the plan, and the
   validator checks the stored plan as always (OP-07).
3. **Provenance.** When positions are pinned the engine records the parameter
   `bulkhead_positions_pinned` with the value `"true"` (constant `BULKHEADS_PINNED`); only that
   value counts. A plan the engine laid out records nothing new, so its bytes do not change.
4. **Recomputation.** An incremental recomputation keeps the plan's positions and its
   parameters (ADR-0062). A full recomputation of a pinned plan pins the same positions again.
   If the vehicle has changed since and no longer takes them, it answers **409 `conflict`**
   with "the bulkheads pinned in this plan no longer fit the vehicle: <reason>": the vehicle
   changed, not the request.
5. **Web app.** The step card of the first unit behind a bulkhead says to set it, and the 3D
   view and the drawing show it from that step (P2.76). The form field for pinned positions
   comes with the vehicle form for the layout (P2.83).

### Consequences

- Good, because a dispatcher can plan for bulkheads already set, and every position the plan
  records is one the engine and the validator accept.
- Good, because the refusal names the rule that failed, before any computation.
- Good, because a full recomputation never moves a bulkhead the crew has set without saying so.
- Bad, because a pinned position the engine could improve on is kept: fill may be lower than
  with the engine's choice. This is the caller's decision.
- Bad, because the API now uses an engine function for a request check (as it does for the
  openings, ADR-0067); the validator still judges the stored plan on its own (ADR-0004).

## More Information

- ADR-0062 (movable bulkheads), ADR-0069 (cooling per compartment), ADR-0004 (independent
  validation).
- Plan steps P2.76 (this decision), P2.83 (the form field).
- Requirements TE-02, FL-07, SI-03.
