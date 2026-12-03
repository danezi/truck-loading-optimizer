---
status: accepted
date: 2026-12-02
---

# 0009 Placement rotations: 24 signed axis permutations

## Context and Problem Statement

`tlo_domain.orientation.Orientation` has six values: the axis permutations that say which
original dimension (length, width, height) lies along x, y and z. A permutation fixes the placed
size of an item, which is all the bounding-box search needs, but it does not fix the physical
pose. Each permutation matches four proper rotations, which differ by half turns (180°) about
the placed axes, so there are 24 axis-aligned rotations in total. For example, `LWH` is the item
as described, but also the same item turned by 180° on the floor, or upside down.

The difference matters as soon as the item is not symmetric:

- an off-centre centre of gravity (MA-06) moves with the rotation, and with it the axle loads
  (RE-01) and the tipping check (AR-04);
- handling and lashing points (MA-06, ST-03) end up on a different face;
- "this way up" (MA-04) cannot be expressed: with permutations only, the plan cannot say whether
  a box stands on its base or on its lid.

The engine and the validator are independent (ADR-0004) and must agree on the pose of every
placed item, and the loading crew must be told exactly how to place it. How does a placement
(plan step P1.05) record the pose of an item?

## Decision Drivers

- Safety first: the CoG position, the up direction and the position of lashing points must be
  known exactly, never guessed (CLAUDE.md section 2.1).
- Engine and validator must read one unambiguous definition of the pose (ADR-0004), and the
  step card must show the crew the same pose.
- Invalid poses (mirror images, which no real item can take) must be impossible or rejected at
  the boundary.
- Determinism and stable plan format: same input, same rotation; an archived plan keeps its
  meaning (OP-05, QL-03, ADR-0005).
- Explainability: a violation or an unplaced item names the rotation it concerns (CA-06, OP-06).
- The bounding-box search stays cheap: most items are symmetric and need only the six sizes.

## Considered Options

- Permutation plus axis signs, stored as two fields `orientation` and `axis_signs`, with a
  check that the combination is a proper rotation
- One closed `Rotation` value with the 24 signed permutations, from which the permutation and
  the signs are derived
- Permutation plus a "turn" index (0 to 3) relative to a base rotation chosen per permutation
- A 3x3 rotation matrix (or a quaternion) stored on each placement
- Permutation only; the engine and the validator take the worst case over the four variants

### Pros and cons of the options

- **Permutation plus axis signs (two fields).** Explicit and readable in JSON; the search filters
  on `orientation` directly. Half of the 48 combinations are mirror images, so every model that
  holds the pair needs a cross-field check, and every consumer (API, web app, imports of edited
  plans, SI-06) must repeat it.
- **One closed `Rotation` value.** Same meaning as the two fields, but only the 24 valid poses
  can be written: an enumeration rejects a mirror image at parsing, like any unknown value. One
  field on the placement, a canonical order for deterministic search, a value that is stable in
  archived plans. The permutation and the signs are still available as derived properties.
- **Permutation plus turn index.** Compact, but the four variants of a permutation are not
  quarter turns about one axis (a quarter turn about z changes the permutation); they are the
  identity and three half turns about x, y or z, applied to a base rotation that must be chosen
  arbitrarily for each permutation. The index has no physical meaning on its own and is easy to
  misread in two independent implementations.
- **Rotation matrix or quaternion.** Directly usable by the 3D view, but floating-point and
  open: non-orthogonal, slightly off or non-axis-aligned values can be written and would need
  snapping and validation; the rest of the model (axis-aligned `Box`) cannot handle them anyway.
- **Worst case over the four variants.** No new field, conservative for axle loads and tipping.
  But the crew still has to be told how to place the item, "this way up" cannot be enforced at
  all, handling and lashing points cannot be shown, and the worst case wastes capacity on every
  item with an off-centre CoG.

## Decision Outcome

Chosen option: "One closed `Rotation` value with the 24 signed permutations", because it keeps
the meaning of the proposed permutation-plus-signs design while making mirror images impossible
to represent, and it gives the engine, the validator, the API and the web app one stable,
explicit value to agree on.

- **Value.** `tlo_domain.rotation.Rotation` is a string enumeration of the 24 proper
  axis-aligned rotations. Each value lists, for the placed x, y and z axes in that order, a sign
  and the source dimension: `+L+W+H` is the item as described, `-W+L+H` is the item turned by
  90° to the left on the floor (seen from above), `+L-W-H` is the item upside down. The value
  format is part of the plan format and is never changed (QL-03).
- **Meaning of a sign.** For placed axis `j` with source dimension `s`, sign `+1` means the
  source dimension runs in the positive direction of `j`, `-1` that it runs backwards. A point
  `p` given in the item's own frame (as the centre of gravity, handling and lashing points of an
  `Article` are) lies at this offset from the minimum corner of the placed box:

    `offset_j = p[s]` if the sign is `+1`, `offset_j = dims[s] − p[s]` if it is `−1`

  where `dims` is the item's bounding box in its own frame. Its position in the vehicle is the
  placement's minimum corner plus this offset.
- **Proper rotations only.** A combination is valid when the parity of the permutation times the
  product of the signs is `+1`; this gives exactly 24 values. Even permutations: `LWH`, `HLW`,
  `WHL`; odd permutations: `WLH`, `LHW`, `HWL`.
