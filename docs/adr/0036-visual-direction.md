---
status: accepted
date: 2026-12-16
---

# 0036 Visual direction: Studio, with the dock tablet of B and the dimensioned views of A

## Context and Problem Statement

Plan step P1.36 is a design gate: the look is chosen before the screens of Phase 1 are built, so
that tokens, 3D scene and components are designed once (ER-01, ER-04). Three directions were drawn
with the same two loads, see [Three visual directions](../design/index.md).

## Decision Drivers

- The quality described in `CLAUDE.md` section 8c: a premium product with a realistic, clean scene.
- The loading bay: gloves, distance, sunlight (ER-01).
- Private users must recognise their own things without training.
- 30 frames per second with 500 items on a standard tablet.

## Considered Options

- **A, Drawing:** the load plan as a technical drawing.
- **B, Dock:** road signs and dock markings.
- **C, Studio:** the load as a product photograph.
- **C with parts of A and B**, redrawn in the look of C.

## Decision Outcome

Chosen option: "C with parts of A and B".

The owner saw the three directions and this recommendation on 2026-12-16 and answered to go on
without naming another one. The owner's standing rule for Phase 1 is to take the recommended
option, so it was taken. The choice can be changed with a new ADR; it is cheapest before P1.37.

- **Look everywhere:** C. Inter, the current tokens with the blue accent, floating panels, real
  materials (cardboard, wood, wrapped pallets), soft shadows, a dark evening theme.
- **Tablet at the loading bay:** layout and sizes of B. The stop on top, the distance to the front
  wall as the largest figure, one wide confirm button.
- **Final control view:** next to the 3D picture, the side and top views of A, to scale and with
  dimensions.
- **One design system:** only layout and sizes come from A and B. Colours, typeface and stop
  colours are always those of C. IBM Plex and Barlow do not enter the app.
- **Stops** carry their number on every piece as well as their colour, so colour is never alone.
- **Weak devices:** if the frame rate is missed, ambient occlusion goes first, then soft shadows.
  The content of the scene never changes.

### Consequences

- Good, because the existing tokens and components (ADR-0035) stay valid.
- Good, because the loading bay gets the most readable of the three tablets.
- Bad, because C costs the most graphics power; the frame rate has to be measured in the 3D steps.
- Bad, because thin details of C are harder to see in sunlight; the tablet mode has to be tried
  outdoors before release.
- The mock-ups stay in `apps/web/design/` as a record. They are not reused as code.
