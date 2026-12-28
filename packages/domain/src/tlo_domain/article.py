"""Articles and load units: shape, contents, packaging, orientation, stacking, ADR (MA-01 to MA-07).

An :class:`Article` describes one kind of load unit as it appears in a load list: a carton, a
pallet, a drum, a coil, a pipe, a bag, an IBC, a machine or a roll cage (specification §4.1).
Its :attr:`Article.shape` gives the geometric model: every shape yields an axis-aligned
bounding box and the orientations that its geometry admits (a pallet stays on its base, a
lying cylinder never stands on its end).

The other parts are data that the loading rules read: the contents (MA-02, §4.3), the packaging
and its compression strength (MA-03, §4.2), the orientations and stacking limits the shipper
declares (MA-04, MA-05), an off-centre centre of gravity (MA-06) and dangerous-goods data
(MA-07, §5.4). Combining the shape's orientations with the declared ones, estimating a missing
BCT or checking the load on top of an item are rules, implemented independently by the engine
and the validator (ADR-0004).

**Missing data are never optimistic (DM-03).** Fields the shipper did not declare are ``None``
(or ``UNKNOWN``, or an empty tuple), never a value that would make the item look robust: the
rules then apply the conservative assumption and flag it.

Positions inside an item (centre of gravity, handling and lashing points) are measured from the
corner of its bounding box closest to the origin, in the item's own frame (length along x,
width along y, height along z), before any rotation. Values marked as coming from ADR, FEFCO or
EPAL documents are taken from secondary sources until the official texts are available (Phase 0
gate, risk R1).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, Strict, model_validator

from tlo_domain.base import (
    Celsius,
    Count,
    DomainModel,
    Flag,
    Fraction,
    Label,
    NonNegativeCm,
    NonNegativeKg,
    PositiveCm,
    PositiveKg,
    PositiveN,
)
from tlo_domain.geometry import Dimensions, Point3
from tlo_domain.orientation import Orientation

__all__ = [
    "CLASSES_WITHOUT_PACKING_GROUP",
    "DANGER_LABEL_PATTERN",
    "AdrClass",
    "Article",
    "ArticleLashingPoint",
    "BagShape",
    "BoxShape",
    "ContentCategory",
    "Contents",
    "CylinderAxis",
    "CylinderShape",
    "DangerousGoods",
    "DataSource",
    "FluteType",
    "ForkEntry",
    "Fragility",
    "Handling",
    "HandlingOverrides",
    "IbcShape",
    "LoadUnitShape",
    "LongGoodsShape",
    "MachineShape",
    "OrientationRules",
    "Packaging",
    "PackagingType",
    "PackingGroup",
    "PalletShape",
    "PalletType",
    "PhysicalState",
    "RollCageShape",
    "Stacking",
    "TunnelCode",
    "UndersideMaterial",
    "flute_thickness_range_cm",
    "primary_label_fits",
]

_ALL = frozenset(Orientation)
#: Orientations with the original height axis vertical; the rotation decides up or down.
_UPRIGHT = frozenset(o for o in Orientation if o.keeps_height_vertical)
#: Orientations that keep the original length horizontal (long goods, lying cylinders).
_LENGTH_HORIZONTAL = frozenset(o for o in Orientation if o.value[2] != "L")
#: Orientations with the original length along x (axis parallel to the vehicle's length).
_LENGTH_ALONG_X = frozenset(o for o in Orientation if o.value[0] == "L")
#: Orientations with the original length along y (axis across the vehicle).
_LENGTH_ALONG_Y = frozenset(o for o in Orientation if o.value[1] == "L")


class _Shape(DomainModel):
    """Common interface of the load unit shapes."""

    def bounding_box(self) -> Dimensions:  # pragma: no cover - every shape overrides it
        """Axis-aligned bounding box in the item's own frame (cm)."""
        raise NotImplementedError

    def admissible_orientations(self) -> frozenset[Orientation]:
        """Orientations the geometry of the shape admits (before any declared restriction)."""
        return _ALL

    def up_axis(self) -> str:
        """The own-frame axis (``"L"``, ``"W"`` or ``"H"``) pointing up when "this way up".

        ``H`` for every shape except a cylinder described lying, whose axis ``L`` points up
        when it stands on its end (ADR-0009).
        """
        return "H"


