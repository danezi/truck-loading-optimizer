---
status: accepted
date: 2026-12-05
---

# 0023 Fill suggestions and minimal changes

## Context and Problem Statement

Plan step P1.22 asks for quick additions after a plan is computed: ranked positions for an
extra object without moving what is loaded (RP-01), the answer to "what else fits?" for
waiting or catalogue objects (RP-02), and, when an object fits nowhere, a minimal proposal:
move a few objects, dismantle, or take the next larger vehicle (RP-03). Every suggested
position must pass the validator together with the existing plan.

## Decision Drivers

- Safety first: a suggestion is a position the engine's full check accepts with every unit on
  board, and the plan with the item is checked again by the validator (ADR-0004).
- Placed units never move for RP-01.
- Explainability: an item that fits nowhere gets a typed reason (CA-06).
- Determinism (OP-05).

## Considered Options

- Candidates from the free spaces of ADR-0022, each checked with `Hold.reason`
- A full re-plan with the extra item, then a comparison
- The extreme points of the constructive engine

### Pros and cons of the rejected options

- **Full re-plan.** Good, because it may find a better overall plan. Bad, because it moves
  units already loaded, against RP-01, and it is slow.
- **Extreme points.** Good, because already implemented. Bad, because they are not kept
  with the plan, and they ignore reachability from the doors.

## Decision Outcome

Chosen option: "candidates from the free spaces", because any position of a unit lies inside
one maximal empty box, the boxes carry their reachability, and the engine's check stays the
single judge of every position.

- **Candidates.** For each reachable maximal empty box and each allowed rotation that fits it
  (and passes an opening), the box's four floor corners. Ranking: fewest hops, lowest, flush
  against the front of its box (on the floor a unit, a zone or the headboard, so no gap to
  block against braking, AR-02 and AR-03, after the domain-expert review; on top of a stack the
  front may be open, and the validator reports the void, RP-04), nearest the doors, then
  position and rotation. Each candidate passes `Hold.reason` and needs a free way in from an
  opening for the unit itself (the delivery-order corridors: nothing above it, and a free
  prism to the rear doors or a side opening), since it is loaded last. The extra unit takes the
  next loading rank, the other units keep theirs.
- **Adding.** `add_item` checks the position again, way in included (a suggestion is never
  trusted), keeps every placement, records the item in the load list and the change count in
  the provenance parameter `fill_changes`. Violations about units are dropped and the
  estimated-data and mandatory-unit ones recomputed; those about lines only (excluded lines,
  dismantling notices) are kept. Everything else is for the validator to find again.
- **What still fits.** Each item is asked alone against the current plan; the answers do not
  add up.
- **Minimal changes.** At most one proposal of each kind, each a complete plan:
  1. move one unit that carries nothing and can be taken out through an opening (the same
     corridors as the delivery-order check), last loaded first, up to 30 tried: the item takes
     its best position, then the moved unit its best one, loaded last; loading ranks are
     renumbered, since the engine's stacking checks key units by rank;
  2. a new item with a dismantled form is loaded dismantled, every part at its best position,
     with a `dismantling_needed` warning (LI-05);
  3. everything is planned again in the smallest larger vehicle of a given list (cargo volume,
     then payload) that loads the item and every unit loaded before; not offered when the plan
     has excluded or dismantled lines, which a new plan from the load list would lose.
- **Missing data.** Without computable axle loads nothing is suggested: the reason is
  `missing_data`.

### Consequences

- Good, because a suggestion can only be what the engine would itself accept, and the
  validator re-checks the plan.
- Good, because the user gets a reason or a concrete alternative.
- Bad, because only four corners per box are tried: a position in the middle of a box, which
  could matter for axle loads, is not proposed.
- Bad, because a move proposal re-sequences one unit (loaded last), and moves at most one
  unit; dismantling is never combined with a move.
- Neutral: the vehicle catalogue (P1.23) will supply the larger vehicles; until then the
  caller passes them.

## More Information

Requirements: RP-01, RP-02, RP-03 (and LI-05 for the dismantling notice). Module:
`tlo_engine.fill`. Reviewed with the domain-expert agent; its remarks are applied (flush
positions first, only movable units that can be taken out, `missing_data` when axle loads
cannot be checked, vehicles by volume then payload). This is decision support, not
certification (AR-07).
