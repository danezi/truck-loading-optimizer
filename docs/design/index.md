# Three visual directions

Plan step P1.36 asks for three different looks before the screens are built. The
recommended mix (C with parts of A and B) was taken, see
[ADR-0036](../adr/0036-visual-direction.md). It drives the design tokens, the 3D scene and every
screen of Phase 1.

All pictures show the same two loads: a round with 50 pieces for three stops on an 18 t truck, and
a private move with 20 items (the data now holds 19: since the loading-access rule of
[ADR-0061](../adr/0061-side-and-top-loading.md) the engine's loading order leaves one moving box
without a free way in, so the sample has one box fewer; the box itself would fit). Each direction also brings ideas of its own, such as the dimensioned
views in A or the free space drawn in 3D in C. Both loads are made up. The figures are
not: the engine planned both loads and the independent validator found no error in them. Its
warnings are shown on the screens: gaps in the round, and in the move gaps, missing securing and
more weight on the left side than recommended.

The pictures are drafts. Nothing in them can be clicked, and the wording is not final.

| | A, Drawing | B, Dock | C, Studio |
| --- | --- | --- | --- |
| Idea | The load plan as a technical drawing | Road signs and floor markings | The load as a product photograph |
| Best at | Exact positions and dimensions | Reading from a distance, with gloves | First impression, recognising real goods |
| Weakest at | Private users may find it technical | Looks loud in an office all day; yellow has to mean place, first stop, warning and main button | Fine details are harder to see in sunlight |
| 3D cost on a tablet | Lowest | Low | Highest (soft shadows, reflections) |
| Stops shown by | Pattern and tint | Strong colour and a large number on each piece | Numbered label on each piece |
| Typeface | IBM Plex Sans | Barlow | Inter (already in the app) |

## Recommendation

**Direction C, with two parts taken from the others:**

- the **tablet screen of B** for the loading bay, because large figures and strong contrast
  matter most there (ER-01);
- the **side and top views with dimensions of A** in the final control view, because they show
  exact positions better than a 3D picture.

Both parts are redrawn in C: its colours, its typeface and its stop colours apply everywhere, and only
layout and sizes come from A and B. Otherwise the product would carry three design systems. This is
how the tablet would look:

![Recommended tablet: layout of B in the look of C](studio-mix.webp)

C is closest to the quality described in `CLAUDE.md` section 8c, and it shows cartons, crates and
pallets as people know them, which helps private users. Its risk is speed: the target is 30 frames
per second with 500 items on a tablet. If that is not reached, shadows and reflections are
switched off on weak devices; the look then moves closer to B.

## A, Drawing

Thin ink lines, one red pen for the piece in question, and views drawn to scale. The dark theme is
a blueprint. The side view and the top view share one axis, and the line between them measures the
floor each stop takes.

![Direction A, planner in the light theme](drawing-planner.webp)
![Direction A, planner in the dark theme](drawing-planner-dark.webp)
![Direction A, loading step 17 of 50](drawing-step.webp)
![Direction A, final control view](drawing-control.webp)
![Direction A, tablet at the loading bay](drawing-tablet.webp)
![Direction A, private move on a phone](drawing-mobile.webp)

## B, Dock

Stops look like yellow town signs, the top bar like a motorway sign, and green always means "go" or
"put it here". Goods that are already loaded turn grey, so the next piece stands out. On the tablet
the distance to the front wall is the largest figure on the screen.

![Direction B, planner in the light theme](dock-planner.webp)
![Direction B, planner in the dark theme](dock-planner-dark.webp)
![Direction B, loading step 17 of 50](dock-step.webp)
![Direction B, final control view](dock-control.webp)
![Direction B, tablet at the loading bay](dock-tablet.webp)
![Direction B, private move on a phone](dock-mobile.webp)

## C, Studio

The truck stands in a calm room with soft light, and the panels float over it. Goods look like what
they are: cardboard, wood, wrapped pallets. The timeline is a strip of small pictures of the truck
at each step.

![Direction C, planner in the light theme](studio-planner.webp)
![Direction C, planner in the dark theme](studio-planner-dark.webp)
![Direction C, loading step 17 of 50](studio-step.webp)
![Direction C, final control view](studio-control.webp)
![Direction C, tablet at the loading bay](studio-tablet.webp)
![Direction C, private move on a phone](studio-mobile.webp)

## How the pictures are made

```sh
uv run python tools/design/sample_plans.py   # plans the two loads, writes apps/web/design/data/
cd apps/web && pnpm design                   # renders the 19 pictures to docs/design/
```

The mock-ups live in `apps/web/design/`. They are not part of the app and will not be reused as
code; the screens are built from the components of the design system. Fonts and licences are listed
in [Assets and their licences](../assets.md).

One limit of the engine shaped the samples: it only loads goods that stand safely on their own
(AR-04), and gives no credit for straps or neighbours. A fridge or a tall cabinet is refused. The private move
therefore contains only low furniture.