class BoxShape(_Shape):
    """A rectangular box: carton, package, crate, plastic container, furniture (bounding box)."""

    kind: Literal["box"] = "box"
    size: Dimensions

    def bounding_box(self) -> Dimensions:
        """The box itself."""
        return self.size


class PalletType(StrEnum):
    """Pallet base (§4.1); the base footprint in cm is given by :attr:`base_cm`."""

    EUR = "eur"
    INDUSTRIAL = "industrial"
    HALF = "half"
    CUSTOM = "custom"

    @property
    def base_cm(self) -> tuple[float, float] | None:
        """Length and width of the base in cm (EPAL dimensions), ``None`` for a custom pallet."""
        return {
            PalletType.EUR: (120.0, 80.0),
            PalletType.INDUSTRIAL: (120.0, 100.0),
            PalletType.HALF: (80.0, 60.0),
        }.get(self)


class ForkEntry(StrEnum):
    """From which sides forks can enter the pallet (ST-03).

    ``short_side``: forks enter through the short face and run along the length. A EUR pallet
    is four-way for forklifts, while hand pallet trucks enter through the 80 cm face only
    (EPAL, secondary source).
    """

    SHORT_SIDE = "short_side"
    LONG_SIDE = "long_side"
    FOUR_WAY = "four_way"


class PalletShape(_Shape):
    """A loaded pallet: base plus load, as one rigid box that always stays on its base.

    ``size`` is the outer size including the load and the pallet. A load overhanging the base
    is allowed (the rules penalise it, EM-04); support and load transfer use the base, centred
    under the load. Give the longer base side as the length: a EUR pallet is 120 x 80, not
    80 x 120.
    """

    kind: Literal["pallet"] = "pallet"
    pallet_type: PalletType
    size: Dimensions
    base_length_cm: PositiveCm | None = None
    base_width_cm: PositiveCm | None = None
    base_height_cm: PositiveCm | None = None
    fork_entry: ForkEntry | None = None

    @model_validator(mode="after")
    def _base(self) -> Self:
        standard = self.pallet_type.base_cm
        given = (self.base_length_cm, self.base_width_cm)
        if standard is None:
            base_length, base_width = given
            if base_length is None or base_width is None:
                raise ValueError("a custom pallet needs base_length_cm and base_width_cm")
            length, width = base_length, base_width
        else:
            if any(v is not None for v in given) and given != standard:
                raise ValueError(
                    f"a {self.pallet_type} pallet base is {standard[0]:g} x {standard[1]:g}; "
                    "give both base sides with these values or neither"
                )
            length, width = standard
        if length < width:
            raise ValueError("give the longer base side as the length")
        if self.size.length_cm < length or self.size.width_cm < width:
            raise ValueError(
                f"the load is smaller than its pallet base ({length:g} x {width:g} cm)"
            )
        if self.base_height_cm is not None and self.base_height_cm >= self.size.height_cm:
            raise ValueError("base_height_cm must be below the total height")
        return self

    @property
    def base_cm(self) -> tuple[float, float]:
        """Length and width of the base (cm), the area that carries the load."""
        standard = self.pallet_type.base_cm
        if standard is not None:
            return standard
        length, width = self.base_length_cm, self.base_width_cm
        if length is None or width is None:  # pragma: no cover - rejected by the validator
            raise ValueError("a custom pallet needs base_length_cm and base_width_cm")
        return (length, width)

    def bounding_box(self) -> Dimensions:
        """The pallet with its load."""
        return self.size

    def admissible_orientations(self) -> frozenset[Orientation]:
        """A pallet keeps its height axis vertical (and upright: ADR-0009)."""
        return _UPRIGHT


class CylinderAxis(StrEnum):
    """Direction of a cylinder's axis: coil "eye to sky" is ``vertical``, "eye to side" lies.

    ``longitudinal``: axis along the vehicle (x), the cylinder can roll sideways.
    ``transverse``: axis across the vehicle (y), it can roll forwards and backwards.
    ``horizontal``: lying, either direction. ``any``: may stand or lie (paper reels, drums).
    """

    VERTICAL = "vertical"
    LONGITUDINAL = "longitudinal"
    TRANSVERSE = "transverse"
    HORIZONTAL = "horizontal"
    ANY = "any"


