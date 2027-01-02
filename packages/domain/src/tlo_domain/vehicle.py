"""Vehicle model: load carriers and tractors (FL-01 to FL-07, ADR-0008).

A :class:`Vehicle` describes one load carrier: a van, a rigid truck, a semi-trailer, a drawbar
or centre-axle trailer, a container or a swap body. A :class:`Tractor` describes the tractor
unit of a semi-trailer combination; the combination itself is composed per load plan.

All positions use the vehicle coordinate system of :mod:`tlo_domain.geometry`, with its origin
at the bottom left corner of the headboard (the front wall of the cargo space). The steering
axle of a van or rigid truck sits in front of the headboard, so its ``x_cm`` is negative. The
rear overhang follows from the last axle position and the interior length.

The model validates that the data describe a physically consistent vehicle: the payload fits
within the gross vehicle weight minus the tare, every opening fits on its wall, every zone and
lashing point lies inside the cargo space, and the supports match the kind of vehicle. It does
not check a *load* against the vehicle: payload, axle-load, zone and securing rules are
implemented by the engine and, independently, by the validator (ADR-0004).

Limits stored here are technical limits from the manufacturer's plate. Legal limits come from
the versioned rule sets (RG-02); the rules apply the stricter of the two.

Missing data are never guessed: optional fields are ``None`` when unknown, and the rules that
need them report the gap (CLAUDE.md section 2.5). Values marked as coming from EN 12642,
EN 12195-1 or ISO standards are read from secondary sources until the official texts are
available (risk R1 of the Phase 0 gate).
"""

from __future__ import annotations

import math
import re
from enum import StrEnum
from itertools import pairwise
from typing import Annotated, Final, Self

from pydantic import Field, Strict, model_validator

from tlo_domain.base import (
    Celsius,
    Count,
    DomainModel,
    FiniteCm,
    Flag,
    Fraction,
    KgPerM2,
    Label,
    NonNegativeCm,
    NonNegativeKg,
    PositiveCm,
    PositiveKg,
    PositiveN,
    Ratio,
)
from tlo_domain.geometry import Box, Dimensions, Point3

__all__ = [
    "AirflowClearances",
    "BodyCertification",
    "BodyType",
    "BulkheadMass",
    "CompartmentBand",
    "Equipment",
    "Evaporator",
    "Floor",
    "FloorMaterial",
    "LashingPoint",
    "LiftControl",
    "LoadCurvePoint",
    "LoadSharing",
    "MovableBulkhead",
    "MultiTemperatureLayout",
    "Opening",
    "OperatingMass",
    "RoofOpening",
    "Support",
    "SupportKind",
    "TareSource",
    "Tractor",
    "Vehicle",
    "VehicleKind",
    "VehicleWeights",
    "Wall",
    "Zone",
    "ZoneKind",
]

# Support tares come from axle weighbridges (10 to 20 kg steps) while ``tare_kg`` often comes
# from the registration papers ("mass in running order"), which may differ by a few percent.
# Larger gaps mean inconsistent data; smaller ones are reported by the data-quality check
# (P1.07, DM-01 to DM-03) instead of rejecting real vehicles.
_TARE_SPLIT_ABS_KG = 50.0
_TARE_SPLIT_REL = 0.05

# Lashing points of curtainsiders sit on the outer side rail, a few cm outside the clear width.
_LASHING_RAIL_OUTSIDE_CM = 15.0
#: Most rail heights a vehicle declares (ADR-0084 section 1).
MAX_RAIL_HEIGHTS = 20


class VehicleKind(StrEnum):
    """Kind of load carrier; decides which supports the vehicle must have."""

    VAN = "van"
    RIGID_TRUCK = "rigid_truck"
    SEMI_TRAILER = "semi_trailer"
    DRAWBAR_TRAILER = "drawbar_trailer"
    CENTRE_AXLE_TRAILER = "centre_axle_trailer"
    CONTAINER = "container"
    SWAP_BODY = "swap_body"


#: Kinds that rest on another vehicle or chassis and have no supports of their own.
_UNSUPPORTED_KINDS = frozenset({VehicleKind.CONTAINER, VehicleKind.SWAP_BODY})


class BodyType(StrEnum):
    """Body type (FL-01)."""

    CURTAINSIDER = "curtainsider"
    BOX = "box"
    REEFER = "reefer"
    FLATBED = "flatbed"
    CONTAINER = "container"


class Wall(StrEnum):
    """Wall of the cargo space that carries an opening.

    Top loading (ST-05) uses :attr:`Vehicle.roof_openings`, not a wall (ADR-0061).
    """

    REAR = "rear"
    LEFT = "left"
    RIGHT = "right"


class Opening(DomainModel):
    """A door or side opening through which items are loaded (FL-02).

    ``offset_cm`` is measured along the wall: from the left wall (y) for the rear wall, from
    the headboard (x) for the side walls. ``sill_cm`` is the height of the bottom edge above the
    cargo floor. An open side of a flatbed is an opening as long as the body. A side opening is
    the clear span between fixed posts: a curtainsider with a fixed middle post has two side
    openings (ADR-0061).
    """

    wall: Wall
    offset_cm: NonNegativeCm = 0.0
    sill_cm: NonNegativeCm = 0.0
    width_cm: PositiveCm
    height_cm: PositiveCm


class RoofOpening(DomainModel):
    """A rectangle of the roof through which units are lowered from above (ST-05, ADR-0061).

    The sliding roof of a curtainsider or the open top of a container. ``offset_x_cm`` is the
    front edge from the headboard, ``offset_y_cm`` the left edge from the left wall;
    ``length_cm`` runs along x and ``width_cm`` along y. A unit passes when its footprint, turned
    about the vertical axis if needed, fits inside the rectangle; its height is limited by the
    interior only.

    Example:
        >>> RoofOpening(length_cm=590, width_cm=235).offset_x_cm
        0.0
    """

    offset_x_cm: NonNegativeCm = 0.0
    offset_y_cm: NonNegativeCm = 0.0
    length_cm: PositiveCm
    width_cm: PositiveCm


