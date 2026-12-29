---
status: accepted
date: 2026-12-29
---

# 0067 Openings in use: declared per plan and per stop, the rear only by default

## Context and Problem Statement

Plan step P2.73 implements option U2 that ADR-0061 deferred: which openings (rear, left, right,
roof) can be used at loading and at each stop. Until now every opening of the vehicle counts
(assumption U1): a plan may load a pallet through a curtain that cannot be opened at the dock,
or plan an unloading through a side door that opens onto the traffic. ST-05 names rear, side
and top loading "selon le véhicule"; the site decides which of them can really be used.

The questions are: what the default is when nothing is declared, which set each rule uses
(way in, delivery order, accessibility), how a declared side the vehicle does not have is
treated, and how engine and validator read the same input without sharing rule code
(ADR-0004).

## Decision Drivers

- Safety first (CLAUDE.md 2.1): when in doubt, the conservative reading; never guess site
  conditions (DM-03).
- Acceptance criterion of P2.73: a plan without a declared side or roof never uses it.
- Independent validation (ADR-0004), pure and deterministic packages (ADR-0005): any input
  order of a set gives byte-identical output.
- Explainability (OP-06): an assumed default and an ignored opening are reported.
- Additive public changes (ADR-0052).

## Considered Options

Default when no openings are declared:

- **D1.** The rear only.
- **D2.** Every opening of the vehicle (U1, today).
- **D3.** The rear only, unless the vehicle has no rear opening; then every opening.

Openings that count for accessibility (AD-04, customer access MA-08):

- **A1.** The intersection of the loading set and the set of every stop that has lines in the
  list.
- **A2.** The loading set only.
- **A3.** The union of the sets.

A declared side the vehicle does not have:

- **W1.** Ignored, with a notice.
- **W2.** The request is refused.

### Pros and cons of the rejected options

- **D2.** Good, because no plan changes. Bad, because it keeps the assumption that the site
  can open every curtain and side door; the domain expert recommends the rear only.
- **D3.** Good, because a curtainsider with a closed rear portal still gets a plan without any
  declaration. Bad, because it guesses the site conditions (DM-03) and breaks "a plan without a
  declared side or roof never uses it"; the API asks for the declaration instead (section 4).
- **A2.** Bad, because a unit accessible through the left curtain at the depot may be on board
  at a stop where only the rear can be opened: the adviser could not reach it there.
- **A3.** Bad, because it counts an opening that is not usable everywhere on the trip; it would
  only refuse less.
- **W2.** Good, because strict. Bad, because fleet lists and stored load lists are shared
  between bodies: a list declaring `left` would be refused for every van without a side door.
  Ignoring the opening only refuses more, and the notice makes it visible.

## Decision Outcome

Chosen option: "D1" with "A1" and "W1", because a plan then uses only the openings someone
declared usable, a unit kept accessible stays reachable at every stop of its trip, and shared
load lists keep working on every body.

### 1. Domain (`tlo_domain.load_list`)

- `OpeningSide` (StrEnum): `rear`, `left`, `right`, `top`, the names of `ways_in` (ADR-0061).
  A side names every opening on that wall; `top` names all roof openings.
- `LoadList.loading_openings: tuple[OpeningSide, ...] | None = None`: openings usable at
  loading. `Stop.openings: tuple[OpeningSide, ...] | None = None`: openings usable for
  unloading at that stop.
- When given: at least one, no duplicates (refused), stored in the fixed order `rear`, `left`,
  `right`, `top`, so any input order gives the same output (ADR-0005).
- `LoadList.sides_at_loading()` and `LoadList.sides_at_stop(stop_id)` return the declared set
  or `(rear,)`. This is a data default, like any field default, used by engine and validator
  alike; each package filters the vehicle's openings by side with its own code (ADR-0004).

### 2. Which set each rule uses

| Rule | Set |
| --- | --- |
| Door passage (`DOOR`), way in (`LOADING_ACCESS`, `NO_WAY_IN`), extreme-point starts, free-space reachability (CF-05), fill suggestions, rental door check, `static_fit` for dismantling (ADR-0066), `StepOut.ways_in` | loading set |
| Delivery order (LI-04) of a unit of stop `s`, against units of later stops and units without a stop | set of stop `s` |
| AD-04 and customer access (MA-08, ADR-0065) | intersection of the loading set and the set of every stop that has lines in the list; the roof never counts (ADR-0061) |

- Units without a stop need no way out.
- ADR-0065 states that a unit accessible at departure stays accessible for the trip. With
  stop sets that holds only because A1 takes the intersection; this ADR amends ADR-0065
  accordingly.
- An empty intersection: the unit has no way out and is not placed. Engine: `CUSTOMER_ACCESS`,
  or `INCOMPATIBLE_GOODS` for dangerous goods. Validator: the AD-04 or `customer_access` error
  "has no way out to a rear or side opening usable at loading and at every stop".
- The stop sets are read from the whole list, not from the units still on board: the set does
  not change while loading, so the engine and the validator see the same set.

### 3. Movable bulkheads

A movable bulkhead must not stand in a side door (ADR-0062). Every side opening of the vehicle
keeps counting for that rule, declared or not: a bulkhead in a door frame still blocks the door
physically, and the declared sets may change between plans.

### 4. Notices and empty sets