class CylinderShape(_Shape):
    """A cylinder: roll, coil, drum (§4.1).

    In the item's own frame the axis is the height when ``axis`` is vertical (bounding box
    diameter x diameter x length) and the length otherwise (length x diameter x diameter).
    A standing cylinder covers π/4 of its bounding-box footprint and a lying one touches the
    floor along a line; the support rules take this into account.
    """

    kind: Literal["cylinder"] = "cylinder"
    diameter_cm: PositiveCm
    length_cm: PositiveCm
    axis: CylinderAxis

    def bounding_box(self) -> Dimensions:
        """Square section of side ``diameter_cm`` around the axis."""
        d, length = self.diameter_cm, self.length_cm
        if self.axis is CylinderAxis.VERTICAL:
            return Dimensions(length_cm=d, width_cm=d, height_cm=length)
        return Dimensions(length_cm=length, width_cm=d, height_cm=d)

    def up_axis(self) -> str:
        """``H`` for a standing cylinder; ``L`` (its axis) for one described lying."""
        return "H" if self.axis is CylinderAxis.VERTICAL else "L"

    def admissible_orientations(self) -> frozenset[Orientation]:
        """Orientations that keep the axis in its declared direction."""
        return {
            CylinderAxis.VERTICAL: _UPRIGHT,
            CylinderAxis.LONGITUDINAL: _LENGTH_ALONG_X,
            CylinderAxis.TRANSVERSE: _LENGTH_ALONG_Y,
            CylinderAxis.HORIZONTAL: _LENGTH_HORIZONTAL,
            CylinderAxis.ANY: _ALL,
        }[self.axis]


class LongGoodsShape(_Shape):
    """Long goods: tubes, profiles, timber, panels. Never placed on their end.

    ``length_cm`` must be strictly the longest side, so that "on its end" is unambiguous.
    ``max_overhang_cm`` and ``min_supports`` are the shipper's limits for overhang and for the
    number of supports under the goods (§4.1).
    """

    kind: Literal["long_goods"] = "long_goods"
    size: Dimensions
    max_overhang_cm: NonNegativeCm | None = None
    min_supports: Annotated[Count, Field(ge=1, le=50)] | None = None

    @model_validator(mode="after")
    def _length_is_longest(self) -> Self:
        if self.size.length_cm <= max(self.size.width_cm, self.size.height_cm):
            raise ValueError("long goods: length_cm must be strictly the longest side")
        return self

    def bounding_box(self) -> Dimensions:
        """The elongated box."""
        return self.size

    def admissible_orientations(self) -> frozenset[Orientation]:
        """The length stays horizontal."""
        return _LENGTH_HORIZONTAL


class BagShape(_Shape):
    """A bag or big bag: a deformable box that lies on its full base."""

    kind: Literal["bag"] = "bag"
    size: Dimensions
    big_bag: Flag = False

    def bounding_box(self) -> Dimensions:
        """The filled bag."""
        return self.size

    def admissible_orientations(self) -> frozenset[Orientation]:
        """A bag keeps its base down (support over the full surface)."""
        return _UPRIGHT


class IbcShape(_Shape):
    """An intermediate bulk container: upright only, usually liquid inside (§4.1).

    ADR defines an IBC as holding at most 3 000 l (1.2.1, secondary source). A partly filled IBC
    is the worst case for sloshing, so the fill ratio is recorded when known.
    """

    kind: Literal["ibc"] = "ibc"
    size: Dimensions
    volume_l: Annotated[float, Strict(), Field(gt=0, le=3_000, allow_inf_nan=False)] | None = None
    fill_ratio: Fraction | None = None

    def bounding_box(self) -> Dimensions:
        """The cage with its pallet."""
        return self.size

    def admissible_orientations(self) -> frozenset[Orientation]:
        """An IBC stands on its pallet."""
        return _UPRIGHT


class MachineShape(_Shape):
    """A machine or piece of equipment: bounding box, usually with an off-centre CoG (MA-06)."""

    kind: Literal["machine"] = "machine"
    size: Dimensions

    def bounding_box(self) -> Dimensions:
        """The bounding box of the machine."""
        return self.size

    def admissible_orientations(self) -> frozenset[Orientation]:
        """A machine stands on its base."""
        return _UPRIGHT


