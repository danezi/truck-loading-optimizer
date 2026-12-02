"""Load plans: placements, loading sequence, unplaced units, violations and provenance.

Requirements: CA-06, OP-05, OP-06, QL-03.

A :class:`LoadPlan` is what the engine proposes and the validator checks (ADR-0004). It holds:

- the inputs it was computed for (vehicle, optional tractor, load list, dismantled lines), so
  that an archived plan can be recomputed and re-checked identically (QL-03);
- one :class:`Placement` per placed unit: minimum corner, rotation (ADR-0009), loading rank,
  the units it rests on and the load it receives;
- one :class:`UnplacedUnit` per unit left out, with a typed reason (CA-06, OP-06);
- the :class:`Violation` list, each typed and traced to requirement IDs;
- the :class:`Provenance`: engine version, rule set and seed (OP-05, QL-03).

Every unit of the expanded load list is either placed or unplaced, exactly once. The model
checks this bookkeeping; whether a placement is *legal* is for the engine and the validator.
Serialising a plan gives the same bytes every time (:meth:`LoadPlan.to_json`): no timestamps,
no unordered collections.
"""

from __future__ import annotations

from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Final, Self

from pydantic import Field, Strict, model_validator

from tlo_domain.base import MAX_N, DomainModel, Label
from tlo_domain.geometry import Box, Point3
from tlo_domain.load_list import ExpandedUnit, Identifier, LoadList
from tlo_domain.orientation import rotate
from tlo_domain.rotation import Rotation
from tlo_domain.vehicle import Tractor, Vehicle, VehicleKind

__all__ = [
    "REASON_REQUIREMENTS",
    "VIOLATION_REQUIREMENTS",
    "LoadPlan",
    "Placement",
    "Provenance",
    "Severity",
    "UnplacedReason",
    "UnplacedUnit",
    "Violation",
    "ViolationCode",
]

UnitId = Annotated[str, Strict(), Field(min_length=3, max_length=300)]
Text = Annotated[str, Strict(), Field(min_length=1, max_length=1000)]


class UnplacedReason(StrEnum):
    """Why a unit was not loaded (CA-06, OP-06)."""

    NO_SPACE = "no_space"
    DOES_NOT_FIT_VEHICLE = "does_not_fit_vehicle"
    DOES_NOT_FIT_DOOR = "does_not_fit_door"
    NO_ALLOWED_ROTATION = "no_allowed_rotation"
    PAYLOAD = "payload"
    AXLE_LOAD = "axle_load"
    PACKAGING_STRENGTH = "packaging_strength"
    STACKING = "stacking"
    SUPPORT = "support"
    TIPPING = "tipping"
    DELIVERY_ORDER = "delivery_order"
    INCOMPATIBLE_GOODS = "incompatible_goods"
    TEMPERATURE = "temperature"
    ZONE = "zone"
    MISSING_DATA = "missing_data"
    LOWER_PRIORITY = "lower_priority"


class ViolationCode(StrEnum):
    """What a violation concerns. Each code traces to the requirements it checks."""

    OVERLAP = "overlap"
    OUT_OF_BOUNDS = "out_of_bounds"
    DOOR = "door"
    ZONE = "zone"
    ROTATION = "rotation"
    NOTHING_ON_TOP = "nothing_on_top"
    STACK_LEVELS = "stack_levels"
    CRUSH = "crush"
    SUPPORT = "support"
    PAYLOAD = "payload"
    AXLE_OVERLOAD = "axle_overload"
    AXLE_UNDERLOAD = "axle_underload"
    CENTRE_OF_GRAVITY = "centre_of_gravity"
    LOAD_CURVE = "load_curve"
    TIPPING = "tipping"
    DELIVERY_ORDER = "delivery_order"
    DANGEROUS_GOODS = "dangerous_goods"
    FOOD_SEPARATION = "food_separation"
    TEMPERATURE = "temperature"
    COMBINATION_NOT_CHECKED = "combination_not_checked"
    ESTIMATED_DATA = "estimated_data"
    MANDATORY_NOT_LOADED = "mandatory_not_loaded"
    DISMANTLING_NEEDED = "dismantling_needed"