class SupportKind(StrEnum):
    """What carries the vehicle at a support point (FL-04)."""

    AXLE_GROUP = "axle_group"
    KINGPIN = "kingpin"
    DRAWBAR_COUPLING = "drawbar_coupling"


class Support(DomainModel):
    """A point where the vehicle rests: an axle group, a kingpin or a drawbar coupling.

    ``max_load_kg`` is the technically permissible load from the manufacturer's plate (FL-03);
    for a kingpin it is the trailer's own kingpin rating. The minimum load that keeps a steering
    or drive axle effective is the larger of ``min_load_kg`` and ``min_load_fraction`` times an
    actual mass, because the regulations and manufacturers express it as a share: for a steering
    axle, the motor vehicle's own actual mass (for a tractor: tare, operating masses and
    fifth-wheel load; body builder guidelines); for any other support, the loaded vehicle, or the
    whole combination for a tractor's other axles (96/53/EC; secondary sources, ADR-0015).

    Attributes:
        x_cm: Longitudinal position (centre of an axle group), negative in front of the
            headboard (FL-04).
        tare_load_kg: Load on this support with the vehicle empty, or ``None`` if unknown.
        axle_spacing_cm: Distance between the axles of a group; legal tandem and tridem limits
            depend on it.
    """

    label: Label
    kind: SupportKind
    x_cm: FiniteCm
    steering: Flag = False
    driven: Flag = False
    axle_count: Annotated[Count, Field(ge=1, le=6)] = 1
    axle_spacing_cm: PositiveCm | None = None
    air_suspension: Flag | None = None
    twin_tyres: Flag | None = None
    liftable: Flag = False
    max_load_kg: PositiveKg
    min_load_kg: NonNegativeKg = 0.0
    min_load_fraction: Fraction | None = None
    tare_load_kg: NonNegativeKg | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.kind is not SupportKind.AXLE_GROUP:
            axle_data = (self.steering, self.driven, self.liftable, self.axle_count != 1)
            optional = (self.axle_spacing_cm, self.air_suspension, self.twin_tyres)
            if any(axle_data) or any(o is not None for o in optional):
                raise ValueError(f"{self.label}: a {self.kind} has no axles")
        if self.axle_count == 1 and self.axle_spacing_cm is not None:
            raise ValueError(f"{self.label}: a single axle has no axle spacing")
        if self.min_load_kg > self.max_load_kg:
            raise ValueError(f"{self.label}: min_load_kg is above max_load_kg")
        if self.tare_load_kg is not None and self.tare_load_kg > self.max_load_kg:
            raise ValueError(f"{self.label}: tare_load_kg is above max_load_kg")
        return self


class LiftControl(StrEnum):
    """Who raises and lowers a liftable axle (RE-04, ADR-0064)."""

    UNKNOWN = "unknown"
    AUTOMATIC = "automatic"
    MANUAL = "manual"


class LoadSharing(DomainModel):
    """Two neighbouring axle groups that share one lever point in a declared ratio (RE-04).

    A body on three or four axle groups is statically indeterminate: the lever model alone
    cannot split the load. The body builder's or the suspension's ratio settles it: the first
    (front) group carries a share between ``first_share_min`` and ``first_share_max`` of what
    the pair carries, the second the rest (a non-equalised pair has a band). A liftable group of
    the pair may be raised: then the other group carries the pair's load alone. With
    ``lift_control`` unknown both states are checked; ``automatic`` (the suspension lowers the
    axle under load) is checked raised too, except the overload of the group left down beside
    it, which the control prevents; ``manual`` (the driver keeps it lowered, told by a warning)
    is checked lowered only (ADR-0064). With any sharing every support of the body needs its
    weighed tare load, measured with every group lowered.

    Example:
        >>> LoadSharing(supports=("drive", "tag"), first_share_min=0.6,
        ...             first_share_max=0.6).first_share_max
        0.6
    """

    # Two labels, front first (an array of two in the API, like the other label lists).
    supports: tuple[Label, ...] = Field(min_length=2, max_length=2)
    first_share_min: Annotated[float, Strict(), Field(gt=0, lt=1, allow_inf_nan=False)]
    first_share_max: Annotated[float, Strict(), Field(gt=0, lt=1, allow_inf_nan=False)]
    lift_control: LiftControl = LiftControl.UNKNOWN

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.supports[0] == self.supports[1]:
            raise ValueError("a load sharing names two different supports")
        if self.first_share_min > self.first_share_max:
            raise ValueError("first_share_min is above first_share_max")
        return self


class TareSource(StrEnum):
    """Where the tare figures come from (CLAUDE.md section 2.5: estimated data are flagged)."""

    REGISTRATION = "registration"
    WEIGHED = "weighed"
    ESTIMATED = "estimated"


class OperatingMass(DomainModel):
    """A mass that varies during operation: fuel, driver, AdBlue, removable equipment (RG-03).

    Operating masses come *in addition to* ``tare_kg``. A tare from the registration papers
    ("mass in running order") already contains a driver and most of the fuel: either enter the
    empty tare and list these masses, or list only what varies beyond the stated tare. The rules
    check maximum loads with every operating mass at its maximum and minimum loads with every
    operating mass at its minimum.
    """

    label: Label
    mass_min_kg: NonNegativeKg
    mass_max_kg: NonNegativeKg
    x_cm: FiniteCm

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.mass_min_kg > self.mass_max_kg:
            raise ValueError(f"{self.label}: mass_min_kg is above mass_max_kg")
        return self


class VehicleWeights(DomainModel):
    """Gross vehicle weight, tare and payload of the load carrier (FL-03).

    For a semi-trailer these are the trailer's own values; the limits of the combination come
    from the :class:`Tractor` and the rule set. For a container they are the maximum gross mass,
    the tare and the maximum payload of its CSC plate.

    The rules never allow more than ``min(payload_kg, gross_vehicle_weight_kg - tare_kg -
    operating masses at their maximum)``; ``payload_kg`` itself may not exceed
    ``gross_vehicle_weight_kg - tare_kg``.
    """

    gross_vehicle_weight_kg: PositiveKg
    tare_kg: PositiveKg
    payload_kg: PositiveKg
    tare_source: TareSource = TareSource.REGISTRATION

    @model_validator(mode="after")
    def _payload_fits(self) -> Self:
        available = self.gross_vehicle_weight_kg - self.tare_kg
        if available <= 0:
            raise ValueError("tare_kg must be below gross_vehicle_weight_kg")
        if self.payload_kg > available:
            raise ValueError(
                f"payload_kg {self.payload_kg:g} is above gross vehicle weight minus tare "
                f"({available:g} kg)"
            )
        return self