class RollCageShape(_Shape):
    """A roll container or roll cage: a box on wheels, upright only, not stackable (§4.1)."""

    kind: Literal["roll_cage"] = "roll_cage"
    size: Dimensions
    has_brakes: Flag | None = None

    def bounding_box(self) -> Dimensions:
        """The cage with its wheels."""
        return self.size

    def admissible_orientations(self) -> frozenset[Orientation]:
        """A roll cage stands on its wheels."""
        return _UPRIGHT


#: Shape of a load unit, selected by its ``kind`` field. Administrator-defined types (§4.1)
#: need a later extension of this closed set.
LoadUnitShape = Annotated[
    BoxShape
    | PalletShape
    | CylinderShape
    | LongGoodsShape
    | BagShape
    | IbcShape
    | MachineShape
    | RollCageShape,
    Field(discriminator="kind"),
]


class ContentCategory(StrEnum):
    """Contents category (MA-02); the default protection rules of §4.3 depend on it."""

    GENERAL = "general"
    GLASS = "glass"
    LIQUID = "liquid"
    ELECTRONICS = "electronics"
    FOOD = "food"
    ANIMAL_FEED = "animal_feed"
    PHARMACEUTICAL = "pharmaceutical"
    CHEMICAL = "chemical"
    HEAVY_METAL = "heavy_metal"
    TEXTILE = "textile"
    FURNITURE = "furniture"


class Fragility(StrEnum):
    """How easily the contents break."""

    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Contents(DomainModel):
    """What is inside the load unit (MA-02, TE-01).

    ``categories`` may hold several categories (a bottle of wine is food, glass and liquid); the
    rules apply all of them. An empty tuple and ``fragility=None`` mean "not declared", which
    the rules treat conservatively (DM-03). A temperature range may be one-sided ("below
    25 °C", "protect from frost").
    """

    categories: tuple[ContentCategory, ...] = ()
    fragility: Fragility | None = None
    moisture_sensitive: Flag | None = None
    emits_odour: Flag = False
    odour_sensitive: Flag = False
    soiling: Flag = False
    temperature_min_c: Celsius | None = None
    temperature_max_c: Celsius | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if len(set(self.categories)) != len(self.categories):
            raise ValueError("content categories must not repeat")
        low, high = self.temperature_min_c, self.temperature_max_c
        if low is not None and high is not None and low > high:
            raise ValueError("temperature_min_c is above temperature_max_c")
        return self


class PackagingType(StrEnum):
    """Packaging type (MA-03). ``UNKNOWN`` makes the strength rule assume the weakest carton."""

    UNKNOWN = "unknown"
    NONE = "none"
    SINGLE_WALL_CARTON = "single_wall_carton"
    DOUBLE_WALL_CARTON = "double_wall_carton"
    TRIPLE_WALL_CARTON = "triple_wall_carton"
    WOODEN_CRATE = "wooden_crate"
    PLASTIC_CONTAINER = "plastic_container"
    DRUM = "drum"
    FILM = "film"
    OTHER = "other"


class FluteType(StrEnum):
    """Flute profile of corrugated board (single or combined)."""

    A = "A"
    B = "B"
    C = "C"
    E = "E"
    F = "F"
    BC = "BC"
    EB = "EB"
    AAA = "AAA"


#: Flutes per wall type of corrugated board.
_FLUTES_PER_WALL = {
    PackagingType.SINGLE_WALL_CARTON: frozenset({FluteType.A, FluteType.B, FluteType.C,
                                                 FluteType.E, FluteType.F}),
    PackagingType.DOUBLE_WALL_CARTON: frozenset({FluteType.BC, FluteType.EB}),
    PackagingType.TRIPLE_WALL_CARTON: frozenset({FluteType.AAA}),
}  # fmt: skip

