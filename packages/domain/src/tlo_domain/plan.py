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

from pydantic import Field, PrivateAttr, Strict, computed_field, model_validator

from tlo_domain.article import DataSource
from tlo_domain.base import MAX_N, DomainModel, FiniteCm, Label
from tlo_domain.geometry import Box, Point3
from tlo_domain.load_list import ExpandedUnit, Identifier, LoadList, Priority, Quantity
from tlo_domain.orientation import rotate
from tlo_domain.rotation import Rotation
from tlo_domain.vehicle import Tractor, Vehicle, VehicleKind

__all__ = [
    "DECISION_SUPPORT_NOTICE",
    "HARD_CONSTRAINT_CODES",
    "REASON_REQUIREMENTS",
    "REQUIRED_ACTION_CODES",
    "VIOLATION_REQUIREMENTS",
    "EdgePurpose",
    "EquipmentItem",
    "EquipmentKind",
    "ExcludedLine",
    "LoadPlan",
    "Parameter",
    "Placement",
    "Provenance",
    "Severity",
    "Strap",
    "UnplacedReason",
    "UnplacedUnit",
    "Violation",
    "ViolationCode",
]

UnitId = Annotated[str, Strict(), Field(min_length=3, max_length=300)]
Text = Annotated[str, Strict(), Field(min_length=1, max_length=1000)]


#: The notice every plan carries (AR-07, CLAUDE.md section 2.8). Translations use the key
#: ``plan.decision_support_notice``; the text itself never changes with the plan.
DECISION_SUPPORT_NOTICE: Final = (
    "Decision support only: a trained person must check and approve this load plan and its "
    "load securing before loading. It is not a certification of load securing."
)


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
    FLOOR_LOAD = "floor_load"
    MISSING_DATA = "missing_data"
    LOWER_PRIORITY = "lower_priority"
    NO_WAY_IN = "no_way_in"
    LOADING_DIRECTION = "loading_direction"
    CUSTOMER_ACCESS = "customer_access"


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
    LOAD_ON_TOP = "load_on_top"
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
    ADR_REVIEW_REQUIRED = "adr_review_required"
    VOID = "void"
    BLOCKING_CAPACITY = "blocking_capacity"
    DISMANTLING_NEEDED = "dismantling_needed"
    FLOOR_LOAD = "floor_load"
    FLOOR_NOT_CHECKED = "floor_not_checked"
    FORKLIFT_FLOOR_LOAD = "forklift_floor_load"
    ERGONOMIC_HEIGHT = "ergonomic_height"
    ERGONOMICS_NOT_CHECKED = "ergonomics_not_checked"
    LOADING_ACCESS = "loading_access"
    BULKHEAD_POSITION = "bulkhead_position"
    AIRFLOW = "airflow"
    LOADING_DIRECTION = "loading_direction"
    CUSTOMER_ACCESS = "customer_access"
    PARTIAL_OBJECT = "partial_object"
    DISMANTLED_PARTS = "dismantled_parts"
    OPENINGS_ASSUMED = "openings_assumed"
    REACH_ASSUMED = "reach_assumed"
    LASHING = "lashing"
    LASHING_REQUIRED = "lashing_required"
    STRAP_PLACEMENT = "strap_placement"
    EQUIPMENT = "equipment"
    ANTI_SLIP_REQUIRED = "anti_slip_required"
    EDGE_PROTECTOR_REQUIRED = "edge_protector_required"
    LOCKING_BAR_REQUIRED = "locking_bar_required"