class LoadCurvePoint(DomainModel):
    """One point of the manufacturer's load distribution curve (RE-03, VDI 2700 sheet 4).

    The curve gives the maximum payload for a position of the payload's centre of gravity;
    between points it is linear. A centre of gravity before the first or after the last point
    is not allowed: the curve is never extrapolated.
    """

    x_cm: FiniteCm
    max_payload_kg: NonNegativeKg


class FloorMaterial(StrEnum):
    """Material of the cargo floor (FL-05); used to look up friction pairs."""

    WOOD = "wood"
    HARDWOOD = "hardwood"
    PLYWOOD = "plywood"
    FILM_FACED_PLYWOOD = "film_faced_plywood"
    ALUMINIUM = "aluminium"
    ALUMINIUM_T_FLOOR = "aluminium_t_floor"
    STEEL = "steel"
    COMPOSITE = "composite"
    BAMBOO = "bamboo"
    ANTI_SLIP = "anti_slip"
    OTHER = "other"


class Floor(DomainModel):
    """Cargo floor data (FL-05). Unknown values stay ``None``.

    Friction depends on the pair of surfaces (floor and load underside), so the securing rules
    look it up by ``material`` and the load's underside. ``friction_coefficient`` overrides that
    lookup when the value was measured; it is the friction factor μ of EN 12195-1 *before* the
    safety factor fμ is applied.
    """

    max_load_kg_per_m2: KgPerM2 | None = None
    max_forklift_axle_load_kg: PositiveKg | None = None
    material: FloorMaterial | None = None
    friction_coefficient: Annotated[Ratio, Field(gt=0, le=1.0)] | None = None
    floor_height_above_ground_cm: PositiveCm | None = None


class BodyCertification(StrEnum):
    """Body strength certification (FL-06).

    EN 12642 L and XL for trucks and trailers, ISO 27956 for vans up to 3.5 t, ISO 1496 for
    containers. ``UNKNOWN`` and ``NONE`` give no wall strength to the securing rules.
    """

    NONE = "none"
    EN12642_L = "EN12642_L"
    EN12642_XL = "EN12642_XL"
    ISO_27956 = "ISO_27956"
    ISO_1496 = "ISO_1496"
    UNKNOWN = "unknown"


class LashingPoint(DomainModel):
    """A lashing point: position and lashing capacity (FL-06)."""

    position: Point3
    capacity_n: PositiveN


class Equipment(DomainModel):
    """Securing and handling equipment of the vehicle (FL-06).

    Declared wall strengths override the values derived from the certification class.
    ``rail_heights_cm`` are the heights above the floor of the horizontal rails that run along
    both side walls over the load length and take locking bars (ADR-0084 section 1): strictly
    ascending, only with ``has_rails``, left out of the JSON when empty. ``locking_bar_count`` is
    the number of bars on board; without rails it means clamping bars, which no rule lists.
    """

    lashing_points: tuple[LashingPoint, ...] = ()
    has_rails: Flag = False
    rail_heights_cm: tuple[PositiveCm, ...] = Field(
        default=(), max_length=MAX_RAIL_HEIGHTS, exclude_if=lambda v: not v
    )
    locking_bar_count: Annotated[Count, Field(le=100)] = 0
    has_double_deck: Flag = False
    tail_lift_capacity_kg: PositiveKg | None = None
    body_certification: BodyCertification = BodyCertification.UNKNOWN
    certificate_conditions: Annotated[str, Strict(), Field(min_length=1, max_length=500)] | None = (
        None
    )
    headboard_strength_n: PositiveN | None = None
    side_wall_strength_n: PositiveN | None = None
    rear_wall_strength_n: PositiveN | None = None


class ZoneKind(StrEnum):
    """Why part of the cargo space is forbidden or restricted (FL-07)."""

    WHEEL_ARCH = "wheel_arch"
    REFRIGERATION_UNIT = "refrigeration_unit"
    BULKHEAD = "bulkhead"
    MOVABLE_BULKHEAD = "movable_bulkhead"
    TEMPERATURE_COMPARTMENT = "temperature_compartment"
    AIRFLOW_CLEARANCE = "airflow_clearance"
    DOOR_CLEARANCE = "door_clearance"
    OTHER = "other"


class Zone(DomainModel):
    """A forbidden or reduced region of the cargo space (FL-07).

    A forbidden zone may hold nothing (a wheel arch, a refrigeration unit, an airflow gap). A
    reduced zone may hold items within its limits. ``max_load_kg`` limits the total mass of all
    items pressing on the zone: every item whose footprint overlaps the zone's footprint at or
    above its bottom, each counted in full (the conservative reading). A temperature
    compartment of a multi-temperature body carries its temperature range.
    """

    label: Label
    kind: ZoneKind
    region: Box
    forbidden: Flag
    max_load_kg: NonNegativeKg | None = None
    temperature_min_c: Celsius | None = None
    temperature_max_c: Celsius | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        low, high = self.temperature_min_c, self.temperature_max_c
        limits = (self.max_load_kg, low, high)
        if self.forbidden and any(v is not None for v in limits):
            raise ValueError(f"zone {self.label}: a forbidden zone takes no load or temperature")
        if not self.forbidden and all(v is None for v in limits):
            raise ValueError(f"zone {self.label}: a reduced zone needs at least one limit")
        if (low is None) != (high is None):
            raise ValueError(f"zone {self.label}: give both temperature limits or none")
        if low is not None and high is not None and low > high:
            raise ValueError(f"zone {self.label}: temperature_min_c is above temperature_max_c")
        is_compartment = self.kind is ZoneKind.TEMPERATURE_COMPARTMENT
        if is_compartment and low is None:
            raise ValueError(f"zone {self.label}: a temperature compartment needs its range")
        if not is_compartment and low is not None:
            raise ValueError(f"zone {self.label}: only a temperature compartment has a range")
        return self