#: Plausible board thickness per flute in cm, nominal value with a generous tolerance (FEFCO
#: and supplier data sheets, secondary sources; verify). Used only to catch unit mistakes.
_FLUTE_THICKNESS_CM = {
    FluteType.F: (0.05, 0.15),
    FluteType.E: (0.10, 0.22),
    FluteType.B: (0.20, 0.38),
    FluteType.C: (0.30, 0.48),
    FluteType.A: (0.40, 0.60),
    FluteType.EB: (0.35, 0.60),
    FluteType.BC: (0.55, 0.85),
    FluteType.AAA: (1.20, 1.90),
}


def flute_thickness_range_cm(flute: FluteType) -> tuple[float, float]:
    """Plausible board thickness of a flute, ``(low, high)`` in cm (secondary sources; verify)."""
    return _FLUTE_THICKNESS_CM[flute]


class Packaging(DomainModel):
    """Packaging and its compression strength (MA-03, EM-01).

    ``bct_n`` is the measured box compression test value, under standard conditioning (23 °C,
    50 % relative humidity), for the original vertical direction only: a carton laid on its side
    loses it. Without it, the strength rule (P1.11) estimates the BCT with the McKee formula
    from ``ect_n_per_cm`` and ``board_thickness_cm``, or falls back to a conservative default
    for the wall type, and flags the estimate. ``ect_n_per_cm`` is the edge crush resistance in
    N/cm (1 kN/m = 10 N/cm). Only a box shape has a strength model (ADR-0013); on a pallet or
    other shape the values describe one carton of the unit load and are kept, but not used
    until a unit-load model exists.

    Upper bounds are deliberately tight: a value typed in the wrong unit (ECT in N/m, thickness
    in mm) would overestimate the strength and is rejected instead.
    """

    type: PackagingType = PackagingType.UNKNOWN
    flute: FluteType | None = None
    bct_n: PositiveN | None = None
    ect_n_per_cm: Annotated[float, Strict(), Field(gt=0, le=500, allow_inf_nan=False)] | None = None
    board_thickness_cm: Annotated[PositiveCm, Field(le=2.0)] | None = None

    @model_validator(mode="after")
    def _board(self) -> Self:
        board = (self.flute, self.ect_n_per_cm, self.board_thickness_cm)
        flutes = _FLUTES_PER_WALL.get(self.type)
        if flutes is None:
            if any(v is not None for v in board):
                raise ValueError("flute, ECT and board thickness apply to cartons only")
            return self
        if self.flute is not None and self.flute not in flutes:
            raise ValueError(f"flute {self.flute} does not match a {self.type}")
        if self.board_thickness_cm is not None:
            # Without a flute, the thickness must fit at least one flute of the wall type.
            candidates = (self.flute,) if self.flute is not None else tuple(flutes)
            low = min(_FLUTE_THICKNESS_CM[f][0] for f in candidates)
            high = max(_FLUTE_THICKNESS_CM[f][1] for f in candidates)
            if not low <= self.board_thickness_cm <= high:
                what = f"flute {self.flute}" if self.flute is not None else f"a {self.type}"
                raise ValueError(
                    f"board_thickness_cm {self.board_thickness_cm:g} is implausible for {what} "
                    f"({low:g} to {high:g} cm); check the unit"
                )
        return self


class OrientationRules(DomainModel):
    """Orientations declared by the shipper (MA-04).

    ``this_side_up`` requires an upright rotation: the original height vertical and pointing up
    ("this way up", "do not lay flat"), so the item is neither lying nor upside down (ADR-0009).
    ``allowed`` lists the permitted orientations when they are narrower, e.g. a glass
    pane that must stand on its edge (``None``: no restriction). The rules combine these with the
    shape's admissible orientations; an item with no remaining orientation cannot be placed.

    An undeclared carton may be turned on its side; its measured BCT then no longer applies, and
    the strength rule uses the conservative default for that direction.
    """

    this_side_up: Flag = False
    allowed: tuple[Orientation, ...] | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if self.allowed is not None:
            if not self.allowed:
                raise ValueError("allowed orientations must not be empty; omit the field instead")
            if len(set(self.allowed)) != len(self.allowed):
                raise ValueError("allowed orientations must not repeat")
            if self.this_side_up and not all(o.keeps_height_vertical for o in self.allowed):
                raise ValueError(
                    "this_side_up contradicts an allowed orientation that is not upright"
                )
        return self


