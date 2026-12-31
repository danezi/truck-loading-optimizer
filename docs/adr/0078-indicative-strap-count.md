---
status: accepted
date: 2026-12-31
---

# 0078 Indicative strap count: top-over lashing per stack from EN 12195-1, the larger of two formula readings, shown as a validator warning

## Context and Problem Statement

AR-05 asks for an indicative number of straps, for friction (top-over) lashing or direct
lashing, from EN 12195-1, with configurable friction coefficients. ADR-0075 decided where the
values come from: the European Best Practice Guidelines (2014) first, the CTU Code second, every
value `verified: false` until the owner buys the standard. **What does the plan count, with
which formula, and where is it shown?**

The rules so far say when a unit is safe without securing: tipping (AR-04), wall blocking
(AR-02) and voids (AR-03), in the validator (ADR-0017). They give hints but no number of straps.

## Decision Drivers

- **Safety first.** An indicative count must never be lower than what the formulas give with
  the most conservative reading of each value and formula (ADR-0075 point 2).
- **Decision support.** The count is a proposal for a trained person, never a certificate
  (principle 8, AR-07).
- **Independent validation (ADR-0004).** The engine and the validator compute with their own
  code.
- **Honesty about scope.** What is not sized is said, not guessed.

## Considered Options

1. **Top-over lashing per stack, direct lashing as a tested formula only (chosen).**
2. **Top-over and direct lashing sized in every plan.** Direct lashing needs the anchor
   positions, the item's lashing points and two angles per leg; with assumed angles the result
   is not conservative, because a real leg can be almost useless.
3. **One count per row of units.** A row is not well defined across engine and validator, and a
   strap going down between two touching stacks is not realistic.

## Decision Outcome

Chosen option: "**1, top-over lashing per stack, direct lashing as a tested formula only**".

1. **Unit of counting: the stack on each floor unit.** A stack is a unit on the floor and every
   unit resting on it, directly or through others (the relation of the stack tipping check,
   ADR-0017 amendment). For each interface (the floor and every unit-on-unit contact) and each
   direction, the count is computed for the mass above that interface; the stack gets the
   largest. One strap works in every direction at once, so the counts are not added. A unit
   bridging two floor units counts in full in both stacks.
2. **Sliding, per interface and direction** (EN 12195-1:2010 as reproduced by the guidelines):
   `n = fs_d x (c_d - mu x c_z) x m x g / (k x mu x sin(alpha) x STF)`. Two readings are
   candidates: (A) without `f_mu`, (B) with `mu` replaced by `f_mu x mu`. Both are computed and
   the larger is kept (ADR-0075 point 2); (B) usually decides, and the count may fall once the
   standard settles the question. `m` is the high mass (ADR-0011).
3. **Sideways tipping** of the stack: `n_tip = 2 x (c_t x h - c_z x b) x m x g x fs_side /
   (k x STF x sin(alpha) x w)`, with `w` the stack's support width across, `b` the arm of its
   centre of gravity to the tipping edge and `h` its height. This is the more conservative of
   the variants known to the domain review. Forward and rearward tipping get no credit from
   top-over straps (their position along the length is unknown): the tipping rule of AR-04
   stays in force and an unstable unit remains a `tipping` error, never "solved" by straps.
   The moment is linear in each mass, so each unit takes the worst end of its mass band
   (ADR-0011): the high mass where its own term `c_t x h_i - c_z x b_i` overturns, the low mass
   where it stabilises, and nothing for a stabilising unit that also rests outside the stack.
4. **Blocking.** A direction needs no straps at an interface when the unit above it is held in
   that direction by a chain to a rigid wall whose capacity is known and sufficient (AR-02),
   for sliding and for sideways tipping alike. The capacity is judged at the lashing
   coefficient (raised for vans, point 7). An unknown or insufficient capacity, a curtain, an
   open side or a bulkhead face gives no credit. A stack free in some direction gets at least `min_top_over_lashings` straps (a
   project assumption: vertical shocks are not covered by `c_z` alone).
5. **Angle.** `alpha = min(max_vertical_angle_deg, geometric angle)`, the geometric angle
   being `atan(height of the floor unit / distance from it to the side wall)` on both sides,
   the smaller one (the leg runs from the floor at the wall to the top edge of the floor unit:
   the lower edge, conservative for smaller units on top). A low stack in the middle of a wide
   floor gets a flat angle and more straps.