# Grid positions are compared with this slack: a value read back from JSON or summed from a
# step may differ from the exact multiple by rounding (ADR-0062).
GRID_TOLERANCE_CM: Final = 0.01

#: Positions of one bulkhead's grid at most: a 13.6 m rail at 1 cm has 1,360; the bound keeps the
#: engine's search for a layout small whatever the data (T17, ADR-0062).
MAX_BULKHEAD_POSITIONS = 2000

#: Longest bulkhead label: the derived zone is labelled "bulkhead {label}" and a zone label has
#: at most 120 characters.
MAX_BULKHEAD_LABEL = 111

#: Longest evaporator label: its air layer is the zone "evaporator {label}" (ADR-0069).
MAX_EVAPORATOR_LABEL = 109

#: Slack of the evaporator bounds (cm): far below the validator's tolerance, so that a layout the
#: domain calls admissible is one the engine accepts too (ADR-0069 section 2).
_EVAPORATOR_SLACK_CM: Final = 1e-6

#: ATP markings (ATP Annex 1, Appendix 4): a class of a refrigerated or heated body, or an
#: insulated body. The domain's own pattern; the validator has its own (ADR-0004).
_ATP_MARKING: Final = re.compile(r"^(?:[FRC][NR][A-F]|I[NR])$")


def on_grid(x_cm: float, start_cm: float, step_cm: float) -> bool:
    """True if ``x_cm`` is ``start_cm + k * step_cm`` for an integer ``k >= 0`` (ADR-0062).

    Args:
        x_cm: The position to test, in cm.
        start_cm: The first grid position, in cm.
        step_cm: The pitch of the grid, in cm.

    Returns:
        Whether the position is a grid position, within :data:`GRID_TOLERANCE_CM`.
    """
    steps = (x_cm - start_cm) / step_cm
    return steps > -GRID_TOLERANCE_CM / step_cm and (
        abs(x_cm - (start_cm + round(steps) * step_cm)) <= GRID_TOLERANCE_CM
    )


class BulkheadMass(DomainModel):
    """The mass of a movable bulkhead and whether the registered tare includes it (RE-01, ADR-0071).

    A bulkhead included in the tare (``in_tare`` True) shifts the axle loads when it is set
    elsewhere than where it stood at weighing, with the gross mass unchanged; one outside the
    tare (False) counts in the payload and the gross mass. Unsure? Leave ``in_tare`` unknown
    (``None``, the default): the rules then check both cases. ``tare_cog_x_cm`` is the x of its
    centre of mass at weighing (cm from the headboard), not given for a bulkhead outside the
    tare; ``None`` means unknown, and the rules then take the worse end of the cargo space.

    Example:
        >>> BulkheadMass(mass_kg=75).in_tare is None
        True
    """

    mass_kg: PositiveKg
    in_tare: Flag | None = None
    tare_cog_x_cm: NonNegativeCm | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.in_tare is False and self.tare_cog_x_cm is not None:
            raise ValueError("tare_cog_x_cm is only for a bulkhead that may be in the tare")
        return self


class MovableBulkhead(DomainModel):
    """A transverse bulkhead that locks at positions on a rail (TE-02, FL-07, ADR-0062).

    The bulkhead spans the full interior width and height. Its front face can stand at
    ``min_x_cm + k * step_cm`` up to ``max_x_cm``; it occupies ``thickness_cm`` along x behind
    that face. Only a ``rigid`` panel counts as a partition between dangerous goods and food
    (ADR 7.5.4 (a), AD-02); a thermal curtain does not, so the default is ``False``. Its
    ``mass`` enters the axle loads and weights (ADR-0069 section 3, ADR-0071); without it the
    rules warn that the bulkhead is counted nowhere (not in the payload, the gross mass or the
    axle loads).
    """

    label: Label
    min_x_cm: NonNegativeCm
    max_x_cm: NonNegativeCm
    step_cm: Annotated[float, Strict(), Field(ge=1, le=10_000, allow_inf_nan=False)]
    thickness_cm: PositiveCm
    rigid: Flag = False
    # Free air at each face (TE-03, ADR-0069); None: the larger of the body's rear-door gap and
    # the rule set's default, flagged.
    return_gap_cm: NonNegativeCm | None = None
    # Mass and tare inclusion (RE-01, ADR-0071); None: not declared, flagged.
    mass: BulkheadMass | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.min_x_cm > self.max_x_cm:
            raise ValueError(f"bulkhead {self.label}: min_x_cm is above max_x_cm")
        if not on_grid(self.max_x_cm, self.min_x_cm, self.step_cm):
            raise ValueError(f"bulkhead {self.label}: max_x_cm is not on its grid")
        if (self.max_x_cm - self.min_x_cm) / self.step_cm >= MAX_BULKHEAD_POSITIONS:
            raise ValueError(f"bulkhead {self.label}: more than {MAX_BULKHEAD_POSITIONS} "
                             "positions; use a coarser step_cm")  # fmt: skip
        if len(self.label) > MAX_BULKHEAD_LABEL:
            raise ValueError(f"a bulkhead label has at most {MAX_BULKHEAD_LABEL} characters")
        return self


class Evaporator(DomainModel):
    """The evaporator that cools one compartment, under the ceiling (TE-02, TE-03, ADR-0069).

    The host unit in the headboard has ``x_cm`` 0 and may have ``length_cm`` 0; a remote
    evaporator hangs ``drop_cm`` below the ceiling over ``[x_cm, x_cm + length_cm]``. Its
    compartment must contain it, and no unit may enter the air layer below it.

    Example:
        >>> Evaporator(label="E2", x_cm=900, length_cm=60, drop_cm=25).drop_cm
        25.0
    """

    label: Label
    x_cm: NonNegativeCm
    length_cm: NonNegativeCm
    drop_cm: NonNegativeCm = 0.0

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.x_cm > 0 and self.length_cm <= 0:
            raise ValueError(f"evaporator {self.label}: a remote evaporator needs a length")
        if len(self.label) > MAX_EVAPORATOR_LABEL:
            raise ValueError(f"an evaporator label has at most {MAX_EVAPORATOR_LABEL} characters")
        return self


