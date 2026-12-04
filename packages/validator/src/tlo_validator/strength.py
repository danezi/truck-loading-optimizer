"""Packaging strength: the admissible static load on top of a carton (EM-01, EM-02, EM-05).

The admissible static load (specification §4.2, ADR-0013) is

    F_adm = BCT x k_humidity x k_duration [x k_overhang] [x k_stacking] / S

and the static load on top, multiplied once by the vertical dynamic factor f_dyn of EM-05,
must not exceed it. :func:`admissible_load` returns F_adm and f_dyn separately, so that the
load check applies f_dyn exactly once.

- **BCT** (N), in this order of priority (EM-01): the measured value; else the simplified
  McKee formula with the article's board data, each missing input replaced on its own (the
  thickness from the declared flute's lower bound before the wall-class default, the edge crush
  value from the wall-class default); else McKee with the wall-class defaults of the rule set.
  Unknown packaging on a box counts as single wall, the weakest corrugated class. Only items
  with :func:`~tlo_domain.data_quality.has_strength_model` are covered.
- **McKee**: ``BCT = 5.87 x ECT x sqrt(Z x t)`` (McKee, Gander and Wachuta, Paperboard
  Packaging 48(8), 1963; secondary source). The formula is dimensionally homogeneous, so 5.87
  holds in N, N/cm and cm as in lbf, lbf/in and in. Z is the perimeter of the carton's own base
  when it stands upright; it was calibrated on regular slotted boxes of usual proportions, so an
  estimate for a very large or tall box is flagged (``outside_mckee_range``).
- **Lying carton** (original height horizontal): the walls carrying the load have horizontal
  flutes. BCT = k_lying x the smaller of the class-default estimate on the placed perimeter and
  the article's own upright BCT, so lying never gives more than standing.
- **Factors** come from the rule set and the client parameters (EM-02): k_humidity, replaced by
  the smaller reefer value in a reefer or when the temperature conditions are unknown (DM-03);
  k_duration; k_overhang when the carton overhangs its support (EM-04); k_stacking when the load
  on it is cross-stacked or concentrated; the safety factor S.

This is the validator's own implementation (ADR-0004); the engine implements the same rule
independently.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from tlo_domain.article import Article, PackagingType, flute_thickness_range_cm
from tlo_domain.data_quality import has_strength_model
from tlo_domain.rules import RuleSet, SourcedValue

__all__ = [
    "MCKEE_CONSTANT",
    "BctSource",
    "Strength",
    "StrengthError",
    "admissible_load",
    "mckee_bct_n",
]

#: Constant of the simplified McKee formula (dimensionless).
MCKEE_CONSTANT: Final = 5.87

#: Beyond these proportions the simplified McKee formula is outside its calibration
#: (secondary sources; verify): base perimeter above 400 cm, or height above twice a side.
_MCKEE_MAX_PERIMETER_CM: Final = 400.0

_WALL_CLASS: Final = {
    PackagingType.UNKNOWN: "single",
    PackagingType.SINGLE_WALL_CARTON: "single",
    PackagingType.DOUBLE_WALL_CARTON: "double",
    PackagingType.TRIPLE_WALL_CARTON: "triple",
}


class StrengthError(ValueError):
    """Raised when a value the strength rule needs is missing from the rule set."""


class BctSource(StrEnum):
    """Where the BCT used for an admissible load comes from (EM-01)."""

    MEASURED = "measured"
    ESTIMATED = "estimated"
    DEFAULT = "default"


@dataclass(frozen=True)
class Strength:
    """The admissible static load on top of a carton, with how it was obtained.

    ``admissible_n`` is F_adm without the dynamic factor; the load check multiplies the static
    load by ``dynamic_factor`` once. ``factors`` lists the factors applied to the BCT.
    """

    admissible_n: float
    bct_n: float
    source: BctSource
    factors: tuple[tuple[str, float], ...]
    dynamic_factor: float
    outside_mckee_range: bool


def mckee_bct_n(ect_n_per_cm: float, perimeter_cm: float, thickness_cm: float) -> float:
    """Box compression strength estimated with the simplified McKee formula (EM-01).

    Args:
        ect_n_per_cm: Edge crush value of the board in N/cm.
        perimeter_cm: Perimeter of the carton's base in cm.
        thickness_cm: Board thickness in cm.

    Returns:
        The estimated BCT in N.

    Example:
        >>> round(mckee_bct_n(56.04, 111.76, 0.4064))  # 32 lb/in, 12 x 10 in, C flute
        2217
    """
    return MCKEE_CONSTANT * ect_n_per_cm * math.sqrt(perimeter_cm * thickness_cm)


def _value(field: SourcedValue | None, name: str) -> float:
    if field is None:
        raise StrengthError(f"the rule set has no {name}; the packaging strength cannot be checked")
    return field.value


def _upright_bct(article: Article, rules: RuleSet, wall: str) -> tuple[float, BctSource, bool]:
    """BCT of the carton standing on its own base, its source and whether McKee is stretched."""
    packaging = article.packaging
    size = article.bounding_box()
    perimeter = 2 * (size.length_cm + size.width_cm)
    stretched = perimeter > _MCKEE_MAX_PERIMETER_CM or size.height_cm > 2 * max(
        size.length_cm, size.width_cm
    )
    if packaging.bct_n is not None:
        return (packaging.bct_n, BctSource.MEASURED, False)
    defaults = rules.packaging
    ect = packaging.ect_n_per_cm
    thickness = packaging.board_thickness_cm
    if thickness is None and packaging.flute is not None:
        thickness = flute_thickness_range_cm(packaging.flute)[0]
    source = (
        BctSource.ESTIMATED if (ect is not None or thickness is not None) else BctSource.DEFAULT
    )
    if ect is None:
        ect = _value(getattr(defaults, f"default_ect_{wall}_wall_n_per_cm"),
                     f"default ECT for {wall} wall")  # fmt: skip
    if thickness is None:
        thickness = _value(getattr(defaults, f"default_board_{wall}_wall_cm"),
                           f"default board thickness for {wall} wall")  # fmt: skip
    return (mckee_bct_n(ect, perimeter, thickness), source, stretched)


def admissible_load(
    article: Article,
    rules: RuleSet,
    *,
    placed_base_cm: tuple[float, float],
    upright: bool,
    humid: bool,
    overhang: bool,
    misaligned: bool,
) -> Strength | None:
    """The admissible static load on top of a carton, in N (EM-01, EM-02, EM-04).

    Args:
        article: The item.
        rules: The combined rule set with the packaging factors and the dynamic factor.
        placed_base_cm: Length and width of the item's base as placed (cm); used when lying.
        upright: Whether the item stands on its original base (its height vertical).
        humid: True in a reefer or when the temperature conditions are unknown.
        overhang: Whether the item overhangs its support (EM-04).
        misaligned: Whether the load on it is cross-stacked or concentrated (not on its walls).

    Returns:
        The admissible static load, or ``None`` when no strength model covers the item
        (:func:`~tlo_domain.data_quality.has_strength_model` is false): its limits come from
        the stacking declarations and their conservative default (MA-05, DM-03).

    Raises:
        StrengthError: If the rule set lacks a factor or a default the computation needs.
    """
    if not has_strength_model(article):
        return None
    wall = _WALL_CLASS[article.packaging.type]
    bct, source, stretched = _upright_bct(article, rules, wall)
    factors_set = rules.packaging
    if not upright:
        perimeter = 2 * (placed_base_cm[0] + placed_base_cm[1])
        ect = _value(getattr(factors_set, f"default_ect_{wall}_wall_n_per_cm"),
                     f"default ECT for {wall} wall")  # fmt: skip
        thickness = _value(getattr(factors_set, f"default_board_{wall}_wall_cm"),
                           f"default board thickness for {wall} wall")  # fmt: skip
        lying_default = mckee_bct_n(ect, perimeter, thickness)
        bct = _value(factors_set.k_lying, "k_lying") * min(lying_default, bct)
        source = BctSource.DEFAULT
    k_humidity = _value(factors_set.k_humidity, "k_humidity")
    if humid:
        k_humidity = min(k_humidity, _value(factors_set.k_humidity_reefer, "k_humidity_reefer"))
    factors: list[tuple[str, float]] = [
        ("k_humidity", k_humidity),
        ("k_duration", _value(factors_set.k_duration, "k_duration")),
    ]
    if overhang:
        factors.append(("k_overhang", _value(factors_set.k_overhang, "k_overhang")))
    if misaligned:
        factors.append(("k_stacking", _value(factors_set.k_stacking, "k_stacking")))
    safety = _value(factors_set.safety_factor, "safety_factor")
    dynamic = _value(rules.accelerations.vertical_dynamic_factor, "vertical_dynamic_factor")
    admissible = bct * math.prod(value for _, value in factors) / safety
    factors.append(("safety_factor", safety))
    return Strength(admissible_n=admissible, bct_n=bct, source=source, factors=tuple(factors),
                    dynamic_factor=dynamic, outside_mckee_range=stretched)  # fmt: skip
