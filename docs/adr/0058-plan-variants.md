---
status: accepted
date: 2026-12-28
---

# 0058 Plan variants: fixed engine presets composed by the API, every variant validated and stored on its own, one common indicator set computed from the checked plans

## Context and Problem Statement

Plan step P2.28 implements CA-05 (could): "compare several plan variants, e.g. maximum fill vs
fastest loading", and extends LO-03 (should): "side-by-side comparison of 2 or 3 categories: what
fits, what remains, free space". The plan step names three variants: maximum fill, fastest
loading and fewest vehicles. The acceptance criteria are: each variant passes the validator, and
the comparison shows the same indicators for all variants.

What exists:

- `build_plan` (ADR-0018 to ADR-0021) with `EngineParameters`: `objective` (count, volume,
  weight, value, priority), `builder` (`extreme_points`, `walls`, `best`), `starts`, `iterations`
  and `time_budget_s`. The walls builder (ADR-0020) builds runs of identical units (same article,
  same stop) as walls and layers.
- `split_load` (ADR-0057) assigns a list to the fewest (or cheapest) offered vehicles, one
  `build_plan` result per vehicle; `POST /v1/splits` (P2.27) re-checks its bookkeeping
  (`split_problems`), validates every vehicle plan before storing any, and refuses the whole split
  when one plan is refused.