class CompartmentBand(DomainModel):
    """The temperature band one compartment keeps on this trip (TE-02, ADR-0062, ADR-0069).

    ``evaporator`` is the unit that cools the compartment (``None``: not declared, flagged);
    ``atp_class`` the compartment's class on the ATP certificate (``None``: the vehicle's class
    applies to the front compartment only, cooled by the host unit).
    """

    label: Label
    temperature_min_c: Celsius
    temperature_max_c: Celsius
    evaporator: Evaporator | None = None
    atp_class: Label | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.temperature_min_c > self.temperature_max_c:
            raise ValueError(f"band {self.label}: temperature_min_c is above temperature_max_c")
        marking = self.atp_class
        if marking is not None and not _ATP_MARKING.match(marking.replace(" ", "").upper()):
            raise ValueError(f"band {self.label}: {marking} is not an ATP marking such as FRC")
        return self


class AirflowClearances(DomainModel):
    """Free space a reefer keeps for the air of its refrigeration unit (TE-03, ADR-0063).

    Each gap is a full slab of the cargo space that no unit may enter: under the ceiling (the
    supply air), in front of the refrigeration unit at the headboard (the return air), in front
    of the doors and along each side wall. A gap of 0 means none (ribbed or ducted walls need
    no wall gap). A gap left out (``None``) takes the rule set's default (none for the walls),
    flagged as estimated by the validator, like a cooled body without these values.

    Example:
        >>> AirflowClearances(ceiling_cm=22.5, front_cm=10).rear_cm is None
        True
    """

    ceiling_cm: NonNegativeCm | None = None
    front_cm: NonNegativeCm | None = None
    rear_cm: NonNegativeCm | None = None
    walls_cm: NonNegativeCm | None = None


class MultiTemperatureLayout(DomainModel):
    """Movable bulkheads and the band of each compartment, front to back (TE-02, ADR-0062).

    ``n`` bulkheads make ``n + 1`` compartments; ``bands[j]`` is the band of compartment ``j``
    counted from the headboard. The engine chooses the bulkhead positions; the plan records them
    in :attr:`tlo_domain.plan.LoadPlan.bulkhead_positions_cm`.
    """

    bulkheads: tuple[MovableBulkhead, ...] = Field(min_length=1, max_length=3)
    bands: tuple[CompartmentBand, ...] = Field(min_length=2, max_length=4)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if len(self.bands) != len(self.bulkheads) + 1:
            raise ValueError("a multi-temperature layout needs one band more than bulkheads")
        if len({b.label for b in self.bulkheads}) != len(self.bulkheads):
            raise ValueError("bulkhead labels must be unique")
        if len({b.label for b in self.bands}) != len(self.bands):
            raise ValueError("band labels must be unique")
        for first, second in pairwise(self.bulkheads):
            if second.min_x_cm < first.min_x_cm or second.max_x_cm < first.max_x_cm:
                raise ValueError("bulkheads must be listed from front to back")
        evaporators = [b.evaporator for b in self.bands if b.evaporator is not None]
        if len({e.label for e in evaporators}) != len(evaporators):
            raise ValueError("evaporator labels must be unique")
        for ahead, behind in pairwise(evaporators):
            if behind.x_cm < ahead.x_cm + ahead.length_cm:
                raise ValueError("evaporators must follow their bands front to back, apart")
        if self.foremost() is None:
            raise ValueError("no admissible bulkhead layout: the ranges leave no room")
        return self

    def foremost(self) -> tuple[float, ...] | None:
        """The foremost admissible positions, or ``None`` if the ranges admit none.

        Each bulkhead stands at its first grid position strictly behind the previous one (or the
        headboard) and behind the evaporator of the compartment in front of it: every
        compartment keeps a positive length. The layout is admissible only if each bulkhead's
        back face also stays in front of the next compartment's evaporator (ADR-0069).
        """
        positions: list[float] = []
        behind = 0.0
        for index, bulkhead in enumerate(self.bulkheads):
            x = bulkhead.min_x_cm
            if x <= behind + GRID_TOLERANCE_CM:
                gap = behind - bulkhead.min_x_cm + GRID_TOLERANCE_CM
                x += (math.floor(gap / bulkhead.step_cm) + 1) * bulkhead.step_cm
            front, back = self.evaporator_bounds(index)
            if x < front - _EVAPORATOR_SLACK_CM:
                x += math.ceil((front - _EVAPORATOR_SLACK_CM - x) / bulkhead.step_cm) * (
                    bulkhead.step_cm
                )
            if x > bulkhead.max_x_cm + GRID_TOLERANCE_CM:
                return None
            if x + bulkhead.thickness_cm > back + _EVAPORATOR_SLACK_CM:
                return None
            positions.append(x)
            behind = x + bulkhead.thickness_cm
        return tuple(positions)

    def evaporator_bounds(self, index: int) -> tuple[float, float]:
        """Where bulkhead ``index`` may stand so that both compartments keep their evaporators.

        Args:
            index: The bulkhead, 0 for the front one.

        Returns:
            The lowest front face (the end of the evaporator of the compartment in front of it,
            or 0) and the highest back face (the start of the evaporator of the compartment
            behind it, or infinity), in cm (ADR-0069 section 2).
        """
        ahead, behind = self.bands[index].evaporator, self.bands[index + 1].evaporator
        return (ahead.x_cm + ahead.length_cm if ahead is not None else 0.0,
                behind.x_cm if behind is not None else math.inf)  # fmt: skip


def _boxes_overlap(a: Box, b: Box) -> bool:
    """True if two boxes share a volume (touching faces do not count)."""
    return all(
        lo_a < hi_b and lo_b < hi_a
        for lo_a, hi_a, lo_b, hi_b in zip(
            a.origin.as_tuple(), a.max_corner_cm, b.origin.as_tuple(), b.max_corner_cm, strict=True
        )
    )