#: Requirement IDs of the specification behind each reason (OP-06: every reason is traceable).
REASON_REQUIREMENTS: Final = MappingProxyType(
    {
        UnplacedReason.NO_SPACE: ("CA-01", "CA-06"),
        UnplacedReason.DOES_NOT_FIT_VEHICLE: ("FL-02", "CA-06"),
        UnplacedReason.DOES_NOT_FIT_DOOR: ("FL-02", "ST-03"),
        UnplacedReason.NO_ALLOWED_ROTATION: ("MA-04",),
        UnplacedReason.PAYLOAD: ("RG-01",),
        UnplacedReason.AXLE_LOAD: ("RE-01",),
        UnplacedReason.PACKAGING_STRENGTH: ("EM-01", "EM-03"),
        UnplacedReason.STACKING: ("MA-05",),
        UnplacedReason.SUPPORT: ("ST-01",),
        UnplacedReason.TIPPING: ("AR-04",),
        UnplacedReason.DELIVERY_ORDER: ("LI-04",),
        UnplacedReason.INCOMPATIBLE_GOODS: ("CO-01", "CO-02", "AD-01", "AD-02", "AD-04"),
        UnplacedReason.TEMPERATURE: ("TE-01",),
        UnplacedReason.ZONE: ("FL-07",),
        UnplacedReason.FLOOR_LOAD: ("ST-02", "FL-05"),
        UnplacedReason.MISSING_DATA: ("DM-01", "SA-05"),
        UnplacedReason.LOWER_PRIORITY: ("SA-06", "CA-04"),
        UnplacedReason.NO_WAY_IN: ("ST-03", "ST-05"),
        UnplacedReason.LOADING_DIRECTION: ("MA-08", "MA-04"),
        UnplacedReason.CUSTOMER_ACCESS: ("MA-08",),
    }
)

#: Requirement IDs behind each violation code.
VIOLATION_REQUIREMENTS: Final = MappingProxyType(
    {
        ViolationCode.OVERLAP: ("CA-01", "QL-02"),
        ViolationCode.OUT_OF_BOUNDS: ("FL-02", "QL-02"),
        ViolationCode.DOOR: ("FL-02", "LO-04"),
        ViolationCode.ZONE: ("FL-07",),
        ViolationCode.ROTATION: ("MA-04",),
        ViolationCode.NOTHING_ON_TOP: ("MA-05",),
        ViolationCode.STACK_LEVELS: ("MA-05",),
        ViolationCode.CRUSH: ("EM-01", "EM-03", "EM-04", "EM-05"),
        ViolationCode.LOAD_ON_TOP: ("MA-05", "DM-03", "EM-03", "EM-05"),
        ViolationCode.SUPPORT: ("ST-01", "ST-03"),
        ViolationCode.PAYLOAD: ("RG-01",),
        ViolationCode.AXLE_OVERLOAD: ("RE-01", "RG-01"),
        ViolationCode.AXLE_UNDERLOAD: ("RE-01", "FL-03"),
        ViolationCode.CENTRE_OF_GRAVITY: ("RE-02",),
        ViolationCode.LOAD_CURVE: ("RE-03",),
        ViolationCode.TIPPING: ("AR-01", "AR-04"),
        ViolationCode.DELIVERY_ORDER: ("LI-04",),
        ViolationCode.DANGEROUS_GOODS: ("AD-01", "AD-04"),
        ViolationCode.FOOD_SEPARATION: ("CO-01", "CO-02", "AD-02"),
        ViolationCode.TEMPERATURE: ("TE-01",),
        ViolationCode.COMBINATION_NOT_CHECKED: ("RG-01", "RE-01", "FL-04"),
        ViolationCode.ESTIMATED_DATA: ("DM-02",),
        ViolationCode.MANDATORY_NOT_LOADED: ("SA-06", "CA-06"),
        ViolationCode.ADR_REVIEW_REQUIRED: ("AD-01", "AD-05"),
        ViolationCode.VOID: ("AR-03", "RP-04"),
        ViolationCode.BLOCKING_CAPACITY: ("AR-01", "AR-02"),
        ViolationCode.DISMANTLING_NEEDED: ("LI-05",),
        ViolationCode.FLOOR_LOAD: ("ST-02", "FL-05"),
        ViolationCode.FLOOR_NOT_CHECKED: ("ST-02", "FL-05", "DM-03"),
        ViolationCode.FORKLIFT_FLOOR_LOAD: ("ST-02", "FL-05"),
        ViolationCode.ERGONOMIC_HEIGHT: ("ST-04",),
        ViolationCode.ERGONOMICS_NOT_CHECKED: ("ST-04", "DM-03"),
        ViolationCode.LOADING_ACCESS: ("ST-03", "ST-05"),
        ViolationCode.BULKHEAD_POSITION: ("TE-02", "FL-07", "TE-03"),
        ViolationCode.AIRFLOW: ("TE-03",),
        ViolationCode.LOADING_DIRECTION: ("MA-08", "MA-04"),
        ViolationCode.CUSTOMER_ACCESS: ("MA-08",),
        ViolationCode.PARTIAL_OBJECT: ("LI-05",),
        ViolationCode.DISMANTLED_PARTS: ("LI-05", "DM-03", "SA-05"),
        ViolationCode.OPENINGS_ASSUMED: ("ST-05", "DM-03"),
        ViolationCode.REACH_ASSUMED: ("ST-03", "ST-05", "DM-03"),
        ViolationCode.LASHING: ("AR-05", "AR-07"),
        ViolationCode.LASHING_REQUIRED: ("AR-04", "AR-05", "AR-07"),
        ViolationCode.STRAP_PLACEMENT: ("AR-05", "MA-05"),
        ViolationCode.EQUIPMENT: ("AR-06", "AR-05"),
        ViolationCode.ANTI_SLIP_REQUIRED: ("AR-06", "AR-07"),
        ViolationCode.EDGE_PROTECTOR_REQUIRED: ("AR-06", "AR-07"),
        ViolationCode.LOCKING_BAR_REQUIRED: ("AR-06", "AR-03", "AR-07"),
    }
)


