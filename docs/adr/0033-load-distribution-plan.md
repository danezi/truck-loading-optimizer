---
status: accepted
date: 2026-12-14
---

# 0033 Load distribution plan from the validator's own axle model

## Context and Problem Statement

A load distribution plan (DO-02, VDI 2700 sheet 4) shows the admissible payload for each
position of the load's centre of gravity along the cargo space. The admissible area is
bounded by the front axle or kingpin, the rear axle, the minimum steering and drive axle
loads, the payload and the gross weights. Plan step P1.33 adds it to the PDF load plan
(ADR-0032), with the load's own centre of gravity drawn and flagged when it lies outside.

The curve must apply the same limits as the check of a plan. Otherwise a load could be
inside the drawn area and still be refused, or worse, the reverse.

## Decision Drivers

- No second set of axle rules: one more implementation means one more way to differ
  (CLAUDE.md 2.2 asks for exactly two: the engine and the validator).
- Never optimistic: a curve point is never above what the check allows (CLAUDE.md 2.1).
- Explainable: say which limit bounds the payload where (CLAUDE.md 2.4).

## Considered Options

- Compute the curve with the validator's model: the payload as one mass at each position, and
  a bisection on "the axle checks find no error".
- Write the closed-form bounds again for each limit (front and rear axle, shares, kingpin,
  tractor axles, curve).
- Compute it with the engine's axle model.

## Decision Outcome

Chosen option: "the validator's model with a bisection".

- **Module.** `tlo_validator.distribution.LoadDistribution(vehicle, tractor, rules)`:
  - `point(x_cm)` gives the lowest and highest admissible payload at a position, the check
    a heavier payload fails first (`limited_by`), and that check's message 2 % above the
    limit;
  - `curve(samples)` samples the cargo space evenly and adds the supports inside it and the
    points of the manufacturer's load curve;
  - `admits(x_cm, mass_kg)` is exact, with no bisection: it runs the checks on that mass.
- **The same checks.** `tlo_validator.axles._check_state` is the single per-state check path
  of `check_axles` and of the curve: payload and gross weights, the tractor's weight,
  overload, underload, minimum shares and the load curve. A new axle or weight check added
  there reaches both. Operating masses and the tare split are taken at their worst case, as in
  the check of a plan. A property test confirms the agreement: for random positions and
  masses, `admits` equals "`check_axles` finds no error" on a plan with that mass as one unit
  (rigid truck, semi-trailer with tractor).
- **Interval.** The limits are linear in the payload, so the admissible masses at one position
  form an interval. The upper bound is bisected to 0.5 kg, always on the admissible side. If
  an empty vehicle is not admissible at a position (a minimum axle load), a first admissible
  mass is searched coarse to fine (payload / 2, / 4, 3 / 4, ... down to payload / 256) and the
  lower bound is bisected. The PDF then draws a dashed lower line and quotes the minimum load
  that sets it.
- **The coupling exception.** The minimum coupling load of a centre-axle trailer is
  `min(share x mass, cap)` (StVZO §44(3)): not linear, and the admissible masses can have a gap
  (the domain review's case: [0, 200] and [500, 550] kg). When the share can exceed the cap,
  the curve requires the cap alone, a stricter linear limit, so it remains one interval and
  never shows a refused mass. `admits` keeps the exact rule for the verdict of the load.
  The PDF says so under the diagram of such a vehicle, since a load the check admits can then
  lie outside the drawn area.
- **Drawn in conservative steps.** Between two samples the axle limits are hyperbolas, and a
  straight line between samples could overstate them. The area is drawn in steps instead
  (`conservative_steps`): each segment at the smaller maximum and the larger minimum of its
  two ends. Each single limit is monotone between samples (the supports and the points of the
  manufacturer's curve are samples), so a step is never above the limit. A test checks
  positions between the samples.
- **Not computable.** The whole plan is not drawn, with the reason, when the axle model cannot
  run:
  - a semi-trailer without its tractor (the tractor's axles limit the kingpin load);
  - more than two supports (RE-04);
  - an unknown tare split;
  - a legal limit or share missing from the rule sets (DM-03);
  - a vehicle without supports and without a load curve (a container: its distribution
    depends on the vehicle carrying it).
  The checks now report such gaps through `_Report.gap`, so the module can tell a gap from a
  limit that a mass exceeds.
- **In the document.** `Checked` carries the rule set it was checked with. The PDF shows:
  - the diagram: the admissible area shaded, the axles as triangles, and the load's centre of
    gravity in full and after each stop, numbered, with the highest declared masses (the
    check itself uses the mass ranges; states with estimated units say so);
  - a table of these states with mass, centre of gravity, the admissible range there, and
    "inside" or "OUTSIDE" (exact, through `admits`);
  - the spans of positions with the limit that applies there;
  - what the plan does not cover for this vehicle: a liftable axle (drawn lowered), the
    towing vehicle of a drawbar or centre-axle trailer, the carrier of a container, an
    estimated tare;
  - the data it is built from: each support with position, empty load, rated load and
    minimum load; payload, gross weight, tare and its source; the rule sets.
  A point outside is drawn in the warning colour and marked "!", so the colour is never the
  only sign. A plan the validator accepted always lies inside. The flag shows on plans
  printed with warnings, and it guards against a future difference between the checks.

### Consequences

- Good, because the curve and the plan check cannot disagree: they are the same code.
- Good, because each span says what limits the payload, with the validator's own message.
- Bad, because the steps lie a little below the true curve, and the coupling cap can hide
  admissible masses of a light centre-axle trailer: conservative by design.
- Bad, because the module reaches into private functions of `tlo_validator.axles`. Both
  modules are in the same package and are tested together.
- Bad, because a curve costs about 120 bisections: about 0.2 to 1 s on a laptop, up to twice as
  long when a minimum load applies (measured 2 s on a loaded machine). It runs on the plan
  worker pool with the PDF (ADR-0032, threat T17), under its wait limit.
- Neutral: the messages quoted in the spans stay in English until P1.37, like the other
  validator messages.

## More Information

Requirements DO-02, RE-01, RE-03, RG-01. Spec §5.2 (lever model). Module
`tlo_validator.distribution`; tests `packages/validator/tests/test_distribution.py` and
`services/api/tests/test_documents.py`. Related: ADR-0015 (axle checks), ADR-0032 (PDF).
