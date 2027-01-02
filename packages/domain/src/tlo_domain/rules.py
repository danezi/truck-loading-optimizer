"""Versioned rule sets: legal limits, acceleration coefficients and safety parameters.

Requirements: RG-02, AR-01, EM-02.

Rules change: Directive 96/53/EC is being revised, countries allow more or less on their own
roads, clients tune packaging factors per season. So the numbers the rules use are data, not
code. A :class:`RuleSet` is versioned, dated, of a given kind (law, standard, practice, project
assumption) and gives every value with its source. Values that come from secondary sources, or
that are project assumptions, are flagged ``verified=False`` (Phase 0 gate, risk R1).

Every field declares which direction is the more conservative one, the plausible range of its
values, and who may change it: law and standard values may only be made stricter by a client;
packaging factors and the minimum support may be tuned within safe bounds (EM-02).

When a transport crosses several countries, :func:`strictest` combines their rule sets value by
value. Limits that depend on the vehicle (axle spacing, number of axles) are separate fields,
one per band, so that a rule can never apply a limit to a configuration it was not made for.
A value that no selected set defines stays ``None``: the rules must then report a blocking gap
for the check that needs it, never assume a value (DM-03).

:func:`load_default_rule_sets` reads the rule sets shipped with this package; it is the only
function here that reads files. :func:`parse_rule_set` validates a rule set given as JSON text,
e.g. an updated set maintained by the vendor (RG-02).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from importlib import resources
from itertools import pairwise
from typing import Annotated, Any, Final, Self

from pydantic import BeforeValidator, Field, Strict, model_validator
from pydantic.config import JsonDict

from tlo_domain.base import DomainModel, Flag, Label
from tlo_domain.load_list import Identifier

__all__ = [
    "OVERRIDE_PREFIX",
    "AccelerationCoefficients",
    "AirflowDefaults",
    "DensityBands",
    "ErgonomicLimits",
    "FrictionFactors",
    "LashingFactors",
    "LegalWeights",
    "PackagingFactors",
    "Policy",
    "RuleSet",
    "RuleSetError",
    "RuleSetKind",
    "SecuringFactors",
    "SourcedValue",
    "StowageParameters",
    "Stricter",
    "load_default_rule_sets",
    "parse_rule_set",
    "strictest",
    "with_overrides",
]

Text = Annotated[str, Strict(), Field(min_length=1, max_length=500)]

#: Prefix of the source of a value set by a client override.
OVERRIDE_PREFIX: Final = "client override: "


def _iso_date(value: object) -> object:
    """Accept a date or an ISO ``YYYY-MM-DD`` string; never a number or a timestamp."""
    if isinstance(value, dt.datetime) or not isinstance(value, dt.date | str):
        raise ValueError("a date must be given as YYYY-MM-DD")
    if isinstance(value, str) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("a date must be given as YYYY-MM-DD")
    return value


#: A calendar date, given as a date or as ``YYYY-MM-DD``.
IsoDate = Annotated[dt.date, BeforeValidator(_iso_date)]


class RuleSetError(ValueError):
    """Raised when rule sets cannot be loaded, combined or overridden."""


class Stricter(StrEnum):
    """Which direction of a value is the more conservative one."""

    LOWER = "lower"
    HIGHER = "higher"


class Policy(StrEnum):
    """Who may change a value.

    ``fixed`` values (laws, standards, thresholds) only become stricter through a client
    override; ``tunable`` values move freely within their bounds (EM-02).
    """

    FIXED = "fixed"
    TUNABLE = "tunable"


@dataclass(frozen=True)
class _Spec:
    stricter: Stricter
    low: float
    high: float
    low_open: bool
    policy: Policy


class SourcedValue(DomainModel):
    """A number with its source; ``verified`` is false for secondary sources and assumptions."""

    value: Annotated[float, Strict(), Field(ge=0, le=1_000_000, allow_inf_nan=False)]
    source: Text
    verified: Flag = False


def _field(
    stricter: Stricter,
    description: str,
    *,
    low: float = 0.0,
    high: float = 1_000_000.0,
    low_open: bool = False,
    policy: Policy = Policy.FIXED,
) -> Any:
    """A rule-set field: an optional sourced value with its direction, bounds and policy."""
    # Exposed in the JSON schema under x-tlo-* keys, which schema tools ignore safely.
    spec: JsonDict = {"x-tlo-stricter": stricter.value, "x-tlo-low": low, "x-tlo-high": high,
                      "x-tlo-low-open": low_open, "x-tlo-policy": policy.value}  # fmt: skip
    return Field(default=None, description=description, json_schema_extra=spec)


class _Section(DomainModel):
    """A group of sourced values; each field declares direction, bounds and policy."""

    @classmethod
    def spec_of(cls, name: str) -> _Spec:
        """The specification of field ``name``."""
        extra = cls.model_fields[name].json_schema_extra
        if not isinstance(extra, dict):  # pragma: no cover - every field uses _field
            raise RuleSetError(f"{cls.__name__}.{name} has no specification")
        low, high = extra["x-tlo-low"], extra["x-tlo-high"]
        if not isinstance(low, int | float) or not isinstance(
            high, int | float
        ):  # pragma: no cover
            raise RuleSetError(f"{cls.__name__}.{name} has invalid bounds")
        return _Spec(
            stricter=Stricter(str(extra["x-tlo-stricter"])),
            low=float(low),
            high=float(high),
            low_open=extra["x-tlo-low-open"] is True,
            policy=Policy(str(extra["x-tlo-policy"])),
        )

    @classmethod
    def stricter_of(cls, name: str) -> Stricter:
        """The conservative direction of field ``name``."""
        return cls.spec_of(name).stricter

    @model_validator(mode="after")
    def _within_bounds(self) -> Self:
        for name in type(self).model_fields:
            value = getattr(self, name)
            if value is None:
                continue
            spec = type(self).spec_of(name)
            too_low = value.value <= spec.low if spec.low_open else value.value < spec.low
            if too_low or value.value > spec.high:
                bracket = "(" if spec.low_open else "["
                raise ValueError(
                    f"{name} {value.value:g} is outside its range {bracket}{spec.low:g}, "
                    f"{spec.high:g}]"
                )
        return self

    def combine(self, others: Iterable[Self]) -> Self:
        """Value by value, the most conservative of ``self`` and ``others``."""
        return type(self).model_validate(self._combined(others))

    def _combined(self, others: Iterable[Self]) -> dict[str, SourcedValue | None]:
        sections = [self, *others]
        combined: dict[str, SourcedValue | None] = {}
        for name in type(self).model_fields:
            present = [v for s in sections if (v := getattr(s, name)) is not None]
            if not present:
                combined[name] = None
                continue
            pick = min if type(self).stricter_of(name) is Stricter.LOWER else max
            # Ties keep the first set's value, so the result does not depend on hashing.
            best = pick(v.value for v in present)
            combined[name] = next(v for v in present if v.value == best)
        return combined


_L, _H = Stricter.LOWER, Stricter.HIGHER


class LegalWeights(_Section):
    """Legal weight limits (RG-01): maxima in kg, minimum shares as fractions.

    Limits that depend on the axle spacing or the number of axles are one field per band; a
    rule may only apply the field whose band matches the vehicle, and must report a blocking
    gap for a configuration no field covers. The lower of the legal and the manufacturer limit
    always applies (ADR-0008).
    """

    max_articulated_5_6_axles_kg: SourcedValue | None = _field(
        _L, "Articulated vehicle with 5 or 6 axles"
    )
    max_articulated_4_axles_kg: SourcedValue | None = _field(_L, "Articulated vehicle, 4 axles")
    max_rigid_2_axles_kg: SourcedValue | None = _field(_L, "Rigid motor vehicle with 2 axles")
    max_rigid_3_axles_kg: SourcedValue | None = _field(_L, "Rigid motor vehicle with 3 axles")
    max_single_axle_kg: SourcedValue | None = _field(_L, "Single non-driving axle")
    max_drive_axle_kg: SourcedValue | None = _field(_L, "Single driving axle")
    max_trailer_tandem_spacing_under_100_kg: SourcedValue | None = _field(
        _L, "Trailer tandem, axle spacing under 1.0 m"
    )
    max_trailer_tandem_spacing_100_130_kg: SourcedValue | None = _field(
        _L, "Trailer tandem, axle spacing 1.0 m to under 1.3 m"
    )
    max_trailer_tandem_spacing_130_180_kg: SourcedValue | None = _field(
        _L, "Trailer tandem, axle spacing 1.3 m to under 1.8 m"
    )
    max_trailer_tandem_spacing_180_plus_kg: SourcedValue | None = _field(
        _L, "Trailer tandem, axle spacing 1.8 m or more"
    )
    max_trailer_tridem_spacing_up_to_130_kg: SourcedValue | None = _field(
        _L, "Trailer tridem, axle spacing up to 1.3 m"
    )
    max_trailer_tridem_spacing_130_140_kg: SourcedValue | None = _field(
        _L, "Trailer tridem, axle spacing over 1.3 m up to 1.4 m"
    )
    max_motor_tandem_spacing_under_100_kg: SourcedValue | None = _field(
        _L, "Motor vehicle tandem, axle spacing under 1.0 m"
    )
    max_motor_tandem_spacing_100_130_kg: SourcedValue | None = _field(
        _L, "Motor vehicle tandem, axle spacing 1.0 m to under 1.3 m"
    )
    max_motor_tandem_spacing_130_180_kg: SourcedValue | None = _field(
        _L, "Motor vehicle tandem, axle spacing 1.3 m to under 1.8 m"
    )
    max_motor_tandem_spacing_130_180_air_twin_kg: SourcedValue | None = _field(
        _L, "Motor vehicle tandem, 1.3 m to under 1.8 m, twin tyres and air suspension"
    )
    max_rigid_3_axles_air_twin_kg: SourcedValue | None = _field(
        _L, "Rigid motor vehicle with 3 axles, driving tandem with twin tyres and air suspension"
    )
    min_drive_axle_share: SourcedValue | None = _field(
        _H, "Minimum share of the vehicle or combination weight on the drive axle(s)", high=1.0
    )
    min_steering_axle_share: SourcedValue | None = _field(
        _H, "Minimum share of the motor vehicle's own weight on the steering axle(s)", high=1.0
    )
    min_coupling_load_share: SourcedValue | None = _field(
        _H, "Minimum vertical load on a centre-axle trailer's coupling, share of its mass",
        high=1.0,
    )  # fmt: skip
    min_coupling_load_cap_kg: SourcedValue | None = _field(
        _H, "Coupling load above which the share-based minimum is not required", high=10_000.0
    )


class AccelerationCoefficients(_Section):
    """Acceleration coefficients for load securing, in g (AR-01, EN 12195-1, VDI 2700, CTU).

    A set is chosen as a whole (AR-01); a client may only make a value stricter. The tipping
    rule uses the larger of ``sideways_g`` and ``sideways_tipping_g`` sideways and reports a
    blocking gap when ``sideways_tipping_g`` is missing (ADR-0017): falling back to the sliding
    value would be less conservative.
    """

    forward_g: SourcedValue | None = _field(_H, "Forward (braking)", high=2.0, low_open=True)
    rearward_g: SourcedValue | None = _field(_H, "Rearward", high=2.0, low_open=True)
    sideways_g: SourcedValue | None = _field(_H, "Sideways (sliding)", high=2.0, low_open=True)
    sideways_tipping_g: SourcedValue | None = _field(
        _H, "Sideways, for the tipping check", high=2.0, low_open=True
    )
    vertical_dynamic_factor: SourcedValue | None = _field(
        _H, "Factor on static vertical loads for driving shocks (EM-05)", low=1.0, high=3.0
    )


class PackagingFactors(_Section):
    """Reduction factors and safety factor for packaging strength (EM-02, §4.2).

    The permissible static load is BCT x k_humidity x k_duration x k_overhang x k_stacking / S
    (specification §4.2); the vertical dynamic factor of EM-05 multiplies the load, once. In a
    reefer, or when the vehicle or the article temperature is unknown, the humidity factor is
    ``min(k_humidity, k_humidity_reefer)`` (DM-03). Without measured or estimated BCT, the
    default edge crush value and board thickness of the carton's wall class give a prudent
    McKee estimate (EM-01); an unknown packaging counts as single wall, the weakest.
    """

    safety_factor: SourcedValue | None = _field(
        _H, "Safety factor S", low=1.0, high=20.0, policy=Policy.TUNABLE
    )
    k_humidity: SourcedValue | None = _field(
        _L, "Humidity factor", high=1.0, low_open=True, policy=Policy.TUNABLE
    )
    k_humidity_reefer: SourcedValue | None = _field(
        _L, "Humidity factor in a reefer (humid)", high=1.0, low_open=True, policy=Policy.TUNABLE
    )
    k_duration: SourcedValue | None = _field(
        _L, "Storage time factor", high=1.0, low_open=True, policy=Policy.TUNABLE
    )
    k_overhang: SourcedValue | None = _field(
        _L, "Overhang factor", high=1.0, low_open=True, policy=Policy.TUNABLE
    )
    k_stacking: SourcedValue | None = _field(
        _L, "Cross-stacking factor", high=1.0, low_open=True, policy=Policy.TUNABLE
    )
    k_lying: SourcedValue | None = _field(
        _L,
        "Factor for a carton placed lying (flutes horizontal)",
        high=1.0,
        low_open=True,
        policy=Policy.TUNABLE,
    )
    default_ect_single_wall_n_per_cm: SourcedValue | None = _field(
        _L,
        "Edge crush value assumed for a single-wall carton without data (EM-01)",
        high=500.0,
        low_open=True,
    )
    default_board_single_wall_cm: SourcedValue | None = _field(
        _L,
        "Board thickness assumed for a single-wall carton without data (EM-01)",
        high=2.0,
        low_open=True,
    )
    default_ect_double_wall_n_per_cm: SourcedValue | None = _field(
        _L,
        "Edge crush value assumed for a double-wall carton without data (EM-01)",
        high=500.0,
        low_open=True,
    )
    default_board_double_wall_cm: SourcedValue | None = _field(
        _L,
        "Board thickness assumed for a double-wall carton without data (EM-01)",
        high=2.0,
        low_open=True,
    )
    default_ect_triple_wall_n_per_cm: SourcedValue | None = _field(
        _L,
        "Edge crush value assumed for a triple-wall carton without data (EM-01)",
        high=500.0,
        low_open=True,
    )
    default_board_triple_wall_cm: SourcedValue | None = _field(
        _L,
        "Board thickness assumed for a triple-wall carton without data (EM-01)",
        high=2.0,
        low_open=True,
    )


class StowageParameters(_Section):
    """Stowage parameters (ST-01, AR-03)."""

    min_support_ratio: SourcedValue | None = _field(
        _H, "Minimum share of an item's base that must be supported", low=0.7, high=1.0,
        policy=Policy.TUNABLE,
    )  # fmt: skip
    max_gap_cm: SourcedValue | None = _field(
        _L, "Largest void between items accepted without a blocking measure", high=200.0
    )
    max_headboard_gap_cm: SourcedValue | None = _field(
        _L, "Largest gap at the front wall that still counts as blocking (AR-02)", high=50.0
    )
    max_total_gap_cm: SourcedValue | None = _field(
        _L, "Largest sum of voids along one row in one direction (AR-03)", high=500.0
    )
    void_dunnage_bag_max_cm: SourcedValue | None = _field(
        _L, "Largest void for which a dunnage bag or wedges are proposed (AR-03)", high=200.0,
        policy=Policy.TUNABLE,
    )  # fmt: skip
    void_bracing_max_cm: SourcedValue | None = _field(
        _L, "Largest void for which bracing or fill material is proposed (AR-03)", high=500.0,
        policy=Policy.TUNABLE,
    )  # fmt: skip
    max_lateral_cog_offset_share: SourcedValue | None = _field(
        _L, "Largest lateral offset of the load's centre of gravity, share of the width (RE-02)",
        high=0.5,
    )  # fmt: skip
    max_cog_height_share: SourcedValue | None = _field(
        _L, "Highest centre of gravity of the load, share of the interior height (RE-02)",
        high=1.0, low_open=True,
    )  # fmt: skip
    max_half_length_cargo_share: SourcedValue | None = _field(
        _L, "Largest share of the cargo mass in one half of a container's length (RE-02)",
        low=0.5, high=1.0,
    )  # fmt: skip


class SecuringFactors(_Section):
    """Factors of the securing calculation (EN 12195-1, P1.15)."""

    friction_safety_factor: SourcedValue | None = _field(
        _L, "Factor fμ applied to the friction coefficient", high=1.0, low_open=True
    )
    anti_slip_mat_min_friction: SourcedValue | None = _field(
        _L, "Friction coefficient of a standard anti-slip mat", high=1.5, low_open=True
    )
    # Lifts a column standing on a listed mat in every height limit (ADR-0082 rule 5).
    anti_slip_mat_thickness_cm: SourcedValue | None = _field(
        # Never 0: the thinnest mats of the data sheets are 3 mm (security review, T05).
        _H,
        "Thickness of an anti-slip mat under a floor unit (cm)",
        low=0.3,
        high=3.0,
    )
    # A locking bar needs a void at least this deep and bears within half of it from a face's
    # edge (ADR-0084 section 3 rule 7). No default until it has a source (R1).
    locking_bar_section_cm: SourcedValue | None = _field(
        _H, "Section of a locking bar along the length (cm)", low=1.0, high=30.0
    )
    vertical_acceleration_g: SourcedValue | None = _field(
        _L, "Vertical acceleration cz reducing friction", low=0.5, high=1.0
    )
    en12642_l_front_share: SourcedValue | None = _field(
        _L, "EN 12642 L headboard strength, share of the payload", high=1.0
    )
    en12642_l_front_cap_n: SourcedValue | None = _field(
        _L, "EN 12642 L headboard strength, upper limit in N"
    )
    en12642_l_rear_share: SourcedValue | None = _field(
        _L, "EN 12642 L rear wall strength, share of the payload", high=1.0
    )
    en12642_l_rear_cap_n: SourcedValue | None = _field(
        _L, "EN 12642 L rear wall strength, upper limit in N"
    )
    en12642_l_side_share: SourcedValue | None = _field(
        _L, "EN 12642 L rigid side wall strength, share of the payload", high=1.0
    )
    en12642_xl_front_share: SourcedValue | None = _field(
        _L, "EN 12642 XL headboard strength, share of the payload", high=1.0
    )
    en12642_xl_rear_share: SourcedValue | None = _field(
        _L, "EN 12642 XL rear wall strength, share of the payload", high=1.0
    )
    en12642_xl_side_share: SourcedValue | None = _field(
        _L, "EN 12642 XL side wall strength, share of the payload", high=1.0
    )
    iso1496_end_wall_share: SourcedValue | None = _field(
        _L, "ISO 1496-1 container end wall strength, share of the payload", high=1.0
    )
    iso1496_door_share: SourcedValue | None = _field(
        _L, "ISO 1496-1 container door strength, share of the payload", high=1.0
    )
    iso1496_side_share: SourcedValue | None = _field(
        _L, "ISO 1496-1 container side wall strength, share of the payload", high=1.0
    )


class LashingFactors(_Section):
    """Values of the indicative strap count (EN 12195-1, AR-05, ADR-0078).

    ``fs`` values are the safety factors of friction lashing per direction (not ``f_mu``, which
    is ``securing.friction_safety_factor``); ``k`` the tension transfer factor; STF the standard
    tension force and LC the lashing capacity of one strap, in N (1 daN = 10 N). The angle cap
    and the light-vehicle coefficient are project assumptions.
    """

    fs_forward: SourcedValue | None = _field(
        _H, "Safety factor fs of friction lashing, forward", low=1.0, high=2.0
    )
    fs_rearward: SourcedValue | None = _field(
        _H, "Safety factor fs of friction lashing, rearward", low=1.0, high=2.0
    )
    fs_sideways: SourcedValue | None = _field(
        _H, "Safety factor fs of friction lashing, sideways", low=1.0, high=2.0
    )
    tension_transfer_k: SourcedValue | None = _field(
        _L, "Factor k: tension of both legs of a top-over strap over its tension", low=1.0,
        high=2.0,
    )  # fmt: skip
    strap_stf_n: SourcedValue | None = _field(
        _L, "Standard tension force STF of one strap (N)", low=500.0, high=10_000.0
    )
    strap_lc_n: SourcedValue | None = _field(
        _L, "Lashing capacity LC of one strap (N)", low=1000.0, high=100_000.0
    )
    max_vertical_angle_deg: SourcedValue | None = _field(
        _L, "Largest vertical angle of a strap leg counted (degrees)", high=90.0, low_open=True
    )
    min_top_over_lashings: SourcedValue | None = _field(
        _H, "Fewest top-over straps over a stack that is not blocked", high=10.0
    )
    light_vehicle_sideways_g: SourcedValue | None = _field(
        _H, "Sideways coefficient for vehicles up to 3.5 t, outside EN 12195-1", high=2.0
    )
    # Top-over lashing credit (ADR-0079 section 6): project assumptions.
    strap_anchor_offset_cm: SourcedValue | None = _field(
        _L, "Largest distance along the length between the two anchors of a strap (cm)",
        high=100.0,
    )  # fmt: skip
    strap_edge_margin_cm: SourcedValue | None = _field(
        _H, "Margin between a strap and the end of the block it holds (cm)", high=50.0
    )
    strap_pretension_max_n: SourcedValue | None = _field(
        _H, "Highest pretension of a strap pressing on the load (N)", low=500.0, high=20_000.0
    )
    min_straps_per_unblocked_block: SourcedValue | None = _field(
        _H, "Fewest straps over a long block held by lashing", low=1.0, high=10.0
    )
    two_strap_block_length_cm: SourcedValue | None = _field(
        _L, "Length above which a block held by lashing needs two straps (cm)", high=1000.0
    )
    min_top_over_angle_deg: SourcedValue | None = _field(
        _H, "Smallest vertical angle of a strap leg credited (degrees)", high=90.0
    )
    strap_min_top_clearance_cm: SourcedValue | None = _field(
        _H, "Room left between the load under a strap and the roof (cm)", high=100.0
    )
    # Placement tolerance of a strapped column (ADR-0081): a project assumption.
    placement_tolerance_cm: SourcedValue | None = _field(
        _H, "Placement error across and along a strap set must still hold (cm)", high=30.0
    )


class FrictionFactors(_Section):
    """Friction factors mu of surface pairs (EN 12195-1 Annex B, AR-05, ADR-0078).

    Underside first, floor second. A wooden underside counts as planed wood (sawn wood grips
    more, but it cannot be told apart); smooth aluminium floors count as steel sheet.
    """

    planed_wood_on_plywood: SourcedValue | None = _field(
        _L, "Planed wood on plywood or laminate", high=1.0, low_open=True
    )
    planed_wood_on_grooved_aluminium: SourcedValue | None = _field(
        _L, "Planed wood on grooved aluminium", high=1.0, low_open=True
    )
    planed_wood_on_steel_sheet: SourcedValue | None = _field(
        _L, "Planed wood on steel sheet", high=1.0, low_open=True
    )
    plastic_on_plywood: SourcedValue | None = _field(
        _L, "Plastic pallet on plywood or laminate", high=1.0, low_open=True
    )
    plastic_on_grooved_aluminium: SourcedValue | None = _field(
        _L, "Plastic pallet on grooved aluminium", high=1.0, low_open=True
    )
    plastic_on_steel_sheet: SourcedValue | None = _field(
        _L, "Plastic pallet on steel sheet", high=1.0, low_open=True
    )
    steel_on_plywood: SourcedValue | None = _field(
        _L, "Steel crate on plywood or laminate", high=1.0, low_open=True
    )
    steel_on_grooved_aluminium: SourcedValue | None = _field(
        _L, "Steel crate on grooved aluminium", high=1.0, low_open=True
    )
    steel_on_steel_sheet: SourcedValue | None = _field(
        _L, "Steel crate on steel sheet", high=1.0, low_open=True
    )


class AirflowDefaults(_Section):
    """Air-flow gaps of a reefer that declares none (TE-03, ADR-0063), in cm.

    A larger gap is the conservative value. Side walls get no default gap: trailers have ribbed
    or ducted walls; the validator's warning states that assumption.
    """

    ceiling_cm: SourcedValue | None = _field(
        _H, "Free height under the ceiling of a reefer", high=100.0,
    )  # fmt: skip
    front_cm: SourcedValue | None = _field(
        _H, "Free length in front of the refrigeration unit (headboard)", high=100.0,
    )  # fmt: skip
    rear_cm: SourcedValue | None = _field(
        _H, "Free length in front of the doors of a reefer", high=100.0,
    )  # fmt: skip


class ErgonomicLimits(_Section):
    """Manual placing heights by mass band (ST-04, ADR-0060), in cm from the cargo floor.

    The bands are fixed and inclusive at the top: up to 5, 10, 15 kg and up to
    ``manual_handling_max_kg``. The thresholds belong to a customer or site rule set (set with
    the occupational physician), never to a person: no worker attribute is stored (GDPR, AI Act
    Annex III, IA-02). Within a set the height must not rise with the mass. Like the
    other thresholds, a client override may only make them stricter (ADR-0060).
    """

    manual_handling_max_kg: SourcedValue | None = _field(
        _L, "Heaviest unit assumed to be placed by hand", high=50.0, low_open=True,
    )  # fmt: skip
    max_hand_height_up_to_5kg_cm: SourcedValue | None = _field(
        _L, "Highest hand height when placing a unit up to 5 kg", high=175.0, low_open=True,
    )  # fmt: skip
    max_hand_height_5_10kg_cm: SourcedValue | None = _field(
        _L, "Highest hand height when placing a unit above 5 kg up to 10 kg", high=175.0,
        low_open=True,
    )  # fmt: skip
    max_hand_height_10_15kg_cm: SourcedValue | None = _field(
        _L, "Highest hand height when placing a unit above 10 kg up to 15 kg", high=175.0,
        low_open=True,
    )  # fmt: skip
    max_hand_height_15_25kg_cm: SourcedValue | None = _field(
        _L, "Highest hand height when placing a unit above 15 kg up to the manual maximum",
        high=175.0, low_open=True,
    )  # fmt: skip

    def combine(self, others: Iterable[Self]) -> Self:
        """Band by band the lowest height; a heavier band also keeps a lighter band's lower one.

        Sets that define different bands could otherwise give a height rising with the mass;
        taking the lower one is the conservative reading (ADR-0060). A band no set defines stays
        undefined (DM-03).
        """
        combined = self._combined(others)
        lowest: SourcedValue | None = None
        for name in _ERGONOMIC_BANDS:
            value = combined[name]
            if value is None:
                continue
            if lowest is not None and value.value > lowest.value:
                combined[name] = lowest.model_copy(
                    update={"source": f"clamped to a lighter band: {lowest.source}"[:500]}
                )
            else:
                lowest = value
        return type(self).model_validate(combined)

    @model_validator(mode="after")
    def _height_falls_with_mass(self) -> Self:
        heights = [(name, value.value) for name in _ERGONOMIC_BANDS
                   if (value := getattr(self, name)) is not None]  # fmt: skip
        for (lighter, low), (heavier, high) in pairwise(heights):
            if high > low:
                raise ValueError(f"{heavier} is above {lighter}: heavier units go lower")
        return self


#: The height fields of :class:`ErgonomicLimits`, from the lightest band to the heaviest.
_ERGONOMIC_BANDS: Final = ("max_hand_height_up_to_5kg_cm", "max_hand_height_5_10kg_cm",
                           "max_hand_height_10_15kg_cm", "max_hand_height_15_25kg_cm")  # fmt: skip


class DensityBands(_Section):
    """Densities per content category in kg/m³, to estimate a missing weight (DM-02).

    Each category has a low and a high value; the estimate carries both so that every rule can
    take the conservative end (ADR-0011). A category without values cannot be estimated: the
    item's weight must be entered.
    """

    general_low_kg_per_m3: SourcedValue | None = _field(
        _L,
        "Low density of general (minimum axle loads, own-mass allowances)",
        low=1.0,
        high=25_000.0,
    )
    general_high_kg_per_m3: SourcedValue | None = _field(
        _H,
        "High density of general (payload, overload, crushing, securing)",
        low=1.0,
        high=25_000.0,
    )
    glass_low_kg_per_m3: SourcedValue | None = _field(
        _L,
        "Low density of glass (minimum axle loads, own-mass allowances)",
        low=1.0,
        high=25_000.0,
    )
    glass_high_kg_per_m3: SourcedValue | None = _field(
        _H,
        "High density of glass (payload, overload, crushing, securing)",
        low=1.0,
        high=25_000.0,
    )
    liquid_low_kg_per_m3: SourcedValue | None = _field(
        _L,
        "Low density of liquid (minimum axle loads, own-mass allowances)",
        low=1.0,
        high=25_000.0,
    )
    liquid_high_kg_per_m3: SourcedValue | None = _field(
        _H,
        "High density of liquid (payload, overload, crushing, securing)",
        low=1.0,
        high=25_000.0,
    )
    electronics_low_kg_per_m3: SourcedValue | None = _field(
        _L,
        "Low density of electronics (minimum axle loads, own-mass allowances)",
        low=1.0,
        high=25_000.0,
    )
    electronics_high_kg_per_m3: SourcedValue | None = _field(
        _H,
        "High density of electronics (payload, overload, crushing, securing)",
        low=1.0,
        high=25_000.0,
    )
    food_low_kg_per_m3: SourcedValue | None = _field(
        _L,
        "Low density of food (minimum axle loads, own-mass allowances)",
        low=1.0,
        high=25_000.0,
    )
    food_high_kg_per_m3: SourcedValue | None = _field(
        _H,
        "High density of food (payload, overload, crushing, securing)",
        low=1.0,
        high=25_000.0,
    )
    animal_feed_low_kg_per_m3: SourcedValue | None = _field(
        _L,
        "Low density of animal feed (minimum axle loads, own-mass allowances)",
        low=1.0,
        high=25_000.0,
    )
    animal_feed_high_kg_per_m3: SourcedValue | None = _field(
        _H,
        "High density of animal feed (payload, overload, crushing, securing)",
        low=1.0,
        high=25_000.0,
    )
    pharmaceutical_low_kg_per_m3: SourcedValue | None = _field(
        _L,
        "Low density of pharmaceutical (minimum axle loads, own-mass allowances)",
        low=1.0,
        high=25_000.0,
    )
    pharmaceutical_high_kg_per_m3: SourcedValue | None = _field(
        _H,
        "High density of pharmaceutical (payload, overload, crushing, securing)",
        low=1.0,
        high=25_000.0,
    )
    chemical_low_kg_per_m3: SourcedValue | None = _field(
        _L,
        "Low density of chemical (minimum axle loads, own-mass allowances)",
        low=1.0,
        high=25_000.0,
    )
    chemical_high_kg_per_m3: SourcedValue | None = _field(
        _H,
        "High density of chemical (payload, overload, crushing, securing)",
        low=1.0,
        high=25_000.0,
    )
    heavy_metal_low_kg_per_m3: SourcedValue | None = _field(
        _L,
        "Low density of heavy metal (minimum axle loads, own-mass allowances)",
        low=1.0,
        high=25_000.0,
    )
    heavy_metal_high_kg_per_m3: SourcedValue | None = _field(
        _H,
        "High density of heavy metal (payload, overload, crushing, securing)",
        low=1.0,
        high=25_000.0,
    )
    textile_low_kg_per_m3: SourcedValue | None = _field(
        _L,
        "Low density of textile (minimum axle loads, own-mass allowances)",
        low=1.0,
        high=25_000.0,
    )
    textile_high_kg_per_m3: SourcedValue | None = _field(
        _H,
        "High density of textile (payload, overload, crushing, securing)",
        low=1.0,
        high=25_000.0,
    )
    furniture_low_kg_per_m3: SourcedValue | None = _field(
        _L,
        "Low density of furniture (minimum axle loads, own-mass allowances)",
        low=1.0,
        high=25_000.0,
    )
    furniture_high_kg_per_m3: SourcedValue | None = _field(
        _H,
        "High density of furniture (payload, overload, crushing, securing)",
        low=1.0,
        high=25_000.0,
    )

    def band(self, category: str) -> tuple[SourcedValue, SourcedValue] | None:
        """``(low, high)`` density of a category, or ``None`` if either is missing."""
        low = getattr(self, f"{category}_low_kg_per_m3", None)
        high = getattr(self, f"{category}_high_kg_per_m3", None)
        if low is None or high is None:
            return None
        return (low, high)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        for name in type(self).model_fields:
            if not name.endswith("_low_kg_per_m3"):
                continue
            category = name.removesuffix("_low_kg_per_m3")
            low = getattr(self, name)
            high = getattr(self, f"{category}_high_kg_per_m3")
            # Both ends or none: otherwise a combination could end with low above high.
            if (low is None) != (high is None):
                raise ValueError(f"{category}: give both density values or none")
            if low is not None and high is not None and low.value > high.value:
                raise ValueError(f"{name} is above its high value")
        return self


#: The sections of a rule set, in order.
_SECTIONS: Final = ("weights", "accelerations", "packaging", "stowage", "securing", "densities",
                    "ergonomics", "airflow", "lashing", "friction")  # fmt: skip


class RuleSetKind(StrEnum):
    """What a rule set is: a law, a standard, a professional practice or a project assumption."""

    LAW = "law"
    STANDARD = "standard"
    PRACTICE = "practice"
    PROJECT = "project"


class RuleSet(DomainModel):
    """A versioned, dated rule set (RG-02).

    ``jurisdiction`` is ``EU``, an ISO 3166-1 alpha-2 code, ``MULTI`` for a combination of
    several, or ``ANY`` for standards and practices that apply wherever they are chosen.
    ``version`` is ``YYYY.N``. A combination made by :func:`strictest` lists the sets it was
    made of as ``id@version`` in ``components``, so that a plan records every version used
    (QL-03).
    """

    id: Identifier
    version: Annotated[str, Strict(), Field(pattern=r"^\d{4}\.\d+$")]
    valid_from: IsoDate
    valid_until: IsoDate | None = None
    kind: RuleSetKind
    jurisdiction: Annotated[str, Strict(), Field(pattern=r"^(EU|MULTI|ANY|[A-Z]{2})$")]
    title: Label
    weights: LegalWeights = LegalWeights()
    accelerations: AccelerationCoefficients = AccelerationCoefficients()
    packaging: PackagingFactors = PackagingFactors()
    stowage: StowageParameters = StowageParameters()
    securing: SecuringFactors = SecuringFactors()
    densities: DensityBands = DensityBands()
    ergonomics: ErgonomicLimits = ErgonomicLimits()
    airflow: AirflowDefaults = AirflowDefaults()
    lashing: LashingFactors = LashingFactors()
    friction: FrictionFactors = FrictionFactors()
    components: tuple[Annotated[str, Strict(), Field(max_length=120)], ...] = ()

    @model_validator(mode="after")
    def _dates(self) -> Self:
        if self.valid_until is not None and self.valid_until < self.valid_from:
            raise ValueError("valid_until is before valid_from")
        return self

    def values(self) -> dict[str, SourcedValue]:
        """All defined values as ``section.field`` -> value, in declaration order."""
        result: dict[str, SourcedValue] = {}
        for section_name in _SECTIONS:
            section = getattr(self, section_name)
            for name in type(section).model_fields:
                value = getattr(section, name)
                if value is not None:
                    result[f"{section_name}.{name}"] = value
        return result

    def unverified(self) -> tuple[str, ...]:
        """Names of the values that come from secondary sources or assumptions."""
        return tuple(name for name, value in self.values().items() if not value.verified)

    def is_valid_on(self, day: dt.date) -> bool:
        """True if the rule set applies on ``day``."""
        return self.valid_from <= day and (self.valid_until is None or day <= self.valid_until)


#: Kinds from the most to the least binding; a combination takes the most binding one.
_KIND_RANK: Final = (RuleSetKind.LAW, RuleSetKind.STANDARD, RuleSetKind.PRACTICE,
                     RuleSetKind.PROJECT)  # fmt: skip


def _version_key(version: str) -> tuple[int, int]:
    year, number = version.split(".")
    return (int(year), int(number))


def strictest(rule_sets: Iterable[RuleSet], on: dt.date | None = None) -> RuleSet:
    """Combine rule sets (crossed countries, chosen standards, defaults): strictest everywhere.

    Args:
        rule_sets: At least one rule set; order only decides which source is kept on ties.
        on: The transport date; every set must be valid on it. ``None`` skips the date check.

    Returns:
        The combined rule set; a single set is returned unchanged.

    Raises:
        RuleSetError: If no rule set is given, a set is not valid on ``on``, or the sets have
            no common validity period.
    """
    sets = list(rule_sets)
    if not sets:
        raise RuleSetError("at least one rule set is needed")
    if on is not None:
        for s in sets:
            if not s.is_valid_on(on):
                raise RuleSetError(f"rule set {s.id} {s.version} is not valid on {on}")
    first, rest = sets[0], sets[1:]
    if not rest:
        return first
    jurisdictions = sorted({s.jurisdiction for s in sets} - {"ANY"})
    ends = [s.valid_until for s in sets if s.valid_until is not None]
    start = max(s.valid_from for s in sets)
    if ends and min(ends) < start:
        raise RuleSetError("the rule sets have no common validity period")
    components = tuple(c for s in sets for c in (s.components or (f"{s.id}@{s.version}",)))
    digest = hashlib.sha256("\n".join(components).encode("utf-8")).hexdigest()[:16]
    if not jurisdictions:
        jurisdiction = "ANY"
    elif len(jurisdictions) == 1:
        jurisdiction = jurisdictions[0]
    else:
        jurisdiction = "MULTI"
    kind = min((s.kind for s in sets), key=_KIND_RANK.index)
    sections = {name: getattr(first, name).combine(getattr(s, name) for s in rest)
                for name in _SECTIONS}  # fmt: skip
    return RuleSet.model_validate(
        {
            "id": f"STRICTEST-{digest}",
            "version": max((s.version for s in sets), key=_version_key),
            "valid_from": start,
            "valid_until": min(ends) if ends else None,
            "kind": kind,
            "jurisdiction": jurisdiction,
            "title": f"Strictest of {len(components)} rule sets",
            "components": components,
            **sections,
        }
    )


def with_overrides(rule_set: RuleSet, overrides: Mapping[str, SourcedValue]) -> RuleSet:
    """Apply client parameters (EM-02) to a rule set.

    Apply overrides to the result of :func:`strictest`, never before it. Keys are
    ``section.field`` names. Tunable values (packaging factors, minimum support) may move within
    their bounds; all other values (legal weights, accelerations, gaps, securing factors,
    ergonomic limits) may only become stricter, and only when a selected rule set defines them:
    a fixed value enters only through a versioned, sourced rule set. Overridden values are
    marked ``client override:`` in their source and are never ``verified``.

    Raises:
        RuleSetError: For an unknown key, a value outside its bounds, a fixed value that would
            become less strict or that no selected set defines, or a source that is too long.
    """
    sections: dict[str, dict[str, Any]] = {
        name: getattr(rule_set, name).model_dump() for name in _SECTIONS
    }
    for key in sorted(overrides):
        section_name, _, field = key.partition(".")
        if section_name not in sections or field not in sections[section_name]:
            raise RuleSetError(f"unknown rule-set value {key}")
        spec = type(getattr(rule_set, section_name)).spec_of(field)
        new = overrides[key]
        current = getattr(getattr(rule_set, section_name), field)
        if spec.policy is Policy.FIXED:
            if current is None:
                raise RuleSetError(
                    f"{key} is not defined by the selected rule sets; select a rule set that "
                    "defines it"
                )
            if spec.stricter is Stricter.LOWER:
                relaxed = new.value > current.value
            else:
                relaxed = new.value < current.value
            if relaxed:
                raise RuleSetError(f"{key} may only become stricter")
        source = new.source
        if not source.startswith(OVERRIDE_PREFIX):
            source = OVERRIDE_PREFIX + source
        if len(source) > 500:
            raise RuleSetError(f"the source of {key} is longer than 500 characters")
        # The project has not checked a client's value, whatever the client claims.
        sections[section_name][field] = {"value": new.value, "source": source, "verified": False}
    try:
        return RuleSet.model_validate({**rule_set.model_dump(), **sections})
    except ValueError as exc:
        raise RuleSetError(f"invalid overrides: {exc}") from exc


def parse_rule_set(text: str) -> RuleSet:
    """Validate a rule set given as JSON text.

    Raises:
        RuleSetError: If the text is not a valid rule set.
    """
    try:
        return RuleSet.model_validate_json(text)
    except ValueError as exc:
        raise RuleSetError(f"invalid rule set: {exc}") from exc


def load_default_rule_sets() -> dict[str, RuleSet]:
    """The rule sets shipped with this package, by id (reads package data files).

    Raises:
        RuleSetError: If a shipped file is invalid or two files share an id.
    """
    folder = resources.files("tlo_domain") / "data" / "rule_sets"
    result: dict[str, RuleSet] = {}
    for entry in sorted(folder.iterdir(), key=lambda e: e.name):
        if not entry.name.endswith(".json"):
            continue
        rule_set = parse_rule_set(entry.read_text(encoding="utf-8"))
        if rule_set.id in result:
            raise RuleSetError(f"two shipped rule sets have the id {rule_set.id}")
        result[rule_set.id] = rule_set
    return result
