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