6. **Friction.** `mu` comes from a new table by floor class and underside class (EN 12195-1
   Annex B as reproduced by the guidelines); an unknown underside or floor takes the lowest value
   of its row or column, flagged as assumed. A declared floor coefficient is used only where it
   is lower than the table (it is one value for every pair). Unit-on-unit interfaces take the
   lowest value for the upper unit's underside. Mapping: wooden floors and plywood count as
   plywood, a T-groove aluminium floor as grooved aluminium, smooth aluminium and steel as
   steel sheet, an anti-slip floor as `anti_slip_mat_min_friction`; a wooden underside as
   planed wood (sawn wood grips more but cannot be told apart), plastic as a plastic pallet,
   steel as a steel crate; every other underside or floor takes the lowest value and the
   warning says the factor was assumed.
7. **Vans of 3.5 t or less** (or an ISO 27956 body): the warning says EN 12195-1 may not apply
   (to verify against VDI 2700 sheet 16), and the sideways coefficients are raised to
   `light_vehicle_sideways_g` (0.8, a project assumption), never lowered (ADR-0075 point 3).
   Whether VDI 2700 sheet 16 also raises the forward coefficient for vans is open (R1).
8. **Where it is shown.** The validator reports one `lashing` warning per floor stack that
   needs straps: the count, the governing direction and interface with its inputs (`mu` and
   whether it was assumed, `f_mu`, mass, `c`, `fs`), the angle, "both legs tensioned (tension
   indicator and edge protectors)", "indicative, to be checked by a trained person, not a
   certification (EN 12195-1, AR-05, AR-07)", and the van flag where it applies. Warnings
   flow through the existing findings to the API, the screens and the PDF. A count above one
   strap per 50 cm of stack length adds "friction lashing impractical: block or lash directly".
9. **Direct lashing** is a pure function in both packages,
   `LC_required = m x g x (c_d - f_mu x mu x c_z) / (2 x n x (f_mu x mu x sin(alpha) +
   cos(alpha) x cos(beta)))`, tested on its own inputs, not applied to plans. Units that need
   it (tipping, a curtain or an open side) keep their existing hints.
10. **Engine.** The engine holds the same formulas in its own module, cross-checked with the
    validator's by a property test. The engine does not use them to place units yet: a
    "secured by lashing" mode needs its own decision (P2.86).
11. **New values** (all `verified: false`, sources naming document and section, project
    assumptions marked): `fs` forward 1.25, rearward 1.1, sideways 1.1 (higher is stricter);
    `k` 2.0, STF 2500 N (250 daN), LC 20 000 N, `alpha` cap 60 degrees, the friction table (lower
    is stricter); `min_top_over_lashings` 1 and `light_vehicle_sideways_g` 0.8 (higher is
    stricter). `f_mu` stays `friction_safety_factor`. `k` 2.0 is the reading of the 2010
    edition, which applies it together with `fs`; the 2004 edition used 1.5 without `fs`.
    Taking 1.5 together with `fs` would count both margins, so 2.0 is kept, on condition that
    both legs are tensioned: the warning says so (tension indicator, edge protectors). The
    exact sections of the guidelines for the friction table are still to be named (R1).

### Consequences

- Good: a count a trained person can check, with its formula, inputs and reading stated; never
  lower than either reading of the standard.
- Good: no new interface for clients: the count travels as a validator finding.
- Bad: reading (B) can give up to about twice the EN count until the standard is bought; the
  engine gives no lashing credit yet, so stacks that would be safe when strapped stay unplaced
  until P2.86.
- Bad: direct lashing is not sized in plans.
- Neutral: the screens and the PDF show the warning text; a dedicated strap figure in the UI is
  left to a later step.

### Confirmation

- Hand-computed reference cases in the engine and the validator (1 % on forces, exact integer
  boundaries): sideways sliding with both readings, forward at 60 degrees, `mu` above `c/c_z`,
  sideways tipping, blocking at a headboard, a van.
- Property tests: the count never falls when `c`, `fs`, a mass or `1/k` rises and never rises
  when `mu`, `f_mu`, STF, the angle or `c_z` rises; engine and validator formulas agree; a van
  never gets fewer straps than the same vehicle above 3.5 t.
- Plan tests: a wall of unknown capacity gives no tipping credit, a van wall is judged at the
  raised coefficient, tipping takes the worst end of each mass band, an undeclared floor
  material is flagged as assumed, a van by weight alone is flagged.
- Every new value is `verified: false` with a source (rule-set data tests).
- The domain-expert agent reviewed the design and the implementation.

## More Information

- [ADR-0075](0075-en-12195-1-source.md) (sources), [ADR-0017](0017-tipping-blocking-voids.md)
  (tipping, blocking, voids), [ADR-0011](0011-shared-data-preparation.md) (mass bands),
  [ADR-0004](0004-independent-validator.md).
- European Commission, European Best Practice Guidelines on Cargo Securing for Road Transport
  (2014); IMO/ILO/UNECE CTU Code (2014), Annex 7. Both secondary to EN 12195-1:2010.
- Plan steps: P2.29 (this), P2.30 (securing equipment), P2.86 (lashing credit in the engine).