- `POST /v1/plans` stores one plan with its status; `plan_figures` (CF-06 top bar) and
  `final_indicators` (CF-06, free space confirmed by the validator's `check_free_spaces`) are
  computed in the API from the checked plan, never taken from the engine (ADR-0037).
- `POST /v1/rental` (ADR-0025) answers plans without storing them.
- There is no loading-time model. The specification lists "estimated loading time" and "number
  of handlings" only as soft criteria (section 6.2), and names as the basis of fast loading
  "identical parcels grouped" (section 6.1, item 4) and "wall or layer construction ... faster to
  carry out for the forklift driver" (section 6.3). It gives no time per unit, per handling or
  per vehicle type; DO-06 (loading time on a dashboard) is a measured figure, not a model.

Questions: what does each variant mean in engine settings? How is "fastest loading" shown
without inventing a time model? When does "fewest vehicles" apply? Which API shape, which
indicators, and what happens when a variant is refused or equals another?

## Decision Drivers

- Safety first and independent validation (CLAUDE.md section 2): every variant plan is an
  ordinary engine result re-checked by the validator; a refused variant is never shown as an
  option. No new safety rule.
- Explainability (principle 4): each variant says how it was computed (its engine parameters);
  no figure suggests a precision it does not have (no minutes without a sourced model).
- Same indicators for all variants (acceptance criterion), computed by the API from checked plans
  (ADR-0037), whatever the number of vehicles.
- Determinism (ADR-0005): same input and seed give the same variant plans.
- Threat T17: a request that computes several plans is bounded in time.
- One pull request: no engine change, no database migration, reuse of the split checks and the
  split screen's pieces.

## Considered Options

- **A.** A new route `POST /v1/variants` that runs fixed presets through the existing `Planner`
  port (`build` twice, `split` once), checks and stores every variant on its own, and answers one
  common indicator set per variant.
- **B.** The same route, but the presets live in a new engine function
  `tlo_engine.variants.compute_variants` behind a new `Planner.variants` method.
- **C.** No new route: the web app calls `POST /v1/plans` (with a new `builder` field) twice and
  `POST /v1/splits` once, then compares the answers.

And for storage:

- **S1.** Store every accepted variant plan, like splits.
- **S2.** Store nothing and let the user keep one variant with a second call that computes it
  again (or sends it back).

### Pros and cons of the rejected options

- **B.** Good, because the presets are pure and testable in the engine. Bad, because they are
  product choices, not placement logic: the engine already has every setting they need, and a
  composite engine result would duplicate the split's types for little gain. The API keeps the
  checks either way. Can be moved later behind the same API contract.
- **C.** Good, because no new route. Bad, because three requests are neither bounded together
  (T17) nor atomic, the indicators would be computed or merged in the client (ADR-0037 forbids
  it), and the "same as" detection would need client-side plan comparison.
- **S2.** Good, because nothing is stored that the user does not keep. Bad, because a variant
  could not be opened in the plan view (3D, PDF, loading steps, free spaces) before keeping it,
  which is what a comparison is for; computing it again only gives the same plan without a time
  budget (a searched variant could differ from the one compared), and sending a plan back from
  the client opens a path for plans the engine never computed.

## Decision Outcome

Chosen option: "A. a new route composing fixed presets in the API" with "S1. store every
accepted variant plan", because it needs no engine change, reuses the split's checks and the
existing plan view, keeps every indicator on the server side, and fits one step.

### Variants (presets, in this fixed order)

| Kind | Engine call | Meaning |
| --- | --- | --- |
| `max_fill` | `build`, `objective=volume`, `builder=best`, `iterations=search_iterations` of the request (time budget as `POST /v1/plans`) | Maximum loaded volume in the chosen vehicle. |
| `fast_loading` | `build`, `objective=volume`, `builder=walls`, `starts=1`, `iterations=0` | Runs of identical units built as walls and layers (spec 6.1 item 4, 6.3). No search, so the wall layout is not reshuffled. |
| `fewest_vehicles` | `split`, `objective=vehicle_count`, `keep_together` of the request; each vehicle plan with the engine defaults (`objective=volume`, `builder=best`, no search), the settings of `max_fill` without search | The list over the fewest of the offered vehicles (ADR-0057). |

- All variants use the request's seed. Priorities, hard constraints and the delivery order are
  the same for all: a preset only changes how the engine orders and builds, never which rules
  apply.
- `fewest_vehicles` runs only when the request offers at least one vehicle besides the main
  one; otherwise it is listed in `skipped` with the reason `needs_two_vehicles`. With one vehicle
  the honest answers are the single-vehicle variants (or rental two trips, ADR-0025), not a
  "fewest vehicles" result of one.
- **Fast loading is shown as a handling proxy, never as a time.** The indicator
  `handling_runs` counts, along each vehicle's loading sequence (`LoadPlan.loading_sequence()`),
  the maximal runs of consecutive steps with the same article, the same stop and the same placed
  size, summed over the vehicles. This is the key the walls builder groups units by
  (`construct.py`), so the indicator measures what the builder does; two rotations that give the
  same box are no change, while a unit turned to another placed size is (re-gripping, another
  fork-entry side). Fewer runs means fewer changes of article or orientation for the loader. The
  UI labels it "article or orientation changes" (fr "changements de référence ou d'orientation",
  de "Artikel- oder Lagewechsel") with the note "not a time estimate"; it is not the "number of
  handlings" of section 6.2, where every unit is one handling. It ignores how units are handled
  (fork-lift or by hand) and the loading height. A time in minutes needs a sourced model and an
  ADR of its own.

### API (module `tlo_api.variants`, router added in `main.py`)

`POST /v1/variants`, tag `plans`, scope `plans:write`, roles `WRITE_ROLES`, idempotent
(`Creator`, ADR-0052); 201 with the answer, or 202 with a job (`_answer`, ADR-0030).

- `VariantsRequest` (`extra="forbid"`): `name: Label`, `load_list_id`, `vehicle_id` (the vehicle
  of the single-vehicle variants), `extra_vehicle_ids: list[uuid]` (0 to
  `MAX_FLEET_VEHICLES - 1`, unique, not `vehicle_id`; offered to `fewest_vehicles` with
  `vehicle_id`), `seed`, `search_iterations` (0 to 100 000, `max_fill` only), `keep_together`
  (default `stop_and_group`), `rule_sets`. No costs: the cost objective stays with
  `POST /v1/splits`.
- Rights: as `POST /v1/splits`: every vehicle through `_vehicle`, the list through `_load_list`,
  `_may_store` for each vehicle's site with the list's customer, before the work and again when
  storing.
- `VariantsOut`: `variants: list[VariantOut]` (in preset order, only the variants computed),
  `skipped: list[SkippedOut]` (`kind`, `reason`: `needs_two_vehicles` or `time_limit`).
- `VariantOut`: `kind: VariantKind`, `status: PlanStatus`, `same_as: VariantKind | None`,
  `parameters: list[Parameter]` (the engine settings used, as recorded in the plan provenance),
  `plans: list[VariantPlanOut]` (`plan_id`, `vehicle_id`, `vehicle_name`, `status`, `figures:
  PlanFigures`; one entry for a single-vehicle variant), `figures: VariantFiguresOut | None`,
  `left_over: list[LeftOverOut]` (`line_id`, `designation`, `priority`, `pieces`: units of the
  list in no plan of the variant, per line and priority, in list order), `problems: list[str]`.
  A refused variant has `plans=[]`, `figures=None`, `left_over=[]` and its problem codes.
- `VariantFiguresOut`, the common indicator set, the same fields for every variant:
  `vehicles_used`, `units_loaded`, `units_total` (the units of the whole list, excluded line
  pieces included), `mandatory_left`, `mass_kg` (upper ends of mass ranges, summed),
  `payload_kg` (of the vehicles used, summed), `volume_share` (sum of loaded bounding boxes over
  the sum of interior volumes of the vehicles used), `floor_share` (sum of the footprints of
  units standing on the floor over the sum of floor areas), `remaining_volume_cm3` and
  `unusable_volume_cm3` (sums of the CF-06 final indicators; `null` when any vehicle's
  indicators are not confirmed by the validator), `remaining_weight_kg` (payload minus the
  upper ends of the mass ranges, summed), `axle_highest_share` (highest `load_kg / limit_kg`
  over every support of every vehicle with the full load, the departure state only; `null` when
  no support has a limit; the validator checks every state and the minimum axle loads),
  `handling_runs`. The remaining figures are sums over the vehicles: space left in one vehicle
  cannot take goods of another, so the UI says "sum over the vehicles, see each plan". Sums use
  `math.fsum`. Each field is computed in the API from the checked plans with `plan_figures`,
  `final_indicators` and two new pure helpers in `figures.py` (`floor_share`,
  `handling_runs`); nothing is read from an engine report.

### Rules

1. **Check before store.** Every variant is computed, then checked (single plans with `check`;
   `fewest_vehicles` with `split_problems` and `check` of each vehicle plan, refused as a whole
   when one fails, as `POST /v1/splits`). Only then are the accepted variants stored, in preset
   order. A refused variant stores nothing and passes on nothing but its problem codes
   (`plan_refused`, `vehicle_plan_refused` or a split bookkeeping code); the other variants are
   still shown, since each is an independent alternative. A single-vehicle variant whose plan
   holds another list than the stored one is refused (`plan_list_changed`): its left-over units
   are read from that list. When the engine refuses the data for one variant, only that variant
   is refused (`engine_refused`); when it refuses every variant, the request answers 409 like
   `POST /v1/plans`, since the data must be fixed.
2. **Status.** `validated`, `incomplete` (a mandatory unit left out, a vehicle plan incomplete,
   or the split stopped at its budget or time limit) or `refused`, as `POST /v1/plans` and
   `POST /v1/splits`. The comparison never shows a refused variant as an option.
3. **Identical variants.** Two variants are identical when their plans, in order, are on the
   same fleet vehicles (record identifiers: two trucks with the same specification are different
   trucks) and have the same placements and unplaced units (canonical JSON, names and provenance
   excluded). The later one gets `same_as` the earlier kind and reuses its stored plans: one plan
   is stored once.
4. **Stored plans.** Named `"<name> - max fill"`, `"<name> - fast loading"` and
   `"<name> - fewest vehicles - <vehicle>"` (shortened to 120 characters like split plans).
   Single-vehicle variants keep `load_list_id` (they plan the whole list and can be recomputed);
   vehicle plans of `fewest_vehicles` are stored without it, as split plans. Each stored plan
   emits `plan.ready` (ADR-0053).
5. **Time limit (T17).** The whole request is bounded by `TLO_PLAN_SPLIT_LIMIT_S`. It is checked
   before each variant starts; `fewest_vehicles` gets the time left as its `time_limit_s`. A
   variant not started is listed in `skipped` with `time_limit`.
6. **Determinism.** Presets, order and identical-variant detection are fixed; with
   `search_iterations=0` and without reaching the time limit, the same request and seed give
   byte-identical variant plans (`model_dump_json`). Stored plan identifiers differ per call;
   a repeated `Idempotency-Key` replays the first answer.

### Web app

- Route `/plans/variants` (planner routes, next to `/plans/split`), page
  `apps/web/src/features/variants/VariantsPage.tsx` with `variants.ts` (request, types, job
  polling as `split.ts`). Entry points: a "Compare variants" button on the plans list and
  `?list=` in the address, as the split page.
- Form: list, name, main vehicle, optional further vehicles (the vehicle checkbox list of the
  split page, extracted into a shared component), keep-together choice shown only when further
  vehicles are chosen.
- Result: one comparison table, a column per variant (status badge, "same as" note, parameters
  on demand, a link to each stored plan), a row per field of `VariantFiguresOut`, the same rows
  for every column; a refused column shows the refusal instead of figures; skipped variants are
  listed with their reason. The best value of a row is marked with an icon and text, never by
  colour alone, and only among the variants that load every mandatory unit (specification
  section 6.1 ranks the mandatory units above the objective). The axle row gets no marker: every
  validated plan is within the limits, and a "best" would suggest the others are less safe. Narrow screens scroll the table with the indicator column fixed. The
  decision-support notice of the plan pages is shown. Every figure comes from the server.

### Consequences

- Good, because each variant rests on the existing engine and validator: no new rule, no new
  check, no engine change.
- Good, because the indicator set is the same for one vehicle and several, and comes from checked
  plans only.
- Good, because "fast loading" is explained by what the engine actually does (walls, runs of
  identical units) and measured by a countable proxy, not an invented time.
- Bad, because one comparison stores up to two plans plus one per vehicle of the split, and the
  API has no route to delete a plan; unused variants stay in the plan list, as split plans do.
  A delete route or a retention rule is left to the owner (threat model T17).
- Bad, because variants are stored one transaction each: a database failure part-way keeps the
  variants stored so far while the caller gets an error (threat model T04).
- Bad, because `fast_loading` can load fewer units than `max_fill` (walls waste space on mixed
  loads), and the greedy split can use more vehicles than an optimal split (ADR-0057). The
  comparison shows both, which is the point of comparing.
- Neutral: three computations run in sequence, so the route usually answers 202 with a job;
  OP-01 applies to each plan, not to the comparison.

### Confirmation

- API tests (`services/api/tests/test_variants.py`, markers CA-05 and LO-03): every variant of
  three golden scenarios (`truck-7t5-mixed`, `van-parcels`, `multi-stop`) is checked by the
  validator with no error other than mandatory units left over; every variant carries the same
  `VariantFiguresOut` fields; `fewest_vehicles` is skipped with one vehicle; identical variants
  give one stored plan and `same_as`, while the same placements on another truck stay a plan of
  their own; a planner fake returning a bad plan for one variant refuses it, stores nothing for it
  and still stores the others; an engine refusing one variant refuses only that one, and refusing
  every variant answers 409; a bad split refuses `fewest_vehicles` as a whole; the time limit
  skips the variants not started; rights (404, 403) as splits; a replayed idempotency key; the
  202 job path; the same request and seed give byte-identical stored plans.
- Unit and property tests (`test_figures.py`): `handling_runs` is 0 for an empty plan, 1 for one
  unit, the number of kinds when the sequence is grouped, and between the kinds and the units
  for any loading order (Hypothesis); `floor_share` counts only units on the floor and stays
  between 0 and 1 for any subset of placements (Hypothesis).
- Web: vitest for the table (same rows in every column, best markers, refused and same-as
  columns, skipped list, engine settings on demand), axe without issues in Storybook, one
  Playwright flow per theme (compare, then open a variant) and the ui-designer review.
- The domain-expert agent reviewed the presets and the proxy (2026-12-28): grouping key and
  wording of the proxy, the axle and remaining-capacity labels and the best markers follow its
  remarks.

## More Information

Requirements CA-05, LO-03, CF-06, CA-03, OP-05. Builds on ADR-0004, ADR-0005, ADR-0020,
ADR-0030, ADR-0037, ADR-0052 and ADR-0057. Plan step P2.28; closes epic P2.06 with it. The
fast-loading proxy and the variant presets are to be reviewed with the domain-expert agent.
Decision support, not certification (AR-07).