class Stacking(DomainModel):
    """Stacking limits declared by the shipper (MA-05).

    ``may_rest_on_others``: the item may be placed on other items. ``nothing_on_top``: no item
    may be placed on it. "Non gerbable" from an import sets both to the restrictive value.
    ``max_levels``: at most ``max_levels - 1`` tiers of load units of any kind above it
    (an ISO 780 stacking limit of n packages gives ``max_levels = n + 1``).
    ``max_load_on_top_kg``: the largest static mass that may rest on it; the dynamic factor of
    EM-05 still applies. ``None`` means not declared: the strength rule decides, conservatively.
    """

    may_rest_on_others: Flag | None = None
    nothing_on_top: Flag | None = None
    max_levels: Annotated[Count, Field(ge=1, le=100)] | None = None
    max_load_on_top_kg: NonNegativeKg | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.nothing_on_top and self.max_load_on_top_kg not in (None, 0):
            raise ValueError("nothing_on_top contradicts a positive max_load_on_top_kg")
        if self.nothing_on_top and self.max_levels not in (None, 1):
            raise ValueError("nothing_on_top contradicts max_levels above 1")
        if self.max_levels == 1 and self.max_load_on_top_kg not in (None, 0):
            raise ValueError(
                "max_levels 1 (nothing above) contradicts a positive max_load_on_top_kg"
            )
        return self


class AdrClass(StrEnum):
    """Dangerous-goods class of ADR (§5.4). Class 1 is refined by ``classification_code``."""

    CLASS_1 = "1"
    CLASS_2 = "2"
    CLASS_3 = "3"
    CLASS_4_1 = "4.1"
    CLASS_4_2 = "4.2"
    CLASS_4_3 = "4.3"
    CLASS_5_1 = "5.1"
    CLASS_5_2 = "5.2"
    CLASS_6_1 = "6.1"
    CLASS_6_2 = "6.2"
    CLASS_7 = "7"
    CLASS_8 = "8"
    CLASS_9 = "9"


#: Classes that never carry a packing group in ADR (secondary source; verify).
CLASSES_WITHOUT_PACKING_GROUP = frozenset({AdrClass.CLASS_1, AdrClass.CLASS_2, AdrClass.CLASS_7})


class PackingGroup(StrEnum):
    """ADR packing group: I high, II medium, III low danger."""

    I = "I"  # noqa: E741 - the official name of the group
    II = "II"
    III = "III"


class TunnelCode(StrEnum):
    """ADR tunnel restriction code of table A (secondary source; verify)."""

    B = "B"
    B1000C = "B1000C"
    B_D = "B/D"
    B_E = "B/E"
    C = "C"
    C_D = "C/D"
    C_E = "C/E"
    C5000D = "C5000D"
    D = "D"
    D_E = "D/E"
    E = "E"
    NONE = "-"


class PhysicalState(StrEnum):
    """Physical state; the 1.1.3.6 quantity counts mass, volume or capacity depending on it."""

    SOLID = "solid"
    LIQUID = "liquid"
    GAS = "gas"
    ARTICLE = "article"


#: Danger labels of ADR 5.2.2.2 (one label for divisions 1.1 to 1.3; radioactive 7A to 7E;
#: 9A lithium batteries). Secondary source; verify.
DANGER_LABEL_PATTERN = r"^(1(\.[4-6])?|2\.[1-3]|3|4\.[1-3]|5\.[12]|6\.[12]|7[ABCE]|8|9A?)$"

#: Prefix of the primary label for classes whose labels differ from the class number.
_LABEL_PREFIX = {
    AdrClass.CLASS_1: "1",
    AdrClass.CLASS_2: "2.",
    AdrClass.CLASS_7: "7",
    AdrClass.CLASS_9: "9",
}


def primary_label_fits(label: str, adr_class: AdrClass) -> bool:
    """True if ``label`` can be the primary danger label of ``adr_class``."""
    prefix = _LABEL_PREFIX.get(adr_class)
    return label.startswith(prefix) if prefix is not None else label == adr_class.value