#: Requirement IDs of the specification behind each reason (OP-06: every reason is traceable).
REASON_REQUIREMENTS: Final = MappingProxyType(
    {
        UnplacedReason.NO_SPACE: ("CA-01", "CA-06"),
        UnplacedReason.DOES_NOT_FIT_VEHICLE: ("FL-02", "CA-06"),
        UnplacedReason.DOES_NOT_FIT_DOOR: ("FL-02",),
        UnplacedReason.NO_ALLOWED_ROTATION: ("MA-04",),
        UnplacedReason.PAYLOAD: ("RG-01",),
        UnplacedReason.AXLE_LOAD: ("RE-01",),
        UnplacedReason.PACKAGING_STRENGTH: ("EM-01", "EM-03"),
        UnplacedReason.STACKING: ("MA-05",),
        UnplacedReason.SUPPORT: ("ST-01",),
        UnplacedReason.TIPPING: ("AR-04",),
        UnplacedReason.DELIVERY_ORDER: ("LI-04",),
        UnplacedReason.INCOMPATIBLE_GOODS: ("CO-01", "CO-02", "AD-02"),
        UnplacedReason.TEMPERATURE: ("TE-01",),
        UnplacedReason.ZONE: ("FL-07",),
        UnplacedReason.MISSING_DATA: ("DM-01",),
        UnplacedReason.LOWER_PRIORITY: ("SA-06", "CA-04"),
    }
)

#: Requirement IDs behind each violation code.
VIOLATION_REQUIREMENTS: Final = MappingProxyType(
    {
        ViolationCode.OVERLAP: ("CA-01", "QL-02"),
        ViolationCode.OUT_OF_BOUNDS: ("FL-02", "QL-02"),
        ViolationCode.DOOR: ("FL-02",),
        ViolationCode.ZONE: ("FL-07",),
        ViolationCode.ROTATION: ("MA-04",),
        ViolationCode.NOTHING_ON_TOP: ("MA-05",),
        ViolationCode.STACK_LEVELS: ("MA-05",),
        ViolationCode.CRUSH: ("EM-01", "EM-03"),
        ViolationCode.SUPPORT: ("ST-01",),
        ViolationCode.PAYLOAD: ("RG-01",),
        ViolationCode.AXLE_OVERLOAD: ("RE-01",),
        ViolationCode.AXLE_UNDERLOAD: ("RE-01",),
        ViolationCode.CENTRE_OF_GRAVITY: ("RE-02",),
        ViolationCode.LOAD_CURVE: ("RE-03",),
        ViolationCode.TIPPING: ("AR-04",),
        ViolationCode.DELIVERY_ORDER: ("LI-04",),
        ViolationCode.DANGEROUS_GOODS: ("AD-02",),
        ViolationCode.FOOD_SEPARATION: ("CO-01", "CO-02"),
        ViolationCode.TEMPERATURE: ("TE-01",),
        ViolationCode.COMBINATION_NOT_CHECKED: ("RG-01", "RE-01"),
        ViolationCode.ESTIMATED_DATA: ("DM-02",),
        ViolationCode.MANDATORY_NOT_LOADED: ("SA-06", "CA-06"),
        ViolationCode.DISMANTLING_NEEDED: ("LI-05",),
    }
)


class Severity(StrEnum):
    """``error``: the plan must not be used as is. ``warning``: it may be, with care."""

    ERROR = "error"
    WARNING = "warning"


class Placement(DomainModel):
    """Where and how one unit is loaded.

    ``position`` is the minimum corner of the placed box in the vehicle; ``rotation`` gives the
    pose (ADR-0009); the placed size is derived from the article and the rotation, never
    stored. ``loading_rank`` is the 1-based step in the loading sequence. ``supported_by``
    lists the units it rests on (all loaded before it); ``received_load_n`` the vertical load
    it carries from the units above, when computed (EM-03).
    """

    unit_id: UnitId
    position: Point3
    rotation: Rotation
    loading_rank: Annotated[int, Strict(), Field(ge=1, le=100_000)]
    supported_by: tuple[UnitId, ...] = ()
    received_load_n: (
        Annotated[float, Strict(), Field(ge=0, le=MAX_N, allow_inf_nan=False)] | None
    ) = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if len(set(self.supported_by)) != len(self.supported_by):
            raise ValueError(f"placement {self.unit_id}: supports must not repeat")
        if self.unit_id in self.supported_by:
            raise ValueError(f"placement {self.unit_id} cannot rest on itself")
        return self


class UnplacedUnit(DomainModel):
    """A unit left out, with its reason (CA-06, OP-06)."""

    unit_id: UnitId
    reason: UnplacedReason
    detail: Text | None = None

    @property
    def requirement_ids(self) -> tuple[str, ...]:
        """The requirements behind the reason."""
        return REASON_REQUIREMENTS[self.reason]


