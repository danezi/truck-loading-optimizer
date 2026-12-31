---
status: accepted
date: 2026-12-04
---

# 0017 Tipping, wall blocking, voids and the decision-support notice

## Context and Problem Statement

Plan step P1.15 checks that units do not tip (AR-04), that walls can hold the load pressing on
them (AR-02) and that voids are filled or braced (AR-03, RP-04), with a chosen set of
acceleration coefficients (AR-01), and that every result says it is decision support (AR-07).
Lashing (AR-05) comes only in phase 2, so the rules must say when an unstable unit is still
acceptable. The specification lists tipping among the hard constraints (§6.2), but not sliding
or wall capacity. EN 12195-1, EN 12642, ISO 1496 and VDI 2700 are paid standards (risk R1).

## Decision Drivers

- Tipping is a hard constraint: never a warning.
- What the plan cannot prove (a gap, a curtain, an unknown capacity) must not count as safe.
- The notice must reach every user, whatever reads the plan.

## Considered Options

- Tipping as an error unless the unit is blocked by contact up to its centre of gravity; wall
  capacity and voids as warnings with hints; the notice as a fixed field of every plan
- Every securing finding as a warning, since lashing can fix it
- The notice as a violation

### Pros and cons of the rejected options

- **Everything as warnings.** Good, because a plan is rarely blocked. Bad, because §6.2 makes
  tipping a hard constraint, and lashing is not modelled yet.
- **Notice as a violation.** Good, because no model change. Bad, because a notice is not a
  breach: it would inflate violation counts and could be filtered away.

## Decision Outcome

Chosen option: "Tipping as an error unless the unit is blocked by contact up to its centre of
gravity; wall capacity and voids as warnings with hints; the notice as a fixed field of every
plan", because it keeps the hard constraint hard and never counts unproven securing as safe.

- **Coefficients.** Forward, rearward, and sideways the larger of the sliding and the tipping
  value; a missing `sideways_tipping_g` (or forward, rearward) value is a blocking gap, never a
  fallback to the sliding value.
- **Tipping.** `b >= c x h` (spec §5.3), with `b` to the edge of the support (the bearing base,
  or its part over the units below), the centre of gravity declared and turned with the unit or
  the box centre (said in the message). A lying cylinder has `b = 0` across its axis.
- **Blocked.** Contact within the tolerance only (a void up to `max_gap_cm` is reported but
  does not block); a chain of touching units ending at a rigid wall; against tipping the first
  contact covers the centre of gravity across and reaches its height (CTU Code and VDI practice,
  project rule). Curtains and open sides are no walls. A box, reefer or container wall counts
  as rigid and as high as the body even without a certificate; its capacity is then unknown
  and reported (`blocking_capacity`).
- **Wall capacity.** Declared strength, else EN 12642 L and XL or ISO 1496 shares of the rated
  payload, as rule-set data (`EN-12642`, `ISO-1496`); unknown for ISO 27956 without a declared
  value, none or unknown certification. Friction counts only when the floor's coefficient,
  `f_mu` and `c_z` are known. The units resting on a held unit push on the wall through it. A
  breach or an unknown capacity is the new warning `blocking_capacity`, with the floor friction
  that would suffice (`(c - capacity / (g m)) / (f_mu x c_z)`) when friction can count.
- **Voids.** The new warning `void` for each void above `max_gap_cm` and each row whose voids
  add up to more than `max_total_gap_cm` (15 cm, CTU Code practice) without a single void above
  `max_gap_cm`, with a hint whose bands are tunable rule-set values (30 and 60 cm); towards a
  curtain or an open side the hint is direct lashing.
- **Notice.** `DECISION_SUPPORT_NOTICE` is a fixed field of every `LoadPlan` (a plan with any
  other text is refused) and of every `SecuringReport`.

### Consequences

- Good, because a plan never shows an unblocked tall unit, a curtain or an unknown wall as
  safe, and the notice travels with every plan.
- Bad, because tall narrow units (a 60 x 60 x 180 cm fridge, b/h = 0.33) only pass in enclosed
  slots until lashing is modelled (AR-05, P2.08); a "secured by lashing" mode then needs its own
  decision.
- Bad, because certified wall strengths assume a spread load: a known limit. (A column of units
  was first checked unit by unit only; see the amendment below.)

### Confirmation

`packages/validator/tests/test_securing.py`: reference cases for the VDI and EN 12195-1
coefficients, pallets, declared centres of gravity, overhang, lying cylinders, blocking chains,
curtains, wall capacities with friction and caps, void hints, a property test against a
brute-force void sweep, monotonic coefficients, and the notice on every report. The
`domain-expert` agent reviewed the design.

## More Information

Specification §5.3, §6.2 (AR-01 to AR-04, AR-07, RP-04); EN 12195-1, EN 12642, ISO 1496-1,
VDI 2700, IMO/ILO/UNECE CTU Code (secondary sources, risk R1). ADR-0004, ADR-0008.

Amended 2026-12-31: a column of units is now checked as one block. Every unit is also checked
with everything resting on it (its stack): it stands when `sum(m_i x (b_i - c x h_i)) >= 0`,
each mass at the worst end of its band for that direction (ADR-0011). Blocking counts only
where a unit of the stack is held over a face reaching the stack's centre of gravity. The
validator applies this with its blocking rules; the engine credits only rigid walls and units
already on board, with a smaller contact tolerance. This closes the known limit above; it only
makes the rule stricter.