def _check_supports_order(supports: tuple[Support, ...]) -> None:
    positions = [s.x_cm for s in supports]
    if positions != sorted(positions) or len(set(positions)) != len(positions):
        raise ValueError("supports must be listed from front to back at distinct x_cm")
    if len({s.label for s in supports}) != len(supports):
        raise ValueError("support labels must be unique")


def _check_sharing(supports: tuple[Support, ...], sharing: tuple[LoadSharing, ...]) -> None:
    """Each sharing names two neighbouring axle groups, none twice (RE-04, ADR-0064)."""
    index = {s.label: i for i, s in enumerate(supports)}
    used: set[str] = set()
    for pair in sharing:
        first, second = pair.supports
        if first not in index or second not in index:
            raise ValueError(f"load sharing {first}/{second} names an unknown support")
        if index[second] != index[first] + 1:
            raise ValueError(f"load sharing {first}/{second}: list two neighbouring supports, "
                             "front first")  # fmt: skip
        if used & {first, second}:
            raise ValueError(f"load sharing {first}/{second}: a support shares one lever only")
        used |= {first, second}
        pair_supports = (supports[index[first]], supports[index[second]])
        if any(s.kind is not SupportKind.AXLE_GROUP for s in pair_supports):
            raise ValueError(f"load sharing {first}/{second}: only axle groups share a lever")
        if all(s.liftable for s in pair_supports):
            raise ValueError(f"load sharing {first}/{second}: at most one group is liftable")
        for lifted in (s for s in pair_supports if s.liftable):
            for role in ("driven", "steering"):
                others = [s for s in supports if getattr(s, role) and s is not lifted]
                if getattr(lifted, role) and not others:
                    raise ValueError(f"load sharing {first}/{second}: {lifted.label} is the only "
                                     f"{role} axle and cannot be liftable")  # fmt: skip
        if any(s.tare_load_kg is None for s in pair_supports):
            raise ValueError(f"load sharing {first}/{second}: give the tare load of both groups")
    missing = [s.label for s in supports if s.tare_load_kg is None]
    if sharing and missing:
        raise ValueError(f"with load sharing every support needs its tare load: {missing[0]} has "
                         "none")  # fmt: skip
    if sharing and len(supports) - len(sharing) != 2:
        raise ValueError("with load sharing, the supports must form exactly two lever points")


def _check_tare_split(supports: tuple[Support, ...], tare_kg: float) -> None:
    known = [s.tare_load_kg for s in supports if s.tare_load_kg is not None]
    if not known:
        return
    total = sum(known)
    allowed = max(_TARE_SPLIT_ABS_KG, _TARE_SPLIT_REL * tare_kg)
    if len(known) < len(supports):
        # Partly known: the known shares alone must not already exceed the tare.
        if total > tare_kg + allowed:
            raise ValueError(
                f"known tare loads of the supports ({total:g} kg) exceed tare_kg ({tare_kg:g} kg)"
            )
    elif abs(total - tare_kg) > allowed:
        raise ValueError(
            f"tare loads of the supports ({total:g} kg) are more than {allowed:g} kg away from "
            f"tare_kg ({tare_kg:g} kg)"
        )