class DangerousGoods(DomainModel):
    """Dangerous-goods data of one load unit (MA-07).

    The UN number and the class are required. Classes 1, 2 and 7 never carry a packing group;
    for the other classes it is required by most entries but not all (some class 9 entries such
    as lithium batteries have none), so it is optional here. The engine and the validator check
    the declaration against the versioned copy of ADR table A (P2.31, ADR-0059); a missing
    packing group is treated as the most severe case of the matching rows. ``labels`` are the
    danger labels (primary first, e.g. ``3``, ``6.1``); mixed-loading rules work on labels, not
    classes.

    Quantities are per load unit: net mass for solids, volume for liquids, gross mass for
    articles; ``net_explosive_mass_kg`` for class 1. ``environmentally_hazardous`` defaults to
    ``False`` because it is part of the shipper's declaration; table A has no column for it.
    """

    un_number: Annotated[str, Strict(), Field(pattern=r"^[0-9]{4}$")]
    adr_class: AdrClass
    classification_code: Annotated[str, Strict(), Field(pattern=r"^[0-9A-Z.]{1,8}$")] | None = None
    packing_group: PackingGroup | None = None
    labels: tuple[
        Annotated[
            str,
            Strict(),
            Field(pattern=DANGER_LABEL_PATTERN),
        ],
        ...,
    ] = ()
    environmentally_hazardous: Flag = False
    proper_shipping_name: Label | None = None
    physical_state: PhysicalState | None = None
    net_quantity_kg: PositiveKg | None = None
    volume_l: Annotated[float, Strict(), Field(gt=0, le=100_000, allow_inf_nan=False)] | None = None
    net_explosive_mass_kg: PositiveKg | None = None
    limited_quantity: Flag = False
    excepted_quantity: Flag = False
    tunnel_code: TunnelCode | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.adr_class in CLASSES_WITHOUT_PACKING_GROUP and self.packing_group is not None:
            raise ValueError(f"class {self.adr_class} has no packing group")
        if self.net_explosive_mass_kg is not None and self.adr_class is not AdrClass.CLASS_1:
            raise ValueError("net_explosive_mass_kg applies to class 1 only")
        if self.limited_quantity and self.excepted_quantity:
            raise ValueError("a load unit is either a limited or an excepted quantity, not both")
        if len(set(self.labels)) != len(self.labels):
            raise ValueError("danger labels must not repeat")
        if self.labels and not primary_label_fits(self.labels[0], self.adr_class):
            raise ValueError(
                f"primary label {self.labels[0]} does not belong to class {self.adr_class}"
            )
        return self


class Handling(DomainModel):
    """Handling rules from the contents (§4.3); every flag is a restriction, ``False`` none."""

    this_side_up: Flag = False
    nothing_on_top: Flag = False
    limited_load_on_top: Flag = False
    avoid_door_row: Flag = False
    lateral_blocking: Flag = False
    prefer_floor: Flag = False
    prefer_top: Flag = False
    prefer_centre: Flag = False
    shock_sensitive: Flag = False
    moisture_sensitive: Flag = False
    temperature_controlled: Flag = False
    accessible: Flag = False
    protect_corners: Flag = False

    def merged(self, other: Handling) -> Handling:
        """Both sets of restrictions; preferences that conflict keep the safer one (floor)."""
        values = {name: getattr(self, name) or getattr(other, name)
                  for name in type(self).model_fields}  # fmt: skip
        if values["prefer_floor"] and values["prefer_top"]:
            values["prefer_top"] = False  # heavy or leaking goods low beats filling on top
        return Handling.model_validate(values)


class HandlingOverrides(DomainModel):
    """Article-level changes to the category defaults (MA-02): ``None`` keeps the default.

    An override can lift a default (e.g. a robust glass item without "nothing on top") or add
    one; restrictions that follow from the article's declarations or from law still hold.
    Lifting a default (setting a flag to ``False``) needs a ``source``: who decided it and on
    what basis, shown on the plan.
    """

    this_side_up: Flag | None = None
    nothing_on_top: Flag | None = None
    limited_load_on_top: Flag | None = None
    avoid_door_row: Flag | None = None
    lateral_blocking: Flag | None = None
    prefer_floor: Flag | None = None
    prefer_top: Flag | None = None
    prefer_centre: Flag | None = None
    shock_sensitive: Flag | None = None
    moisture_sensitive: Flag | None = None
    temperature_controlled: Flag | None = None
    accessible: Flag | None = None
    protect_corners: Flag | None = None
    source: Annotated[str, Strict(), Field(min_length=1, max_length=500)] | None = None

    @model_validator(mode="after")
    def _lifting_needs_a_source(self) -> Self:
        lifted = [k for k, v in self.model_dump(exclude={"source"}).items() if v is False]
        if lifted and self.source is None:
            raise ValueError(f"setting {', '.join(lifted)} to false needs a source")
        return self