class Severity(StrEnum):
    """``error``: the plan must not be used as is. ``warning``: it may be, with care."""

    ERROR = "error"
    WARNING = "warning"


#: Violation codes for hard constraints (specification §6.2): never a mere warning.
HARD_CONSTRAINT_CODES: Final = frozenset(
    {
        ViolationCode.OVERLAP,
        ViolationCode.OUT_OF_BOUNDS,
        ViolationCode.DOOR,
        ViolationCode.LOADING_ACCESS,
        ViolationCode.BULKHEAD_POSITION,
        ViolationCode.AIRFLOW,
        ViolationCode.LOADING_DIRECTION,
        ViolationCode.CUSTOMER_ACCESS,
        ViolationCode.DISMANTLED_PARTS,
        ViolationCode.ZONE,
        ViolationCode.FLOOR_LOAD,
        ViolationCode.ROTATION,
        ViolationCode.NOTHING_ON_TOP,
        ViolationCode.STACK_LEVELS,
        ViolationCode.CRUSH,
        ViolationCode.LOAD_ON_TOP,
        ViolationCode.SUPPORT,
        ViolationCode.PAYLOAD,
        ViolationCode.AXLE_OVERLOAD,
        ViolationCode.AXLE_UNDERLOAD,
        ViolationCode.LOAD_CURVE,
        ViolationCode.TIPPING,
        ViolationCode.DELIVERY_ORDER,
        ViolationCode.DANGEROUS_GOODS,
        ViolationCode.FOOD_SEPARATION,
        ViolationCode.TEMPERATURE,
        ViolationCode.MANDATORY_NOT_LOADED,
        ViolationCode.STRAP_PLACEMENT,
        ViolationCode.EQUIPMENT,
    }
)

#: Findings that are mandatory steps: the screens and the PDF never hide or filter them
#: (ADR-0079 section 3).
REQUIRED_ACTION_CODES: Final = frozenset(
    {
        ViolationCode.LASHING_REQUIRED,
        ViolationCode.ANTI_SLIP_REQUIRED,
        ViolationCode.EDGE_PROTECTOR_REQUIRED,
        ViolationCode.LOCKING_BAR_REQUIRED,
    }
)


class Placement(DomainModel):
    """Where and how one unit is loaded.

    ``position`` is the minimum corner of the placed box in the vehicle; ``rotation`` gives the
    pose (ADR-0009); the placed size is derived from the article and the rotation, never
    stored. ``loading_rank`` is the 1-based step in the loading sequence.

    ``supported_by`` and ``received_load_n`` are the engine's claims about which units carry
    this one and which vertical load it receives (EM-03). The validator does not trust them: it
    derives supports and loads from the geometry and reports a unit loaded before its supports
    (ST-03, ADR-0004). The model therefore only checks that the claims name placed units.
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
    A violation of a hard constraint (:data:`HARD_CONSTRAINT_CODES`) is always an error.
    """

    code: ViolationCode
    severity: Severity
    message: Text
    unit_ids: tuple[UnitId, ...] = ()
    line_ids: tuple[Identifier, ...] = ()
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
        if len(set(self.line_ids)) != len(self.line_ids):
            raise ValueError("violation lines must not repeat")
        values = (self.measured, self.limit)
        if any(v is not None for v in values) and self.unit_of_measure is None:
            raise ValueError("measured and limit values need their unit_of_measure")
        if self.code in HARD_CONSTRAINT_CODES and self.severity is not Severity.ERROR:
            raise ValueError(f"{self.code} breaks a hard constraint and is always an error")
        return self


