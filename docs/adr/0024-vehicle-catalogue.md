---
status: accepted
date: 2026-12-06
---

# 0024 Vehicle catalogue with a source per value

## Context and Problem Statement

Plan step P1.23 asks for a library of standard models (standard and mega semi-trailer, 7.5 t
rigid truck, 3.5 t van, 20', 40' and 40' high cube containers) and rental categories with
interior dimensions, door opening, payload and licence (FL-08, LO-01). Every figure needs a
verified source or a flag; nothing may be invented (LO-09, CLAUDE.md section 2.5). The
project has no partner rental companies yet, and the standards behind containers (ISO 668,
ISO 1496) are paid documents (risk R1).

Public pages give some figures (interior dimensions, volumes) and leave others out (door
openings, tare, axle data). Some give only a maximum ("up to 3,050 mm, depending on coupling
height").

## Decision Drivers

- No invented values: a gap stays a gap until someone fills it.
- Safety first: a value that is too large (interior height, payload) is worse than one too
  small. When sources disagree, the smaller value is kept.
- A person confirms flagged data before a plan uses them.
- Models are copyable and adjustable (FL-08); a fleet vehicle is a copy of a model with its
  deviations (ADR-0008).

## Considered Options

- A catalogue of partial entries with a status per value, built into a vehicle on demand
- Complete `Vehicle` records with typical values for the gaps
- Wait for partner data before shipping a catalogue

### Pros and cons of the rejected options

- **Typical values for the gaps.** Good, because every model is usable at once. Bad, because
  it invents door sizes, tares and axle data, against LO-09 and the safety principle.
- **Wait for partners.** Good, because only verified data. Bad, because FL-08 and LO-01 are
  must-haves of Phase 1, and the format and the checks would not exist when the data arrive.

## Decision Outcome

Chosen option: "partial entries with a status per value", because it ships every figure we
can source and makes every gap and every unverified figure visible.

- **Values.** An entry lists every catalogue field once (interior length, width and height,
  rear door width and height, gross vehicle weight, tare, payload, load volume, pallet spaces)
  as a `CatalogValue`, plus the licence. The status is `verified` (manufacturer or partner
  confirmation), `unverified` (a cited secondary source with its URL and reading date),
  `derived` (computed from other values or a cited rule, e.g. gross mass = tare + payload, or
  the licence category from Directive 2006/126/EC), `user` (entered when adjusting a copy) or
  `missing` (no value). A note says what was chosen between disagreeing sources, or what the
  source leaves open.
- **Conservative choices.** Between two sources the smaller dimension, door and payload are
  kept. A height printed only as a maximum that depends on the coupling is not taken: it stays
  missing. So is a required value printed only as approximate ("around 1,500 kg",
  "approx. 2.2 m"), which may be above the real one, and a value the page does not tie to a
  variant. A payload range keeps its lower end. Informative fields (load volume, pallet
  spaces) keep approximate figures with a note.
- **Copy and adjust.** `adjust` copies an entry under a new identifier and replaces values
  with the user's (status `user`); the copy is validated, the original stays unchanged. A
  derived value whose inputs the user changes becomes missing unless the user enters it too
  (gross mass = tare + payload no longer holds).
- **Vehicle.** `to_vehicle` builds a `Vehicle` only when every required value is present,
  and only with `accept_unverified=True` when one of them is unverified, so that the UI asks a
  person to confirm the flagged figures. The rear door is centred; the tare always counts as
  estimated (a catalogue or user figure is not proven to be the vehicle's registration; the
  vehicle screens of P1.38 may record where a user's tare comes from). Axle data are never catalogued: the caller passes the
  supports of the actual vehicle (a semi-trailer needs its kingpin; the engine plans a road
  vehicle only with supports).
- **Shipped data.** Read on 2026-12-06 from Mainfreight and Shapiro (containers), Schmitz
  Cargobull (semi-trailers) and Enterprise UK (rental categories); all `unverified`. No value
  is `verified` and a test keeps it so until a confirmation exists. The 7.5 t truck and the
  3.5 t van have no usable sourced figure yet (the van page does not label its variants):
  their values are missing, their licence category is derived from Directive 2006/126/EC.

### Consequences

- Good, because the catalogue never presents an estimate as a fact, and the gaps are explicit.
- Good, because a partner's data can replace a value one field at a time, with its status.
- Bad, because only the containers are complete today: the other entries need the user's
  values (doors, weights, axle data) before a plan can be computed. This weighs on rental mode
  (P1.24) and is a risk for the Phase 1 gate (R1).
- Neutral: the UI shows each value's source and flag with the vehicle screens (P1.38; the
  display criterion was moved there from P1.23).

## More Information

Requirements: FL-08, LO-01, LO-09. Module `tlo_domain.catalog`, data
`tlo_domain/data/vehicle_catalog.json`. Decision support, not certification (AR-07): the
plate and papers of the actual vehicle always prevail.
