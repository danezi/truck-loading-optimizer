---
status: accepted
date: 2026-12-17
---

# 0039 3D scene of the load plan

## Context and Problem Statement

Plan step P1.39 replaces the flat drawing in the plan workspace by a 3D picture (SI-01) in the look
of ADR-0036: the vehicle with its axles at their true positions, walls that open, realistic goods and
soft shadows. 500 units have to stay smooth (NF-03) on a laptop without a separate graphics card.

## Decision Drivers

- The picture must not say anything the plan does not say (CLAUDE.md 2.5).
- 60 frames per second with 500 units on a mid-range laptop, 30 on a tablet.
- No requests to other servers, no foreign assets (privacy, threat T29).
- The plan stays usable without 3D graphics, with a keyboard and with gloves.

## Considered Options

- One mesh per unit with line edges, as in most examples.
- One instanced mesh per surface, with edges and labels drawn in the shader.
- A ready-made 3D viewer with models of vehicles.

## Decision Outcome

Chosen option: "one instanced mesh per surface", with react-three-fiber, drei and postprocessing as
named in CLAUDE.md section 8c.

- **Frame of reference.** Everything inside the scene uses the coordinates of the plan (cm, x to the
  doors, y from the left wall, z up). One group turns them into those of three.js, so no other code
  converts.
- **What is true and what is drawn.** Cargo space, doors, forbidden zones, axles, kingpin, coupling,
  goods and their places come from the data. Cab, wheels, track width where it is not
  known, chassis and surfaces are an illustration, and the screen says so; no drawn part reaches into
  the cargo space. Where the distance between the axles of a group is not known,
  131 cm is drawn and the screen says that too. The vehicle is worked out in a pure function
  (`vehicle-parts.ts`) that the tests compare with the data. Forbidden zones that are bodies (wheel
  arch, bulkhead, refrigeration unit) are solid; air that has to stay free is see-through and never
  hides the load.
- **Goods.** All units with the same surface are one draw call, whatever their number. The shader adds
  sharp edges, the number of the stop on its colour, quiet grey for units that are not selected, and
  flat cut faces. Surfaces are drawn by our own code at run time; there is nothing to download.
- **Walls.** They are drawn from their inner side only, so whatever stands between the viewer and the
  load is open from every direction. They can also be see-through or hidden. A section cuts walls,
  zones and goods at a distance from the front wall; floor and frame stay as a reference. The picture
  says where the cut is, and that the selected item lies behind it when that is so.
- **Frames on demand.** Nothing is drawn while nothing changes. Shadows are computed only when the
  scene itself changes, not when the view turns; this alone brought the frame time with 500 units from
  about 28 to 12 ms.
- **Weak devices.** The frame time is measured while the user turns the view. If the middle one of 24
  frames is longer than 1/30 s, ambient occlusion goes first, then shadows and fine pixels. The content
  never changes. Very slow devices are found after four frames.
- **Limits.** A vehicle has at most 20 openings and 100 zones (domain model): every check and the scene
  go through these lists, so an endless one would freeze them (threat T17).
- **Licence.** `postprocessing` has the Zlib licence, which is permissive and OSI-approved. It is added
  to the licence list of the dependency review.
- **No reflection on the floor**, although CLAUDE.md 8c names a subtle one: it would draw the whole
  scene twice, and the Studio look (ADR-0036) stands on soft shadows on a bright ground.
- **Fallback.** Without WebGL 2 the drawing from the side and from above takes its place (ADR-0037).
  After an error, a failed download or a lost graphics context it does too, with a button to try again. It can also be chosen, and the choice is
  remembered.
- **Without a mouse.** Ready-made views, turning, zooming, walls and section are buttons and native
  controls; the views are also commands. Items are chosen in the load list. The picture itself is one
  image with a description for screen readers.
- **Loading.** three.js and the scene are a separate file of about 400 kB (compressed), loaded when a
  plan is opened.

### Consequences

- Good, because 500 units need as many draw calls as 50 (test), and run at about 75 frames per second
  on integrated graphics, see the [benchmark](../reports/3d-scene-benchmark.md).
- Good, because the axles of every vehicle kind are tested against the data, as is that containers and swap bodies have none.
- Bad, because the shader changes parts of three.js' own material: an update of three.js needs a look
  at the pictures (`e2e/visual.spec.ts`).
- Bad, because the first opening of a plan loads 400 kB more.
- Bad, because CI has no graphics card: the frame rate is measured by hand with `pnpm bench:scene`.

## More Information

Spec SI-01, NF-03, FL-07. Related: ADR-0009 (rotations), ADR-0034, ADR-0036, ADR-0037.