class ExcludedLine(DomainModel):
    """A line of the original input left out before the calculation (DM-01, CA-06).

    A line without complete dimensions cannot be expanded into units, so it is not in the load
    list; it is recorded here with its reason so that the plan never hides it.
    """

    line_id: Identifier
    designation: Label
    quantity: Quantity
    priority: Priority
    reason: UnplacedReason = UnplacedReason.MISSING_DATA
    detail: Text | None = None

    @property
    def requirement_ids(self) -> tuple[str, ...]:
        """The requirements behind the reason."""
        return REASON_REQUIREMENTS[self.reason]


class Parameter(DomainModel):
    """One engine parameter, recorded as text so that any value round-trips exactly."""

    name: Identifier
    value: Annotated[str, Strict(), Field(max_length=200)]


class Provenance(DomainModel):
    """What computed the plan, so that it can be recomputed identically (OP-05, QL-03).

    ``objective`` and ``parameters`` record the optimisation settings (CA-04); the parameter
    model itself is defined with the rule sets (P1.06). Parameters are sorted by name.
    """

    engine_version: Annotated[str, Strict(), Field(pattern=r"^\d+\.\d+\.\d+([.+-][0-9A-Za-z.]+)?$")]
    rule_set_id: Identifier | None = None
    rule_set_version: Annotated[str, Strict(), Field(min_length=1, max_length=40)] | None = None
    compatibility_id: Identifier | None = None
    compatibility_version: Annotated[str, Strict(), Field(min_length=1, max_length=40)] | None = (
        None
    )
    seed: Annotated[int, Strict(), Field(ge=0, le=2**63 - 1)]
    objective: Identifier | None = None
    parameters: tuple[Parameter, ...] = Field(default=(), max_length=500)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.rule_set_id is None) != (self.rule_set_version is None):
            raise ValueError("rule_set_id and rule_set_version go together")
        if (self.compatibility_id is None) != (self.compatibility_version is None):
            raise ValueError("compatibility_id and compatibility_version go together")
        names = [p.name for p in self.parameters]
        if names != sorted(names) or len(set(names)) != len(names):
            raise ValueError("parameters must be sorted by name without repeats")
        return self


#: Largest number of straps in one plan.
MAX_STRAPS: Final = 500

#: Largest number of securing equipment items in one plan (ADR-0082): at most one anti-slip mat,
#: one edge protector (ADR-0083) and one locking bar item (ADR-0084) per unit, with
#: ``MAX_UNITS`` = 10 000.
MAX_EQUIPMENT: Final = 30_000

#: Tolerance on the derived strap position (cm).
_STRAP_X_TOLERANCE_CM: Final = 1e-6


class Strap(DomainModel):
    """A top-over strap of the lashing mode (AR-05, ADR-0079 section 1).

    The two anchors, indexes into ``vehicle.equipment.lashing_points``, define the strap;
    ``x_cm`` is the mean of their x. The strap counts for the stack on ``credited_to`` only
    and is applied after the unit of loading rank ``after_rank`` is placed. Whether it holds is
    decided by the validator (ADR-0004).
    """

    left_anchor: Annotated[int, Strict(), Field(ge=0, le=9999)]
    right_anchor: Annotated[int, Strict(), Field(ge=0, le=9999)]
    x_cm: FiniteCm
    credited_to: UnitId
    after_rank: Annotated[int, Strict(), Field(ge=1, le=100_000)]


class EquipmentKind(StrEnum):
    """A kind of securing equipment the plan relies on (AR-06, ADR-0082).

    Kinds are added with the rule that checks them, so no plan carries a kind nothing reads.
    """

    ANTI_SLIP_MAT = "anti_slip_mat"
    EDGE_PROTECTOR = "edge_protector"
    LOCKING_BAR = "locking_bar"