class Violation(DomainModel):
    """A rule the plan breaks, with the units concerned and the measured values.

    ``measured`` and ``limit`` are in ``unit_of_measure`` (e.g. ``kg``, ``N``, ``cm``, ``%``).
    """

    code: ViolationCode
    severity: Severity
    message: Text
    unit_ids: tuple[UnitId, ...] = ()
    measured: Annotated[float, Strict(), Field(allow_inf_nan=False)] | None = None
    limit: Annotated[float, Strict(), Field(allow_inf_nan=False)] | None = None
    unit_of_measure: Annotated[str, Strict(), Field(min_length=1, max_length=20)] | None = None

    @property
    def requirement_ids(self) -> tuple[str, ...]:
        """The requirements behind the violation."""
        return VIOLATION_REQUIREMENTS[self.code]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if len(set(self.unit_ids)) != len(self.unit_ids):
            raise ValueError("violation units must not repeat")
        values = (self.measured, self.limit)
        if any(v is not None for v in values) and self.unit_of_measure is None:
            raise ValueError("measured and limit values need their unit_of_measure")
        return self


class Provenance(DomainModel):
    """What computed the plan, so that it can be recomputed identically (OP-05, QL-03)."""

    engine_version: Annotated[str, Strict(), Field(pattern=r"^\d+\.\d+\.\d+([.+-][0-9A-Za-z.]+)?$")]
    rule_set_id: Identifier | None = None
    rule_set_version: Annotated[str, Strict(), Field(min_length=1, max_length=40)] | None = None
    seed: Annotated[int, Strict(), Field(ge=0, le=2**63 - 1)]

    @model_validator(mode="after")
    def _rule_set(self) -> Self:
        if (self.rule_set_id is None) != (self.rule_set_version is None):
            raise ValueError("rule_set_id and rule_set_version go together")
        return self


class LoadPlan(DomainModel):
    """A complete load plan with its inputs, results and provenance (CA-06, OP-05, QL-03).

    Bookkeeping invariants checked here: every expanded unit is placed or unplaced exactly once;
    loading ranks run from 1 without gaps; a unit rests only on placed units loaded before it;
    a tractor goes only with a semi-trailer.
    """

    name: Label
    vehicle: Vehicle
    tractor: Tractor | None = None
    load_list: LoadList
    dismantled_lines: tuple[Identifier, ...] = ()
    placements: tuple[Placement, ...] = ()
    unplaced: tuple[UnplacedUnit, ...] = ()
    violations: tuple[Violation, ...] = ()
    provenance: Provenance

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.tractor is not None and self.vehicle.kind is not VehicleKind.SEMI_TRAILER:
            raise ValueError("a tractor goes only with a semi-trailer")
        if len(set(self.dismantled_lines)) != len(self.dismantled_lines):
            raise ValueError("dismantled lines must not repeat")
        expected = [u.id for u in self.units()]
        placed = [p.unit_id for p in self.placements]
        left = [u.unit_id for u in self.unplaced]
        if len(set(placed + left)) != len(placed) + len(left):
            raise ValueError("a unit is placed or unplaced only once")
        missing = sorted(set(expected) - set(placed) - set(left))
        unknown = sorted(set(placed + left) - set(expected))
        if missing:
            raise ValueError(f"units neither placed nor unplaced: {', '.join(missing[:5])}")
        if unknown:
            raise ValueError(f"units not in the load list: {', '.join(unknown[:5])}")
        ranks = sorted(p.loading_rank for p in self.placements)
        if ranks != list(range(1, len(ranks) + 1)):
            raise ValueError("loading ranks must run from 1 without gaps or repeats")
        rank_of = {p.unit_id: p.loading_rank for p in self.placements}
        for p in self.placements:
            for support in p.supported_by:
                if support not in rank_of:
                    raise ValueError(f"{p.unit_id} rests on {support}, which is not placed")
                if rank_of[support] >= p.loading_rank:
                    raise ValueError(f"{p.unit_id} rests on {support}, which is loaded later")
        known = set(expected)
        for violation in self.violations:
            for unit_id in violation.unit_ids:
                if unit_id not in known:
                    raise ValueError(f"violation {violation.code} names unknown unit {unit_id}")
        return self

    def units(self) -> tuple[ExpandedUnit, ...]:
        """The expanded units of the load list, with the dismantled lines of this plan."""
        return self.load_list.expand(frozenset(self.dismantled_lines))

    def loading_sequence(self) -> tuple[Placement, ...]:
        """Placements in loading order (rank 1 first)."""
        return tuple(sorted(self.placements, key=lambda p: p.loading_rank))

    def placed_box(self, placement: Placement) -> Box:
        """The box a placement occupies in the vehicle (cm)."""
        article = {u.id: u.article for u in self.units()}[placement.unit_id]
        size = rotate(article.bounding_box(), placement.rotation.orientation)
        return Box(origin=placement.position, size=size)

    @property
    def has_errors(self) -> bool:
        """True if any violation is an error: the plan must not be shown as valid."""
        return any(v.severity is Severity.ERROR for v in self.violations)

    def to_json(self) -> str:
        """Canonical JSON: the same plan always gives the same bytes (OP-05)."""
        return self.model_dump_json()
