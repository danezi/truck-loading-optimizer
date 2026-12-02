# Domain model

The domain model lives in `packages/domain` (Pydantic models). It is the only code shared by the
engine and the validator. This page lists the main entities of the specification (§10.2); the
models are implemented step by step in Phase 1 and documented here as they land.

## Units and conventions

| Quantity | Internal unit | Notes |
| --- | --- | --- |
| Length | cm (float) | Converted from mm, m or inches only at the boundary |
| Mass | kg | |
| Force | N | Securing forces, packaging strength |
| Position | (x, y, z) in cm | x from the headboard toward the doors, y from the left wall, z from the floor |

Variable names carry the unit when it is ambiguous, e.g. `height_cm`, `max_payload_kg`.
Missing or estimated values are never silently replaced: they are flagged as such.

### Conversion at the boundary (`tlo_domain.units`)

Values from users, files and integrations are converted once, when they enter or leave the
system. The units are defined exactly; the factors are stored as the nearest double:

| Quantity | Accepted units | Factor to the internal unit |
| --- | --- | --- |
| Length | `mm`, `cm`, `m`, `in`, `ft` | 0.1, 1, 100, 2.54, 30.48 cm |
| Mass | `g`, `kg`, `t`, `lb` | 0.001, 1, 1000, 0.453 592 37 kg |
| Force | `N`, `daN`, `kN`, `kgf`, `lbf` | 1, 10, 1000, 9.806 65, 4.448 221 615 260 5 N |

`daN` is the unit of lashing capacity (LC) and standard tension force (STF) in EN 12195-1.
NaN, infinities, booleans and strings are rejected with `UnitConversionError`, and so is a
result that would overflow. Property tests check that every conversion round-trips within a
relative error of 10⁻¹².

## Core value types (`tlo_domain`)

All domain models derive from `DomainModel`: immutable, strict (no string where a number is
expected, but integers are accepted for floats) and closed (unknown fields are rejected).

| Type | Fields | Notes |
| --- | --- | --- |
| `Point3` | `x_cm`, `y_cm`, `z_cm` | Finite, within ±10 km: positions and offsets |
| `Dimensions` | `length_cm`, `width_cm`, `height_cm` | Greater than 0, at most 10 km; `volume_cm3`, `footprint_cm2` |
| `Box` | `origin: Point3`, `size: Dimensions` | Axis-aligned; `origin` is the front, left, bottom corner; `max_corner_cm`, `center_cm` (tuples), `volume_cm3` |
| `Orientation` | `LWH`, `WLH`, `LHW`, `HLW`, `WHL`, `HWL` | Which original dimension lies along x, y and z |

`rotate(dimensions, orientation)` gives the placed size of an item. `distinct_orientations`
lists the orientations that give *different* placed sizes, in the canonical order above: one for
a cube, three for a square base, six otherwise. Its optional `allowed` argument receives the
orientations permitted by the loading rules.

The domain package holds value types only, **never rule logic** (ADR-0004). Checks such as "no
overlap", "inside the body" or "this side up" are written twice, independently, in the engine
and in the validator.

## Main entities

```mermaid
erDiagram
    VEHICLE_MODEL ||--o{ VEHICLE : "is instance of"
    SITE ||--o{ VEHICLE : hosts
    ARTICLE ||--o{ MEASUREMENT : "measured by"
    SHIPMENT }o--o{ ARTICLE : contains
    LOAD_PLAN }o--|| VEHICLE : uses
    LOAD_PLAN }o--o{ SHIPMENT : loads
    LOAD_PLAN ||--o{ PLACEMENT : contains
    LOAD_PLAN }o--|| RULE_SET : "checked against"
    LOAD_PLAN ||--o{ CORRECTION : "corrected by"
```

| Entity | Key attributes |
| --- | --- |
| Site | Address, docks, time zone, default rule sets |
| Vehicle model | Type, usable dimensions, doors, gross vehicle weight, tare, axles, body certification, lashing points, load curve |
| Vehicle | Registration, model, site, availability, deviations from the model |
| Article | Reference, unit type, dimensions, weight, content, packaging, BCT/ECT, orientation, stacking, ADR, temperature range |
| Measurement | Article, source (photo, LiDAR, station), values, confidence, validated by, date |
| Shipment | Lines (article, quantity), stop, priority, delivery window, customer requirements |
| Load plan | Vehicle, shipments, objective, parameters, engine and rule versions, status |
| Placement | Plan, item, position x/y/z, orientation, loading rank, supports, load received, securing instruction |
| Rule set | Country or customer, version, effective date, content (weights, axles, ADR, compatibilities) |
| Correction | Plan, user, action, reason, date |