- **Derived data (pure geometry, no rule logic).** `Rotation` exposes `orientation` (the
  permutation, i.e. the existing `Orientation`), `axis_signs`, the 3x3 integer `matrix` (for
  the web app and for tests) and the position of the original height axis: **upright** (height
  along +z), **upside down** (height along −z) or **lying** (height along x or y). The domain
  also provides `place_point(point, dimensions, rotation)` implementing the formula above, and a
  constructor from `(orientation, axis_signs)` that rejects mirror images with an explicit error.
- **Canonical order.** Rotations are ordered by permutation (in the order of `Orientation`), then
  z sign (`+` first), then y sign (`+` first). The first rotation of each permutation keeps the
  z and y signs positive and is its **canonical rotation**: `+L+W+H`, `-W+L+H`, `-L+H+W`,
  `+H+L+W`, `+W+H+L`, `-H+W+L`. The engine uses it unless the pose matters, and breaks ties in
  this order (OP-05).
- **Placements.** A placement stores the minimum corner of the placed box and its `rotation`.
  The placed size is derived with `rotate(dimensions, rotation.orientation)`, not stored, so the
  two can never contradict each other.
- **Upright requirements.** "This way up" (`OrientationRules.this_side_up`) and the shapes that
  only stand on their base (pallet, vertical cylinder, bag, IBC, machine, roll cage) require an
  **upright** rotation. `OrientationRules.allowed` keeps listing permutations; a rotation is
  allowed when its permutation is allowed and the upright requirement, if any, holds. These are
  rules: the engine and the validator implement them independently (ADR-0004).
- **Search.** `distinct_orientations` stays as it is: the bounding-box search works on the six
  permutations and their sizes. When an item has an off-centre centre of gravity, handling or
  lashing points, or an upright requirement, the engine chooses among the four rotations of the
  permutation it selected; otherwise it records the canonical rotation.
- **Independent transform in the validator.** The validator does not call `place_point`: it maps
  points with its own implementation based on `Rotation.matrix` (`R · p + t`). Both forms give
  bit-identical results, because a negated term added to `dims[s]` equals `dims[s] − p[s]` in
  IEEE 754 arithmetic. A cross-check test compares them for all 24 rotations, so a bug in the
  shared helper cannot pass unnoticed into the axle-load and tipping rules.
- **Explanations.** Violations and reasons for unplaced items that concern the pose name the
  rotation and the requirement (MA-04, MA-06), e.g. "no upright rotation fits" (CA-06, OP-06).

- **Up axis per shape** (added with P1.10). "Upright" means the shape's up axis points to +z:
  `H` for every shape except a cylinder described lying, whose axis `L` points up when it
  stands on its end (`shape.up_axis()`, `Rotation.stands_on(up)`). A drum described lying that
  must stay upright therefore stands on its end; one that may only lie cannot be placed.

### Consequences

- Good, because the position of the centre of gravity, of handling and lashing points and the up
  direction of every placed item are defined exactly, for the engine, the validator, the step
  card and the 3D view.
- Good, because a mirror image or a made-up pose is rejected at parsing, in Python (Pydantic) and
  in TypeScript (Zod enumeration).
- Good, because symmetric items cost nothing: the search still works on six sizes and records
  the canonical rotation.
- Bad, because "this way up" now requires a stricter check than "height along z": an item that
  was upright with permutations only can be upside down with rotations, so both the engine and
  the validator must check the z sign. `OrientationRules` and the article documentation, which
  say that axis-aligned orientations never turn an item upside down, must be updated in P1.05.
- Bad, because the deduplication of `distinct_orientations` by size hides poses that differ only
  in the CoG position (e.g. a cube with a low CoG laid on its side). The engine may miss a better
  plan for such items; this costs fill rate, never safety, because the validator checks the
  rotation actually recorded.
- Bad, because the value strings (`+L+W+H`) contain signs; they are safe in JSON and CSV but must
  be URL-encoded in query strings.

### Confirmation

- `packages/domain/tests` check, over all 24 values: every rotation is proper (integer matrix,
  determinant +1, orthonormal), all are distinct, they are closed under composition, the
  canonical order and the canonical rotations are as listed above, the constructor rejects the
  24 mirror images, `place_point` maps the corners of the bounding box onto the corners of the
  placed box and keeps distances, and JSON round-trips are exact (OP-05).
- A hypothesis property test checks that `place_point` agrees exactly with the matrix form and
  that every point inside the item stays inside the placed box.
- Planned with the validator (P1.10) and the physics steps (P1.13, P1.15): validator rule
  tests (MA-04) reject an upside-down item with "this way up" and an upright-only
  shape that is lying or upside down. A golden scenario with a machine whose CoG is off-centre,
  placed in its four rotations of one permutation, checks the axle loads (RE-01) and the tipping
  check (AR-04) against hand-computed values.
- The engine/validator cross-check of ADR-0004 includes the transform of points.
- A contract test checks that the web app's table of the 24 rotations and their matrices matches
  the domain.

## More Information

Specification §3.2 (MA-04, MA-06), §3.4 (CA-06), §5.2 (RE-01), §5.3 (AR-04), §5.5 (ST-03),
§6.4 (OP-05, OP-06), §9.6 (QL-03). The 24 rotations are the rotation group of the cube (the signed permutation matrices of
determinant +1). Related: [ADR-0004](0004-independent-validator.md) (independent validator),
[ADR-0005](0005-determinism-policy.md) (determinism).