class Vehicle(DomainModel):
    """A load carrier with everything the optimizer and the validator need (FL-01 to FL-07).

    One type serves both as a catalogue model and as a registered vehicle: a fleet vehicle is
    a copy of a model with its registration and deviations (FL-08, ADR-0008).

    ``body_temperature_min_c`` and ``body_temperature_max_c`` give the band the body *keeps on
    this trip* (set point and tolerance), not what the unit could reach; a temperature
    compartment's range has the same meaning. ``atp_class`` is the ATP marking of the
    equipment, e.g. ``FRC`` (mechanically refrigerated, reinforced insulation, class C) or
    ``IN``; the rules check that it can hold the band (TE-01, ADR-0016).

    Example:
        >>> van = Vehicle(
        ...     name="Van 3.5 t",
        ...     kind=VehicleKind.VAN,
        ...     body_type=BodyType.BOX,
        ...     interior=Dimensions(length_cm=420, width_cm=175, height_cm=190),
        ...     openings=(Opening(wall=Wall.REAR, width_cm=155, height_cm=180),),
        ...     weights=VehicleWeights(
        ...         gross_vehicle_weight_kg=3500, tare_kg=2300, payload_kg=1200
        ...     ),
        ...     supports=(
        ...         Support(label="front", kind=SupportKind.AXLE_GROUP, x_cm=-150,
        ...                 steering=True, driven=True, max_load_kg=1850),
        ...         Support(label="rear", kind=SupportKind.AXLE_GROUP, x_cm=250,
        ...                 max_load_kg=2300),
        ...     ),
        ... )
        >>> van.interior.volume_cm3 / 1e6
        13.965
    """

    name: Label
    make: Label | None = None
    model_designation: Label | None = None
    registration: Label | None = None
    kind: VehicleKind
    body_type: BodyType
    interior: Dimensions
    # Limits far above any real vehicle: every check and the 3D scene go through these lists (T17).
    openings: tuple[Opening, ...] = Field(min_length=1, max_length=20)
    # Separate from the wall openings: code that does not know them ignores them (ADR-0061).
    roof_openings: tuple[RoofOpening, ...] = Field(default=(), max_length=4)
    weights: VehicleWeights
    supports: tuple[Support, ...] = Field(default=(), max_length=8)
    # Pairs of axle groups sharing one lever point (RE-04, ADR-0064).
    load_sharing: tuple[LoadSharing, ...] = Field(default=(), max_length=2)
    operating_masses: tuple[OperatingMass, ...] = ()
    load_curve: tuple[LoadCurvePoint, ...] | None = None
    track_width_cm: PositiveCm | None = None
    floor: Floor = Floor()
    equipment: Equipment = Equipment()
    zones: tuple[Zone, ...] = Field(default=(), max_length=100)
    # Compartments whose bulkheads the engine places (TE-02, ADR-0062); None for a single band.
    multi_temperature: MultiTemperatureLayout | None = None
    # Air-flow gaps of a reefer (TE-03, ADR-0063); None: the rule set's defaults apply.
    airflow: AirflowClearances | None = None
    atp_class: Label | None = None
    body_temperature_min_c: Celsius | None = None
    body_temperature_max_c: Celsius | None = None
    archived: Flag = False

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.body_type is BodyType.CONTAINER) != (self.kind is VehicleKind.CONTAINER):
            raise ValueError("body type container goes with vehicle kind container, and only it")
        for index, opening in enumerate(self.openings):
            self._check_opening(index, opening)
        length, width, _ = self.interior.as_tuple()
        for index, roof in enumerate(self.roof_openings):
            beyond_x = roof.offset_x_cm + roof.length_cm > length
            if beyond_x or roof.offset_y_cm + roof.width_cm > width:
                raise ValueError(f"roof opening {index} lies outside the roof")
        self._check_zones()
        self._check_layout()
        self._check_airflow()
        self._check_rails()
        for point in self.equipment.lashing_points:
            if not self._holds_lashing_point(point.position):
                raise ValueError(f"lashing point {point.position.as_tuple()} is outside the body")
        self._check_supports()
        _check_sharing(self.supports, self.load_sharing)
        self._check_load_curve()
        low, high = self.body_temperature_min_c, self.body_temperature_max_c
        if (low is None) != (high is None):
            raise ValueError("give both body temperature limits or none")
        if low is not None and high is not None:
            if low > high:
                raise ValueError("body_temperature_min_c is above body_temperature_max_c")
            for zone in self.zones:
                z_low, z_high = zone.temperature_min_c, zone.temperature_max_c
                if z_low is not None and z_high is not None and not low <= z_low <= z_high <= high:
                    raise ValueError(f"zone {zone.label}: range outside the body temperature range")
            for band in self.multi_temperature.bands if self.multi_temperature else ():
                if not low <= band.temperature_min_c <= band.temperature_max_c <= high:
                    raise ValueError(f"band {band.label}: range outside the body temperature range")
        return self

    def _check_rails(self) -> None:
        heights = self.equipment.rail_heights_cm
        if heights and not self.equipment.has_rails:
            raise ValueError("rail heights are declared but the vehicle has no rails (ADR-0084)")
        if any(b <= a for a, b in pairwise(heights)):
            raise ValueError("rail heights are strictly ascending")
        if heights and heights[-1] >= self.interior.height_cm:
            raise ValueError(f"a rail at {heights[-1]:g} cm lies at or above the interior height")

    def _check_layout(self) -> None:
        layout = self.multi_temperature
        if layout is None:
            return
        fixed = {ZoneKind.TEMPERATURE_COMPARTMENT, ZoneKind.MOVABLE_BULKHEAD}
        if any(zone.kind in fixed for zone in self.zones):
            raise ValueError("a multi-temperature layout replaces compartment and movable "
                             "bulkhead zones; give one or the other")  # fmt: skip
        for bulkhead in layout.bulkheads:
            if bulkhead.max_x_cm + bulkhead.thickness_cm >= self.interior.length_cm:
                raise ValueError(f"bulkhead {bulkhead.label} can stand outside the cargo space")
            weighed = bulkhead.mass.tare_cog_x_cm if bulkhead.mass is not None else None
            if weighed is not None and weighed > self.interior.length_cm:
                raise ValueError(f"bulkhead {bulkhead.label}: tare_cog_x_cm lies outside the "
                                 "cargo space")  # fmt: skip
        length, _, height = self.interior.as_tuple()
        evaporators = [band.evaporator for band in layout.bands if band.evaporator is not None]
        for evaporator in evaporators:
            if evaporator.x_cm + evaporator.length_cm > length or evaporator.drop_cm >= height:
                raise ValueError(f"evaporator {evaporator.label} lies outside the cargo space")
        # The derived zones are named after the bands, bulkheads and evaporators: a fixed zone
        # of the same name would make findings ambiguous (ADR-0062 section 2, ADR-0069).
        derived = (
            {band.label for band in layout.bands}
            | {f"bulkhead {bulkhead.label}" for bulkhead in layout.bulkheads}
            | {f"evaporator {evaporator.label}" for evaporator in evaporators}
        )
        clash = sorted(derived & {zone.label for zone in self.zones})
        if clash:
            raise ValueError(f"zone {clash[0]} has the name of a compartment or bulkhead of "
                             "the multi-temperature layout")  # fmt: skip

    @property
    def cooled(self) -> bool:
        """True for a temperature-controlled body (TE-03, ADR-0063).

        A ``reefer`` body, or any body with temperature limits, a multi-temperature layout or a
        temperature compartment (a reefer container, for example).
        """
        return (
            self.body_type is BodyType.REEFER
            or self.body_temperature_min_c is not None
            or self.multi_temperature is not None
            or any(z.kind is ZoneKind.TEMPERATURE_COMPARTMENT for z in self.zones)
        )

    def _check_airflow(self) -> None:
        airflow = self.airflow
        if airflow is None:
            return
        if not self.cooled:
            raise ValueError("air-flow clearances belong to a cooled body (TE-03)")
        length, width, height = self.interior.as_tuple()
        if (airflow.ceiling_cm or 0.0) >= height:
            raise ValueError("the ceiling air gap leaves no height for the load")
        if (airflow.front_cm or 0.0) + (airflow.rear_cm or 0.0) >= length:
            raise ValueError("the front and rear air gaps leave no length for the load")
        if 2 * (airflow.walls_cm or 0.0) >= width:
            raise ValueError("the wall air gaps leave no width for the load")

    def _check_opening(self, index: int, opening: Opening) -> None:
        length, width, height = self.interior.as_tuple()
        along = width if opening.wall is Wall.REAR else length
        if opening.offset_cm + opening.width_cm > along:
            raise ValueError(f"opening {index} ({opening.wall}): opening is wider than its wall")
        if opening.sill_cm + opening.height_cm > height:
            raise ValueError(f"opening {index} ({opening.wall}): opening is higher than the body")

    def _check_zones(self) -> None:
        limits = self.interior.as_tuple()
        for zone in self.zones:
            low, high = zone.region.origin.as_tuple(), zone.region.max_corner_cm
            if any(v < 0 for v in low) or any(h > m for h, m in zip(high, limits, strict=True)):
                raise ValueError(f"zone {zone.label} lies outside the cargo space")
        compartments = [z for z in self.zones if z.kind is ZoneKind.TEMPERATURE_COMPARTMENT]
        for i, first in enumerate(compartments):
            for second in compartments[i + 1 :]:
                if _boxes_overlap(first.region, second.region):
                    raise ValueError(
                        f"temperature compartments {first.label} and {second.label} overlap"
                    )

    def _holds_lashing_point(self, point: Point3) -> bool:
        length, width, height = self.interior.as_tuple()
        rail = _LASHING_RAIL_OUTSIDE_CM
        inside = (
            0 <= point.x_cm <= length
            and -rail <= point.y_cm <= width + rail
            and 0 <= point.z_cm <= height
        )
        # A lashing point is fixed to the floor, a side wall (or its rail) or the headboard; one
        # floating in the middle of the cargo space is a data error.
        on_surface = point.z_cm == 0 or point.y_cm <= 0 or point.y_cm >= width or point.x_cm == 0
        return inside and on_surface

    def _check_supports(self) -> None:
        supports = self.supports
        _check_supports_order(supports)
        kinds = [s.kind for s in supports]
        axles = [s for s in supports if s.kind is SupportKind.AXLE_GROUP]
        if self.kind in _UNSUPPORTED_KINDS:
            if supports:
                raise ValueError(f"a {self.kind} has no supports of its own")
        elif self.kind is VehicleKind.SEMI_TRAILER:
            if kinds[:1] != [SupportKind.KINGPIN] or len(axles) != len(supports) - 1 or not axles:
                raise ValueError("a semi-trailer needs one kingpin in front of its axle groups")
        elif self.kind is VehicleKind.CENTRE_AXLE_TRAILER:
            if kinds[:1] != [SupportKind.DRAWBAR_COUPLING] or len(axles) != len(supports) - 1:
                raise ValueError(
                    "a centre-axle trailer needs one drawbar coupling in front of its axle groups"
                )
            if not axles:
                raise ValueError("a centre-axle trailer needs an axle group")
        else:
            if len(axles) != len(supports) or len(axles) < 2:
                raise ValueError(f"a {self.kind} needs at least two axle groups and nothing else")
            if self.kind in (VehicleKind.VAN, VehicleKind.RIGID_TRUCK):
                if not axles[0].steering:
                    raise ValueError(f"a {self.kind} needs a steering front axle")
                if not any(s.driven for s in axles):
                    raise ValueError(f"a {self.kind} needs a driven axle")
        if self.kind not in (VehicleKind.VAN, VehicleKind.RIGID_TRUCK) and any(
            s.driven for s in supports
        ):
            raise ValueError(f"a {self.kind} has no driven axle")
        _check_tare_split(supports, self.weights.tare_kg)

    def _check_load_curve(self) -> None:
        curve = self.load_curve
        if curve is None:
            return
        positions = [p.x_cm for p in curve]
        if len(curve) < 2:
            raise ValueError("a load curve needs at least two points")
        if any(b <= a for a, b in pairwise(positions)):
            raise ValueError("load curve positions must increase strictly")
        if positions[0] < 0 or positions[-1] > self.interior.length_cm:
            raise ValueError("load curve positions must lie within the cargo space")
        if any(p.max_payload_kg > self.weights.payload_kg for p in curve):
            raise ValueError("load curve exceeds the payload")


