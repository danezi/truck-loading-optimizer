---
status: accepted
date: 2026-12-30
---

# 0071 Bulkhead mass with unknown tare inclusion and position

## Context and Problem Statement

ADR-0069 section 3 models the mass of a movable bulkhead in the axle loads. When the bulkhead is
in the registered tare, it acts as a pure moment: `+m` where it is set, `-m` where it stood at
weighing. When it is not in the tare, it counts as payload. It left two unknowns open:

- **Unknown weighing position.** The worse end of the bulkhead's **rail** was used.
- **Unsure whether the tare includes the bulkhead.** The advice was to declare it in the tare
  without a position.

The domain review of plan step P2.82 showed that neither choice is conservative:

- **The weighing position can be off the rail.** A bulkhead is often parked against the
  headboard or the evaporator when the vehicle is weighed. Example: test reefer with axles at
  -100 and 400 cm, 100 kg bulkhead set at 303 cm. Weighed at 3 cm, it takes 60 kg off the front
  axle; the rail-only bound gives 20 kg.
- **Declaring "in the tare" when the tare excludes it** leaves the bulkhead out of the payload,
  the gross mass and the axle maxima.
- **Declaring "outside" when the tare includes it** misses the moment that unloads the steering
  axle and the kingpin.

The review also asked what an undeclared mass means. This ADR amends ADR-0069 section 3 on these
points (CLAUDE.md 2.1, DM-03).

## Decision Drivers

- Safety first (CLAUDE.md 2.1): a plan is never valid because the data were unclear.
- DM-03: never the optimistic assumption; missing data is flagged.
- Linearity: the axle checks evaluate each load at the worst corner of the mass ranges (ADR-0011,
  ADR-0015). A rule that stays linear keeps that exact and cheap.
- Independence (ADR-0004): engine and validator each implement the rule with their own code.
- Determinism (2.3): plans of vehicles without a declared bulkhead mass keep their bytes.

## Considered Options

- **U1: three-valued inclusion, unknown position over the whole cargo space, one box of
  variables.**
  - `in_tare` is `true`, `false` or unknown (`null`, the default).
  - An unknown weighing position lies anywhere in `[0, L]`.
  - An unknown inclusion adds a payload variable `o` in `[0, m]` that gives the `-m` back at the
    weighing point. `o = 0` is "in the tare" and `o = m` is "outside".
- **U2: three-valued inclusion checked as separate configurations** ("outside" and "in the tare"
  each checked in full, as for lift axles of unknown control, ADR-0064). This is exact, but it
  doubles the configurations per bulkhead: with three bulkheads, eight times every check.
- **U3: keep two values and the rail-only bound, warn.** No code change, but not conservative.

Chosen option: "U1", because it stays linear and needs no new configurations, and its box
contains both true cases at every weighing position. Each check at its worst corner is
therefore at least as strict as either case. The price is some over-conservatism: one corner
counts the bulkhead as payload and also moves the weighing point from front to rear. The user
removes that by declaring what is known.

## Decision Outcome

### 1. Fields

`BulkheadMass`:

| Field | Meaning |
| --- | --- |
| `mass_kg` | The bulkhead's mass. |
| `in_tare` | `true`, `false` or `null` (unknown, the default). |
| `tare_cog_x_cm` | Where its centre stood at weighing, 0 to the interior length. Not allowed with `in_tare: false`. |

### 2. Terms

The bulkhead is set with its centre at `s`; `L` is the interior length. The lever rule of spec
§5.2 applies to each term.

| Case | Terms |
| --- | --- |
| Outside the tare | `+m` at `s`, counted in the payload, the gross mass and the load curve. |
| In the tare, weighed at `r` | `+m` at `s`, `-m` at `r`. |
| Weighing position unknown | `+m` at `s`, `-m` at 0, and `v` in `[0, m]` acting `+v` at 0 and `-v` at `L`. |
| Inclusion unknown | The terms of "in the tare", plus `o` in `[0, m]` acting `+o` at the weighing point (0 when unknown), counted in the payload and the gross mass at `s` for the load curve. |

### 3. Undeclared mass

An undeclared mass stays a warning and is not modelled. There is no sourced default mass: the
40 to 100 kg of ADR-0062 is a secondary value, unverified. Inventing it would turn a flag into
hidden data.

The warning now says what this means: the bulkhead is "counted nowhere (not in the payload, the
gross mass or the axle loads)", and the user should declare the mass or check the vehicle. A
rule-set default can follow with a sourced value.

### 4. Warnings (`estimated_data`)

| Condition | Message |
| --- | --- |
| Mass not declared | `mass of bulkhead B1 not declared: it is counted nowhere …` |
| Inclusion unknown | `whether the registered tare includes bulkhead B1 is unknown: both cases are checked` |
| Weighing position unknown | `tare position of bulkhead B1 unknown: the worse end of the cargo space (0 to L cm) is used` |

### 5. Fail closed and the load distribution plan

- **Engine model without positions.** An engine `AxleModel` built without positions for a
  vehicle with a declared bulkhead mass refuses every unit ("bulkhead positions unknown"). It
  never checks as if the bulkhead were absent.
- **Load distribution plan (DO-02).** The plan's bulkheads are a fixed part of every state, so
  the printed curve holds for the plan's layout.

### 6. Deferred

The ADR-0069 section 3 presentation is deferred to plan step **P2.85**:

- a "bulkhead B1" or "bulkhead B1 shift" line in the figures;
- the remaining-payload figures (free space, variants, top bar) that subtract a payload
  bulkhead.

The capacities of the free spaces are already safe: they go through the axle model. The
remaining-payload figures overstate what is left by the bulkhead's mass until P2.85.

Implemented in P2.85 (2026-12-30): `PlanFigures.bulkheads` lists each declared mass with its
payload share (the whole mass outside the tare or when the inclusion is unknown, 0 in the
tare, shown as "in the tare (shifts the axle loads)" rather than a negative line), and
`PlanFigures.payload_used_kg` adds the shares to the goods. The free-space report and the
variants subtract them from the remaining payload; the engine and the validator compute them
each with their own code. The share counts whatever the layout, even before one is chosen: the
bulkhead is on board.

### Consequences

- Good: a bulkhead whose data are unclear can never make an unsafe plan pass. The user guide
  advice becomes "unsure: leave it unknown", which is conservative.
- Good: no new configurations, and the cost grows by at most three variables per bulkhead.
- Bad: with an unknown inclusion or position, plans are stricter than needed. Declaring the
  facts removes that.
- Neutral: plans whose vehicles declare no bulkhead mass keep their bytes.

### Confirmation

- Property tests, validator:
  - an unknown inclusion is never less strict than either case;
  - an unknown weighing position is never less strict than any position in `[0, L]`.
- Property tests, engine:
  - every plan with any mass declaration passes the validator, on a rigid truck and on a
    semi-trailer with its tractor;
  - a container counts a bulkhead outside the tare in its payload.
- A load distribution plan built with the layout refuses a state that `check_axles` refuses.

## More Information

- Amends ADR-0069 section 3. Related: ADR-0062 (movable bulkheads), ADR-0064 (configurations),
  ADR-0011 and ADR-0015 (worst corner).
- Requirements: RE-01, RE-03, TE-02, DO-02, DM-03.
- Plan steps: P2.82 (this rule), P2.85 (presentation), P2.84 (voids at bulkhead faces).