class EdgePurpose(StrEnum):
    """Why an edge protector is needed (ADR-0083 rule 3); it changes only the crew text.

    ``PACKAGING``: it protects the goods or their packaging from the strap. ``STRAP``: it
    protects the strap from a sharp edge (wooden crates, steel frames).
    """

    PACKAGING = "packaging"
    STRAP = "strap"


class EquipmentItem(DomainModel):
    """One item of securing equipment the plan relies on (AR-06, ADR-0082 rule 2).

    For an anti-slip mat, ``unit_ids`` holds the one floor unit under whose whole footprint the
    mat lies. For an edge protector (ADR-0083), it holds the one unit whose top edges the straps
    numbered in ``straps`` (1-based, in the order of ``LoadPlan.straps``) bear on, and
    ``purpose`` says why. For a locking bar (ADR-0084), it holds the units whose flush rear faces
    the bar bears on, sorted by loading rank; its position, rail band and force are derived from
    the geometry, never stored. A locking bar with ``stop_id`` is set after unloading at that
    stop, on the load left then (ADR-0084 section 9); without it, during loading. ``reason`` and
    ``purpose`` are for the crew; the validator never reads them to decide.
    """

    kind: EquipmentKind
    unit_ids: tuple[UnitId, ...] = Field(min_length=1, max_length=500)
    reason: Text
    requirement: Identifier = "AR-06"
    # Edge protectors only (ADR-0083 rule 1); left out of the JSON when empty, so that stored
    # mats keep their bytes.
    straps: tuple[Annotated[int, Strict(), Field(ge=1, le=MAX_STRAPS)], ...] = Field(
        default=(), max_length=MAX_STRAPS, exclude_if=lambda v: not v
    )
    purpose: EdgePurpose | None = Field(default=None, exclude_if=lambda v: v is None)
    # Locking bars only (ADR-0084 section 9): the stop after which the bar is set; left out of
    # the JSON when None, so that bars set during loading keep their bytes.
    stop_id: Identifier | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def _fields_of_kind(self) -> Self:
        if self.stop_id is not None and self.kind is not EquipmentKind.LOCKING_BAR:
            raise ValueError(f"{self.kind} takes no stop_id")
        if self.kind is EquipmentKind.EDGE_PROTECTOR:
            if len(self.unit_ids) != 1:
                raise ValueError("an edge protector item names exactly one unit")
            if not self.straps or self.purpose is None:
                raise ValueError("an edge protector item names its straps and its purpose")
            if list(self.straps) != sorted(set(self.straps)):
                raise ValueError("the straps of an edge protector are sorted without repeats")
        elif self.straps or self.purpose is not None:
            raise ValueError(f"{self.kind} takes no straps and no purpose")
        return self