class Tractor(DomainModel):
    """The tractor unit of a semi-trailer combination (FL-03, FL-04, ADR-0008).

    Its own coordinate axis runs like the trailer's (x toward the rear) with the origin at its
    front axle, so the first support is at ``x_cm = 0``. The fifth wheel sits between the front
    axle and the last axle; behind the last axle it would unload the steering axle. The
    trailer's kingpin load acts on the fifth wheel at ``fifth_wheel_x_cm``.
    The combination is composed per load plan; the rules take the minimum of the trailer's
    kingpin rating, ``fifth_wheel_max_load_kg`` and what the tractor's axles can still carry.
    """

    name: Label
    make: Label | None = None
    model_designation: Label | None = None
    registration: Label | None = None
    tare_kg: PositiveKg
    tare_source: TareSource = TareSource.REGISTRATION
    gross_vehicle_weight_kg: PositiveKg
    gross_combination_weight_kg: PositiveKg
    # Two supports, or up to four with two sharing pairs (exactly two lever points, ADR-0064).
    supports: tuple[Support, ...] = Field(min_length=2, max_length=4)
    load_sharing: tuple[LoadSharing, ...] = Field(default=(), max_length=2)
    fifth_wheel_x_cm: FiniteCm
    fifth_wheel_max_load_kg: PositiveKg
    operating_masses: tuple[OperatingMass, ...] = ()
    archived: Flag = False

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.tare_kg >= self.gross_vehicle_weight_kg:
            raise ValueError("tare_kg must be below gross_vehicle_weight_kg")
        if self.gross_combination_weight_kg < self.gross_vehicle_weight_kg:
            raise ValueError("gross_combination_weight_kg is below gross_vehicle_weight_kg")
        _check_supports_order(self.supports)
        if any(s.kind is not SupportKind.AXLE_GROUP for s in self.supports):
            raise ValueError("a tractor rests on axle groups only")
        if not any(s.steering for s in self.supports):
            raise ValueError("a tractor needs a steering axle")
        if not any(s.driven for s in self.supports):
            raise ValueError("a tractor needs a driven axle")
        first, last = self.supports[0].x_cm, self.supports[-1].x_cm
        if first != 0:
            raise ValueError(
                "the tractor's origin is its front axle: the first support needs x_cm 0"
            )
        if not first < self.fifth_wheel_x_cm <= last:
            raise ValueError("the fifth wheel must sit behind the front axle, up to the last axle")
        _check_tare_split(self.supports, self.tare_kg)
        _check_sharing(self.supports, self.load_sharing)
        return self