| Case | Engine | Validator | API |
| --- | --- | --- | --- |
| No set declared for loading or for stops with lines | one warning `openings_assumed` (ST-05, DM-03) naming every such place: "no openings declared for loading and stop S1: only the rear is used; declare the side or roof openings that can be opened (ST-05)" | - | - |
| Declared side the vehicle lacks | warning `openings_assumed` per place: "the vehicle has no {side} opening: ignored for loading (ST-05)" (or "for stop X") | - | - |
| Effective loading set has no opening of the vehicle | every unit unplaced as `does_not_fit_door` (no opening in use lets it pass) | `DOOR`: "does not pass through any opening open at loading (…)" | single-vehicle planner and variants (main vehicle): 422 "no opening of the vehicle is open at loading: declare loading_openings (the vehicle has left, right; …)" |
| Stop with units, effective set empty | delivery order reasons | delivery-order error | single-vehicle planner: 422 naming the stop |
| Effective loading set empty (fleet vehicle, rental candidate, extra variant vehicle) | warning `openings_assumed`: "no opening of the vehicle is open at loading (declared: rear; the vehicle has: left and right): nothing can be loaded (ST-05)" | - | - |
| A line with dangerous goods or `accessible`, and no rear or side opening open at loading and at every stop | warning `openings_assumed`: "… units to keep accessible cannot be placed (AD-04, MA-08, ST-05)"; the units are unplaced as `incompatible_goods` (now also traced to AD-04) or `customer_access` | - | - |

The extreme-point starts use only the side and roof openings of the loading set. The fleet
split's independent check (`split_problems`, ADR-0057) refuses a vehicle plan whose
`loading_openings` differ from the stored list's (`vehicle_list_changed`), like its stops.

The engine and validator behaviour is defence in depth behind the 422. In the fleet split an
empty effective set leaves that vehicle's units unplaced (it loads nothing); no 422.
Recomputing a plan rebuilds the `openings_assumed` notices from the list as it is now.
Plans stored before this decision carry lists without openings: read again, they are checked
with the rear only, so a stored side-loaded plan reads as refused and outdated until the list
declares its openings and the plan is computed again (the conservative outcome).

### 5. Public interface

| Code or field | Kind | Requirements |
| --- | --- | --- |
| `OpeningSide` | domain enum | ST-05 |
| `LoadList.loading_openings` | domain field, default `None` (rear only) | ST-05, ST-03 |
| `Stop.openings` | domain field, default `None` (rear only) | ST-05, LI-04 |
| `LoadList.sides_at_loading()`, `LoadList.sides_at_stop()` | domain methods | ST-05 |
| `ViolationCode.OPENINGS_ASSUMED` (engine notice) | warning | ST-05, DM-03 |
| 422 "declare loading_openings" | API error | ST-05 |
| `Drafts.loading_openings` (`POST /v1/load-lists/complete`) | API field, default `null` | ST-05 |
| "Openings in use" card of the load-list editor: "Openings used at loading" and one "Openings used at stop N" group per stop | web checkbox groups; nothing chosen shows and means the rear only | ST-05 |

OpenAPI, the generated web schema and the fr, de and en texts follow. The change is additive
(ADR-0052); its effect on plans is not (section 6).

### 6. Scenarios

- `tests/scenarios/curtainsider-side.json` (closed rear portal) declares `loading_openings`
  `left`, `right`; its results stay.
- `tests/scenarios/multi-stop.json`, `mixed-adr.json` and `fleet/fleet-distribution.json`
  declare `rear`, `left` (for loading and for each stop), the openings they used under U1.
- Every golden scenario keeps its metrics; the scenarios that declare nothing get the
  `openings_assumed` warning in their expected violation codes.
- The rental fixtures keep the default: a private user is assumed to load through the rear
  doors; a sliding side door counts only when declared. Their results are unchanged; they
  gain the notice.

### 7. Deferred

- `Stop.equipment` (tail lift, crane) with a `stop_equipment_not_checked` warning.
- A traffic-side warning for `left` or `right` at street stops (country dependent).
- Units of the same stop blocking each other.
- `ways_out` per stop in `StepOut`.

### Consequences

- Good, because a plan uses a side or roof opening only when someone declared it usable, and
  the steps never name an undeclared opening.
- Good, because an accessible unit stays reachable at every stop of its trip.
- Good, because shared load lists keep working on every body; an ignored side is reported.
- Bad, because rear-closed vehicles need a declaration before they get a plan, and existing
  plans with side loading change unless the sets are declared.
- Bad, because the intersection can leave out an AD-04 or customer-access unit that would be
  reachable at most stops.
- Neutral: the bulkhead rule ignores the sets (section 3).

### Confirmation

- Domain tests: empty set and duplicates refused, input order normalised, old JSON without the
  fields still valid, `sides_at_loading` and `sides_at_stop` defaults.
- Hypothesis properties in engine and validator (ST-05, ST-03, LI-04, AD-04):
  - without a declaration, no placement uses a `left`, `right` or `top` way and every
    `ways_in` lists `rear` only;
  - removing an opening from any set never turns an error into a pass;
  - every plan the engine returns passes the validator;
  - the input order of a set does not change the output.
- Golden scenarios as in section 6.
- API tests (`services/api/tests/test_openings_api.py`): a rear-closed vehicle without
  `loading_openings` gets 422, so does a stop with lines and no opening of the vehicle.

## More Information

Requirements ST-05, ST-03, LI-04, AD-04, MA-08, CF-05, DM-03. Builds on ADR-0004, ADR-0005,
ADR-0052, ADR-0061, ADR-0062, ADR-0065 and ADR-0066; amends ADR-0061 (assumption U1) and
ADR-0065 (accessibility for the trip). Plan step P2.73. The AD-04 reading (A1) should be
confirmed by the dangerous-goods safety adviser (AD-05). Decision support, not certification
(AR-07).
