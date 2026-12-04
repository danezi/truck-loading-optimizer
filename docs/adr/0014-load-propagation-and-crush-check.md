---
status: accepted
date: 2026-12-04
---

# 0014 Load propagation and crush check

## Context and Problem Statement

Specification §4.2 asks for the load each item passes to the items carrying it, "réparti au
prorata des surfaces d'appui et propagé jusqu'au plancher" (EM-03), a penalty for a carton that
straddles or overhangs (EM-04), and a dynamic factor for driving shocks (EM-05). The packaging
strength of a carton is fixed by ADR-0013. Several choices remain: how the load is split, which
limit applies to items without a strength model, where the dynamic factor applies to declared
mass limits, what counts as humid, and how a breach is reported.

## Decision Drivers

- The total weight must reach the floor or be reported as unsupported (no load disappears).
- No item may carry an unbounded mass (DM-03).
- The dynamic factor is applied exactly once, on the load side (ADR-0013).
- A rule-set gap is reported, never skipped or raised to the caller (no silent fallback).

## Considered Options

- Split by contact area as the specification states, with documented limits
- Split by lever arms (static equilibrium of the resultant)
- Split equally between the supports

## Decision Outcome

Chosen option: "Split by contact area as the specification states, with documented limits",
because it is what the specification asks, it keeps the floor invariant exact, and the lever
split is statically indeterminate with three or more supports.

- **Weights.** High mass × 9.80665 m/s².
- **Split.** Top down; each unit passes its own weight plus what it received to the units it
  rests on, in proportion to the contact: bearing base over their footprint; a standing
  cylinder's disc; a lying cylinder's bottom line length. Shares are normalised by the total
  contact. A unit without contact goes to `unsupported_n`.
- **Crush (EM-01, EM-03 to EM-05).** `L × f_dyn ≤ F_adm` for a carton with a strength model.
- **Mass on top (MA-05, DM-03).** `L × f_dyn ≤ max_load_on_top_kg × g` for every item with a
  declared or defaulted mass limit; the dynamic factor applies too, because stacking marks do
  not say whether transport shocks are included. An item without a strength model that declares
  only levels may carry at most `(max_levels − 1) × its own low mass`.
- **Penalties (EM-04).** Overhang: base not fully on bearing faces. Misaligned: a unit that is
  not a box or a bag rests on it (pallets, cylinders, IBCs, machines and roll cages stand on
  blocks, discs, lines, feet or castors), or a unit not covering exactly its top; or it rests
  on anything other than the floor, one coincident carton, or flush rigid tops (wooden crates,
  plastic containers). A pallet, IBC, bag or machine top is not a flat rigid surface.
- **Humid (EM-02).** Every body except a plain box body without temperature control (reefers,
  temperature ranges or compartments, curtainsiders and flatbeds, containers), and every
  temperature-controlled unit. A client or season "dry" override is a later step.
- **Reporting.** A new violation code `load_on_top` (MA-05, DM-03, EM-03, EM-05), a hard
  constraint; `crush` now traces to EM-01, EM-03, EM-04 and EM-05. A rule-set gap is a `crush`
  error "cannot be checked" (`load_on_top` for an item without a strength model). A defaulted
  or derived mass limit is named as such in the message (DM-03). A loaded McKee estimate outside its range is an `estimated_data`
  warning. A unit that takes nothing on top is left to the `nothing_on_top` check.

### Consequences

- Good, because loads are conserved and every unit has a bound, with the factors and the BCT
  source in the message.
- Bad, because the area split under-loads one support of an eccentric load (e.g. a box over
  x 0–100 on supports at 0–20 and 50–100 with its centre of gravity at 50: the first gets 29 %
  instead of about 38 %). A lever-share check for units with a declared off-centre centre of
  gravity is an open item. A lying cylinder resting exactly on the edge between two units is
  split evenly; it is a support error in any case.
- Bad, because humid is the default for most bodies, which can be stricter than practice until
  the client override exists.

### Confirmation

`packages/validator/tests/test_loads.py`: floor plus unsupported equals the total weight and the
shares are conserved (property tests), order independence, columns, 50/50 and 70/30 straddles,
pallet bases, lying cylinders, limits at equality with the dynamic factor, penalties, humid
bodies, levels-only limits, rule-set gaps and the range warning.

## More Information

Specification §4.2, EM-01 to EM-05, MA-05, DM-03. ADR-0004, ADR-0011, ADR-0013. Domain-expert
review of the design (secondary sources: TOPS and Kellicut factors, GDV Container Handbook;
verify, risk R1).