class DataSource(StrEnum):
    """Where a value comes from; estimated values are flagged on the plan (DM-01, DM-02)."""

    DECLARED = "declared"
    MEASURED = "measured"
    ESTIMATED = "estimated"


class UndersideMaterial(StrEnum):
    """Material of the item's underside; friction depends on it and the floor (EN 12195-1)."""

    WOOD = "wood"
    PLASTIC = "plastic"
    CARDBOARD = "cardboard"
    STEEL = "steel"
    SHRINK_FILM = "shrink_film"
    RUBBER = "rubber"
    OTHER = "other"


class ArticleLashingPoint(DomainModel):
    """A lashing point of the item itself (machines, §4.1), with its capacity."""

    position: Point3
    capacity_n: PositiveN


class Article(DomainModel):
    """One kind of load unit with everything the rules need (MA-01 to MA-07).

    Example:
        >>> carton = Article(
        ...     reference="C-4030",
        ...     designation="Moving box",
        ...     shape=BoxShape(size=Dimensions(length_cm=60, width_cm=40, height_cm=40)),
        ...     gross_mass_kg=12,
        ... )
        >>> carton.bounding_box().volume_cm3
        96000.0
    """

    reference: Label
    designation: Label
    shape: LoadUnitShape
    dimensions_source: DataSource = DataSource.DECLARED
    gross_mass_kg: PositiveKg
    mass_source: DataSource = DataSource.DECLARED
    mass_low_kg: PositiveKg | None = None
    photos: tuple[Annotated[str, Strict(), Field(min_length=1, max_length=500)], ...] = ()
    contents: Contents = Contents()
    packaging: Packaging = Packaging()
    orientation: OrientationRules = OrientationRules()
    stacking: Stacking = Stacking()
    underside_material: UndersideMaterial | None = None
    center_of_gravity: Point3 | None = None
    handling_points: tuple[Point3, ...] = ()
    lashing_points: tuple[ArticleLashingPoint, ...] = ()
    dangerous_goods: DangerousGoods | None = None
    handling_overrides: HandlingOverrides | None = None

    def bounding_box(self) -> Dimensions:
        """Bounding box of the load unit in its own frame (cm)."""
        return self.shape.bounding_box()

    @property
    def mass_band_kg(self) -> tuple[float, float]:
        """``(low, high)`` mass in kg; both equal ``gross_mass_kg`` unless it is estimated.

        Rules use the high value for payload, axle overload, crushing of the items below and
        securing forces, and the low value for minimum axle loads and for any allowance that
        grows with the item's own mass (ADR-0011). Axle loads take each end by the sign of its
        effect, which also covers a unit that unloads an axle (ADR-0015).
        """
        low = self.mass_low_kg if self.mass_low_kg is not None else self.gross_mass_kg
        return (low, self.gross_mass_kg)

    @model_validator(mode="after")
    def _mass_band(self) -> Self:
        if self.mass_low_kg is not None:
            if self.mass_source is not DataSource.ESTIMATED:
                raise ValueError("mass_low_kg is only given for an estimated mass")
            if self.mass_low_kg > self.gross_mass_kg:
                raise ValueError("mass_low_kg is above gross_mass_kg (the high estimate)")
        return self

    @model_validator(mode="after")
    def _inside_bounding_box(self) -> Self:
        limits = self.bounding_box().as_tuple()
        named = [("center_of_gravity", self.center_of_gravity)]
        named += [(f"handling point {i}", p) for i, p in enumerate(self.handling_points)]
        named += [(f"lashing point {i}", p.position) for i, p in enumerate(self.lashing_points)]
        for name, point in named:
            if point is None:
                continue
            if not all(0 <= v <= m for v, m in zip(point.as_tuple(), limits, strict=True)):
                raise ValueError(f"{name} {point.as_tuple()} lies outside the bounding box")
        return self