class LoadPlan(DomainModel):
    """A complete load plan with its inputs, results and provenance (CA-06, OP-05, QL-03).

    Bookkeeping invariants checked here: every expanded unit is placed or unplaced exactly once;
    loading ranks run from 1 without gaps; one bulkhead position per movable bulkhead, in order,
    every compartment of positive length; supports name placed units; violations name known
    units and lines; every unplaced mandatory unit and every excluded mandatory line has an
    error-level ``mandatory_not_loaded`` violation; every unit with estimated data appears in an
    ``estimated_data`` violation (DM-02); a tractor goes only with a semi-trailer; straps only
    with the lashing mode, sorted, on existing anchors used once, left anchor on the left half
    and right anchor on the right half, ``x_cm`` the mean of the anchors' x, credited to a
    placed unit after a valid rank (ADR-0079); securing equipment sorted by kind, loading rank
    and units, on placed units, each (kind, unit) once, mats only with the mats input (ADR-0082),
    locking bars only on a vehicle with rails (ADR-0084).
    Whether a placement is legal is decided by the engine and, independently, by the validator.
    """

    name: Label
    vehicle: Vehicle
    tractor: Tractor | None = None
    load_list: LoadList
    dismantled_lines: tuple[Identifier, ...] = ()
    excluded_lines: tuple[ExcludedLine, ...] = ()
    placements: tuple[Placement, ...] = ()
    # Front face x of each movable bulkhead, front to back (TE-02, ADR-0062).
    bulkhead_positions_cm: tuple[FiniteCm, ...] = Field(default=(), max_length=3)
    unplaced: tuple[UnplacedUnit, ...] = ()
    violations: tuple[Violation, ...] = ()
    straps: tuple[Strap, ...] = Field(default=(), max_length=MAX_STRAPS)
    # Written only when not empty, so that plans stored before P2.30 keep their bytes.
    equipment: tuple[EquipmentItem, ...] = Field(default=(), max_length=MAX_EQUIPMENT,
                                                 exclude_if=lambda v: not v)  # fmt: skip
    provenance: Provenance
    notice: Annotated[str, Strict(), Field(max_length=500)] = DECISION_SUPPORT_NOTICE

    _units: dict[str, ExpandedUnit] = PrivateAttr(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _derived_input(cls, data: object) -> object:
        # valid_only_with_straps is derived and serialised; read back, it must agree.
        if isinstance(data, dict) and "valid_only_with_straps" in data:
            data = dict(data)
            flag = data.pop("valid_only_with_straps")
            if flag is not bool(data.get("straps")):
                raise ValueError("valid_only_with_straps must say whether the plan lists straps")
        return data

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.notice != DECISION_SUPPORT_NOTICE:
            raise ValueError("a plan carries the decision-support notice unchanged (AR-07)")
        if self.tractor is not None and self.vehicle.kind is not VehicleKind.SEMI_TRAILER:
            raise ValueError("a tractor goes only with a semi-trailer")
        if len(set(self.dismantled_lines)) != len(self.dismantled_lines):
            raise ValueError("dismantled lines must not repeat")
        self._check_bulkheads()
        self._check_straps()
        # Expand once and keep the result: placed_box() and units() must stay O(1) per call.
        units = self.load_list.expand(frozenset(self.dismantled_lines))
        self._units = {u.id: u for u in units}
        self._check_equipment()  # after the expansion: a bar after a stop reads the units
        expected = set(self._units)
        placed = [p.unit_id for p in self.placements]
        left = [u.unit_id for u in self.unplaced]
        if len(set(placed + left)) != len(placed) + len(left):
            raise ValueError("a unit is placed or unplaced only once")
        missing = sorted(expected - set(placed) - set(left))
        unknown = sorted(set(placed + left) - expected)
        if missing:
            raise ValueError(f"units neither placed nor unplaced: {', '.join(missing[:5])}")
        if unknown:
            raise ValueError(f"units not in the load list: {', '.join(unknown[:5])}")
        ranks = sorted(p.loading_rank for p in self.placements)
        if ranks != list(range(1, len(ranks) + 1)):
            raise ValueError("loading ranks must run from 1 without gaps or repeats")
        placed_ids = set(placed)
        for p in self.placements:
            for support in p.supported_by:
                if support not in placed_ids:
                    raise ValueError(f"{p.unit_id} rests on {support}, which is not placed")
        excluded = {e.line_id: e for e in self.excluded_lines}
        if len(excluded) != len(self.excluded_lines):
            raise ValueError("excluded lines must not repeat")
        clash = sorted(set(excluded) & {line.id for line in self.load_list.lines})
        if clash:
            raise ValueError(f"line {clash[0]} is both excluded and in the load list")
        known_lines = set(excluded) | {line.id for line in self.load_list.lines}
        for violation in self.violations:
            for unit_id in violation.unit_ids:
                if unit_id not in expected:
                    raise ValueError(f"violation {violation.code} names unknown unit {unit_id}")
            for line_id in violation.line_ids:
                if line_id not in known_lines:
                    raise ValueError(f"violation {violation.code} names unknown line {line_id}")
        reported = {
            unit_id
            for v in self.violations
            if v.code is ViolationCode.MANDATORY_NOT_LOADED
            for unit_id in v.unit_ids
        }
        for item in self.unplaced:
            mandatory = self._units[item.unit_id].priority is Priority.MANDATORY
            if mandatory and item.unit_id not in reported:
                raise ValueError(
                    f"mandatory unit {item.unit_id} is not loaded without a "
                    "mandatory_not_loaded violation"
                )
        reported_lines = {
            line_id
            for v in self.violations
            if v.code is ViolationCode.MANDATORY_NOT_LOADED
            for line_id in v.line_ids
        }
        for line in self.excluded_lines:
            if line.priority is Priority.MANDATORY and line.line_id not in reported_lines:
                raise ValueError(
                    f"mandatory line {line.line_id} is excluded without a "
                    "mandatory_not_loaded violation"
                )
        flagged = {
            unit_id
            for v in self.violations
            if v.code is ViolationCode.ESTIMATED_DATA
            for unit_id in v.unit_ids
        }
        for unit in units:
            sources = (unit.article.mass_source, unit.article.dimensions_source)
            if DataSource.ESTIMATED in sources and unit.id not in flagged:
                raise ValueError(f"unit {unit.id} has estimated data without an estimated_data "
                                 "violation")  # fmt: skip
        return self

    @computed_field  # type: ignore[prop-decorator]
    @property
    def valid_only_with_straps(self) -> bool:
        """True if the plan holds only with its listed straps (ADR-0079 section 1)."""
        return bool(self.straps)

    def _check_straps(self) -> None:
        if not self.straps:
            return
        if not self.load_list.lashing_mode():
            raise ValueError("straps are listed but the top-over lashing mode is off")
        points = self.vehicle.equipment.lashing_points
        width = self.vehicle.interior.width_cm
        ranks = {p.unit_id: p.loading_rank for p in self.placements}
        used: set[int] = set()
        for strap in self.straps:
            for anchor in (strap.left_anchor, strap.right_anchor):
                if anchor >= len(points):
                    raise ValueError(f"strap anchor {anchor} is not a lashing point of the vehicle")
                if anchor in used:
                    raise ValueError(f"lashing point {anchor} holds more than one strap")
                used.add(anchor)
            left, right = points[strap.left_anchor].position, points[strap.right_anchor].position
            if not left.y_cm < width / 2 < right.y_cm:
                raise ValueError("a strap needs its left anchor on the left half and its right "
                                 "anchor on the right half")  # fmt: skip
            if abs(strap.x_cm - (left.x_cm + right.x_cm) / 2) > _STRAP_X_TOLERANCE_CM:
                raise ValueError("a strap's x_cm is the mean of its anchors' x")
            if strap.credited_to not in ranks:
                raise ValueError(f"a strap is credited to {strap.credited_to}, which is not placed")
            if strap.after_rank > len(self.placements):
                raise ValueError(f"a strap is applied after rank {strap.after_rank}, which is not "
                                 "a loading rank")  # fmt: skip
        keys = [(s.x_cm, s.credited_to, s.left_anchor) for s in self.straps]
        if keys != sorted(keys):
            raise ValueError("straps are sorted by x_cm, then credited unit, then left anchor")

    def _check_equipment(self) -> None:
        if not self.equipment:
            return
        ranks = {p.unit_id: p.loading_rank for p in self.placements}
        securing = self.load_list.securing
        mats = securing is not None and securing.anti_slip_mats
        stops = {s.id: s.sequence for s in self.load_list.stops}
        seen: set[tuple[str, str | None, str]] = set()
        keys = []
        for item in self.equipment:
            if item.kind is EquipmentKind.ANTI_SLIP_MAT:
                if not mats:
                    raise ValueError("anti-slip mats are listed but the load list does not "
                                     "confirm them (ADR-0082)")  # fmt: skip
                if len(item.unit_ids) != 1:
                    raise ValueError("an anti-slip mat lies under exactly one floor unit")
            if item.kind is EquipmentKind.LOCKING_BAR:
                if not self.vehicle.equipment.has_rails:
                    raise ValueError("a locking bar is listed but the vehicle has no rails "
                                     "(ADR-0084)")  # fmt: skip
                order = [(ranks.get(u, 0), u) for u in item.unit_ids]
                if order != sorted(set(order)):
                    raise ValueError("the units of a locking bar are sorted by loading rank "
                                     "without repeats")  # fmt: skip
                if item.stop_id is not None:
                    self._check_bar_stop(item, stops)
            if item.straps and item.straps[-1] > len(self.straps):
                raise ValueError(f"an edge protector names strap {item.straps[-1]} of "
                                 f"{len(self.straps)} listed")  # fmt: skip
            for unit_id in item.unit_ids:
                if unit_id not in ranks:
                    raise ValueError(f"equipment names {unit_id}, which is not placed")
                if (item.kind, item.stop_id, unit_id) in seen:
                    where = "" if item.stop_id is None else f" after stop {item.stop_id}"
                    raise ValueError(f"{item.kind} is listed twice for {unit_id}{where}")
                seen.add((item.kind, item.stop_id, unit_id))
            # Loading first (0), then the stops in sequence (ADR-0084 section 9).
            stage = 0 if item.stop_id is None else stops[item.stop_id]
            keys.append((item.kind.value, stage, ranks[item.unit_ids[0]], item.unit_ids))
        if keys != sorted(keys):
            raise ValueError("equipment is sorted by kind, stop, loading rank, then units")

    def _check_bar_stop(self, item: EquipmentItem, stops: dict[str, int]) -> None:
        """A bar set after a stop names a stop of the list and units left on board then."""
        if item.stop_id not in stops:
            raise ValueError(f"a locking bar names stop {item.stop_id}, which is not in the "
                             "load list")  # fmt: skip
        sequence = stops[item.stop_id]
        for unit_id in item.unit_ids:
            if unit_id not in self._units:
                continue  # reported as not placed by the caller
            left = self._units[unit_id].stop_sequence
            if left is not None and left <= sequence:
                raise ValueError(f"a locking bar after stop {item.stop_id} names {unit_id}, "
                                 "which is unloaded by then")  # fmt: skip

    def _check_bulkheads(self) -> None:
        layout = self.vehicle.multi_temperature
        bulkheads = layout.bulkheads if layout is not None else ()
        if not self.bulkhead_positions_cm and not self.placements:
            return  # nothing placed: no layout was chosen (none admissible, ADR-0062)
        if len(self.bulkhead_positions_cm) != len(bulkheads):
            raise ValueError(f"the plan gives {len(self.bulkhead_positions_cm)} bulkhead "
                             f"positions for {len(bulkheads)} movable bulkheads")  # fmt: skip
        # Every compartment keeps a positive length, so the derived zones are always valid.
        behind = 0.0
        for bulkhead, x in zip(bulkheads, self.bulkhead_positions_cm, strict=True):
            if x <= behind or x + bulkhead.thickness_cm >= self.vehicle.interior.length_cm:
                raise ValueError(f"bulkhead {bulkhead.label} at {x:g} cm leaves no room in front "
                                 "or behind it")  # fmt: skip
            behind = x + bulkhead.thickness_cm

    def units(self) -> tuple[ExpandedUnit, ...]:
        """The expanded units of the load list, with the dismantled lines of this plan."""
        return tuple(self._units.values())

    def unit(self, unit_id: str) -> ExpandedUnit:
        """The expanded unit with this identifier.

        Raises:
            KeyError: If the plan has no unit with this identifier.
        """
        try:
            return self._units[unit_id]
        except KeyError:
            raise KeyError(f"{unit_id} is not a unit of this plan") from None

    def loading_sequence(self) -> tuple[Placement, ...]:
        """Placements in loading order (rank 1 first)."""
        return tuple(sorted(self.placements, key=lambda p: p.loading_rank))

    def placed_box(self, placement: Placement) -> Box:
        """The box a placement occupies in the vehicle (cm).

        Raises:
            KeyError: If the placement's unit is not a unit of this plan.
        """
        article = self.unit(placement.unit_id).article
        size = rotate(article.bounding_box(), placement.rotation.orientation)
        return Box(origin=placement.position, size=size)

    @property
    def has_errors(self) -> bool:
        """True if any violation is an error.

        Hard-constraint violations and unplaced mandatory units are always errors, so a plan
        with ``has_errors`` false states no breach of a hard constraint. The validity verdict
        shown to users comes from the independent validator (ADR-0004).
        """
        return any(v.severity is Severity.ERROR for v in self.violations)

    def to_json(self) -> str:
        """Canonical JSON: the same plan always gives the same bytes (OP-05)."""
        return self.model_dump_json()
