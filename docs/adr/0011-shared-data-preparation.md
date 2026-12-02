---
status: accepted
date: 2026-12-02
---

# 0011 Shared data preparation and conservative defaults in the domain

## Context and Problem Statement

Before a plan is computed, incomplete input must be completed or excluded: a line without
dimensions cannot be placed (DM-01), a missing weight is estimated (DM-02), unknown fragility
must limit stacking (DM-03), suspicious data are reported (SA-05). These defaults are safety
relevant, and the engine and the validator (ADR-0004) must work on the same completed data. A
single estimated mass is also not conservative in every direction: too high hides an underloaded
steering axle, too low hides an overload.

## Decision Drivers

- The engine and the validator must check a plan against the same items, masses and limits.
- No item may disappear from a plan unseen, and no estimate may look like a declared value.
- Every rule must be able to take the conservative end of an estimate.

## Considered Options

- Data preparation in `packages/domain`, with estimated masses as a band
- Each of the engine and the validator completes the data on its own
- A single estimated mass (the high or the typical value)

## Decision Outcome

Chosen option: "Data preparation in `packages/domain`, with estimated masses as a band", for the
same reason as ADR-0010: it decides *which data* a plan is computed on, not *whether the plan
respects the rules*; two different completions would make the engine and the validator disagree
by construction.

- `tlo_domain.data_quality` completes draft lines, excludes lines it cannot complete, reports
  findings and computes the conservative stacking default. The loading rules stay in the engine
  and, independently, in the validator.
- **Excluded lines stay visible.** A `LoadPlan` records them as `ExcludedLine` values with their
  reason; an excluded mandatory line needs an error-level `mandatory_not_loaded` violation, and
  every unit with estimated data needs an `estimated_data` violation. The plan model enforces
  both.
- **Estimated masses are bands.** The density bands per content category are versioned rule-set
  data with sources (ADR-0010). An estimated article carries `gross_mass_kg` (the high value)
  and `mass_low_kg`. Rules use the high value for payload, axle overload, crushing of the items
  below and securing forces, and the low value for minimum axle loads and for any allowance that
  grows with the item's own mass.
- **Defaults never relax a declaration or a strength limit.** `conservative_stacking` returns
  the limits with a `defaulted` flag; a defaulted load limit is combined with the packaging
  strength limit by taking the smaller value.
- The guard against a shared bug is a set of property tests in the domain: only complete lines
  reach the list; unknown fragility never allows unlimited stacking; an estimate's band always
  contains the masses the rules use.

### Consequences

- Good, because nothing is dropped or guessed silently, and every rule knows which end of an
  estimate is conservative for it.
- Bad, because a bug in the preparation is shared by the engine and the validator; the property
  tests and the reviews of each change reduce this risk.

### Confirmation

`packages/domain/tests/test_data_quality.py` and the `LoadPlan` invariants in
`packages/domain/tests/test_plan.py`.

## More Information

ADR-0004, ADR-0010; specification SA-05, DM-01, DM-02, DM-03, EM-01, MA-05.
