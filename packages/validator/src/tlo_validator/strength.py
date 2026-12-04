"""Packaging strength: the admissible static load on top of a carton (EM-01, EM-02, EM-05).

The admissible static load (specification §4.2, ADR-0013) is

    F_adm = BCT x [k_lying x] k_humidity x k_duration [x k_overhang] [x k_stacking] / S

and the static load on top, multiplied once by the vertical dynamic factor f_dyn of EM-05,
must not exceed it. :func:`admissible_load` returns F_adm and f_dyn separately, so that the
load check applies f_dyn exactly once.

- **BCT** (N), in this order of priority (EM-01): the measured value; else the simplified
  McKee formula with the article's edge crush value (estimated), each other missing input
  replaced on its own (the thickness from the declared flute's lower bound before the
  wall-class default); else McKee with the wall-class defaults of the rule set (default).
  Every input taken from a default is listed in ``defaulted_inputs`` (no silent fallback).
  Unknown packaging on a box counts as single wall, the weakest corrugated class. Only items
  with :func:`~tlo_domain.data_quality.has_strength_model` are covered.
- **McKee**: ``BCT = 5.87 x ECT x sqrt(Z x t)`` (McKee, Gander and Wachuta, Paperboard
  Packaging 48(8), 1963; secondary source). The formula is dimensionally homogeneous, so 5.87
  holds in N, N/cm and cm as in lbf, lbf/in and in. Z is the perimeter of the carton's own base
  when it stands upright; it was calibrated on regular slotted boxes of usual proportions, so an
  estimate for a very large, tall or narrow box is flagged (``outside_mckee_range``).
- **Lying carton** (original height horizontal): the walls carrying the load have horizontal
  flutes. The BCT before reduction is the smaller of McKee on the placed perimeter, each input
  the smaller of the article's value and the class default, and the article's own upright BCT;
  ``k_lying`` then reduces it, so lying never gives more than standing.
- **Factors** come from the rule set and the client parameters (EM-02): k_humidity, replaced by
  the smaller reefer value in a reefer or when the temperature conditions are unknown (DM-03);
  k_duration; k_overhang when the carton overhangs its support (EM-04); k_stacking when the load
  on it is cross-stacked or concentrated; the safety factor S.

This is the validator's own implementation (ADR-0004); the engine will implement the same rule
independently in a later step, with the cross-check of ADR-0004.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from tlo_domain.article import Article, PackagingType, flute_thickness_range_cm
from tlo_domain.data_quality import has_strength_model
from tlo_domain.rules import PackagingFactors, RuleSet, SourcedValue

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
#: (secondary sources; verify): base perimeter above 400 cm, or height above twice the
#: smaller side of the base.
_MCKEE_MAX_PERIMETER_CM: Final = 400.0
_MCKEE_MAX_HEIGHT_TO_SIDE: Final = 2.0


class StrengthError(ValueError):
    """Raised when an input or a value the strength rule needs from the rule set is missing."""


class BctSource(StrEnum):
    """Where the BCT used for an admissible load comes from (EM-01)."""

    MEASURED = "measured"
    ESTIMATED = "estimated"
    DEFAULT = "default"


@dataclass(frozen=True)
class Strength:
    """The admissible static load on top of a carton, with how it was obtained.

    ``admissible_n`` is F_adm without the dynamic factor; the load check multiplies the static
    load by ``dynamic_factor`` once. ``bct_n`` is the BCT before every factor; ``factors`` lists
    every factor applied to it, in order, the safety factor (a divisor) last.
    ``defaulted_inputs`` names each McKee input taken from a default, e.g. ``"ect:default"``.
    """

    admissible_n: float
    bct_n: float
    source: BctSource
    factors: tuple[tuple[str, float], ...]
    dynamic_factor: float
    outside_mckee_range: bool
    defaulted_inputs: tuple[str, ...]


@dataclass(frozen=True)
class _Defaults:
    ect_n_per_cm: float
    board_cm: float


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


def _class_defaults(factors: PackagingFactors, packaging: PackagingType) -> _Defaults:
    """The wall-class defaults; unknown packaging counts as single wall, the weakest."""
    fields = {
        PackagingType.UNKNOWN: (factors.default_ect_single_wall_n_per_cm,
                                factors.default_board_single_wall_cm, "single"),
        PackagingType.SINGLE_WALL_CARTON: (factors.default_ect_single_wall_n_per_cm,
                                           factors.default_board_single_wall_cm, "single"),
        PackagingType.DOUBLE_WALL_CARTON: (factors.default_ect_double_wall_n_per_cm,
                                           factors.default_board_double_wall_cm, "double"),
        PackagingType.TRIPLE_WALL_CARTON: (factors.default_ect_triple_wall_n_per_cm,
                                           factors.default_board_triple_wall_cm, "triple"),
    }  # fmt: skip
    ect, board, wall = fields[packaging]
    return _Defaults(
        ect_n_per_cm=_value(ect, f"default ECT for {wall} wall"),
        board_cm=_value(board, f"default board thickness for {wall} wall"),
    )


def _outside_range(length_cm: float, width_cm: float, height_cm: float) -> bool:
    return (2 * (length_cm + width_cm) > _MCKEE_MAX_PERIMETER_CM
            or height_cm > _MCKEE_MAX_HEIGHT_TO_SIDE * min(length_cm, width_cm))  # fmt: skip


def _article_inputs(article: Article) -> tuple[float | None, float | None, str | None]:
    """The article's own ECT and thickness, and how the thickness was obtained."""
    packaging = article.packaging
    if packaging.board_thickness_cm is not None:
        return (packaging.ect_n_per_cm, packaging.board_thickness_cm, None)
    if packaging.flute is not None:
        return (packaging.ect_n_per_cm, flute_thickness_range_cm(packaging.flute)[0],
                "thickness:flute_low")  # fmt: skip
    return (packaging.ect_n_per_cm, None, None)


def _upright_bct(
    article: Article, factors: PackagingFactors
) -> tuple[float, BctSource, bool, tuple[str, ...]]:
    """BCT of the carton standing on its own base, its source, range flag and defaulted inputs."""
    size = article.bounding_box()
    if article.packaging.bct_n is not None:
        return (article.packaging.bct_n, BctSource.MEASURED, False, ())
    defaults = _class_defaults(factors, article.packaging.type)
    ect, thickness, thickness_note = _article_inputs(article)
    notes: list[str] = []
    source = BctSource.ESTIMATED if ect is not None else BctSource.DEFAULT
    if ect is None:
        ect = defaults.ect_n_per_cm
        notes.append("ect:default")
    if thickness is None:
        thickness = defaults.board_cm
        notes.append("thickness:default")
    elif thickness_note is not None:
        notes.append(thickness_note)
    bct = mckee_bct_n(ect, 2 * (size.length_cm + size.width_cm), thickness)
    stretched = _outside_range(size.length_cm, size.width_cm, size.height_cm)
    return (bct, source, stretched, tuple(notes))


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
    """The admissible static load on top of a carton, in N (EM-01, EM-02, EM-04, EM-05).

    Args:
        article: The item.
        rules: The combined rule set with the packaging factors and the dynamic factor.
        placed_base_cm: Length and width of the item's base as placed (cm, both positive);
            used when lying.
        upright: Whether the item stands on its original base (its height vertical).
        humid: True in a reefer or when the temperature conditions are unknown.
        overhang: Whether the item overhangs its support (EM-04).
        misaligned: Whether the load on it is cross-stacked or concentrated (not on its walls).

    Returns:
        The admissible static load, or ``None`` when no strength model covers the item
        (:func:`~tlo_domain.data_quality.has_strength_model` is false): its limits come from
        the stacking declarations and their conservative default (MA-05, DM-03).

    Raises:
        StrengthError: If ``placed_base_cm`` is not positive and finite, or if the rule set
            lacks a factor or a default the computation needs.
    """
    if not has_strength_model(article):
        return None
    if not all(math.isfinite(side) and side > 0 for side in placed_base_cm):
        raise StrengthError(f"placed base {placed_base_cm} cm must be positive and finite")
    factors_set = rules.packaging
    bct, source, stretched, notes = _upright_bct(article, factors_set)
    factors: list[tuple[str, float]] = []
    if not upright:
        # Horizontal flutes: McKee on the placed perimeter, never with an input stronger than
        # the article's own or the class default, and never above the upright BCT (ADR-0013).
        defaults = _class_defaults(factors_set, article.packaging.type)
        ect, thickness, _ = _article_inputs(article)
        ect = min(ect, defaults.ect_n_per_cm) if ect is not None else defaults.ect_n_per_cm
        board = defaults.board_cm if thickness is None else min(thickness, defaults.board_cm)
        length, width = placed_base_cm
        lying = mckee_bct_n(ect, 2 * (length + width), board)
        bct = min(lying, bct)
        size = article.bounding_box()
        placed_height = size.length_cm * size.width_cm * size.height_cm / (length * width)
        stretched = _outside_range(length, width, placed_height)
        source = BctSource.DEFAULT
        factors.append(("k_lying", _value(factors_set.k_lying, "k_lying")))
    k_humidity = _value(factors_set.k_humidity, "k_humidity")
    if humid:
        k_humidity = min(k_humidity, _value(factors_set.k_humidity_reefer, "k_humidity_reefer"))
    factors.append(("k_humidity", k_humidity))
    factors.append(("k_duration", _value(factors_set.k_duration, "k_duration")))
    if overhang:
        factors.append(("k_overhang", _value(factors_set.k_overhang, "k_overhang")))
    if misaligned:
        factors.append(("k_stacking", _value(factors_set.k_stacking, "k_stacking")))
    safety = _value(factors_set.safety_factor, "safety_factor")
    dynamic = _value(rules.accelerations.vertical_dynamic_factor, "vertical_dynamic_factor")
    admissible = bct * math.prod(value for _, value in factors) / safety
    factors.append(("safety_factor", safety))
    return Strength(admissible_n=admissible, bct_n=bct, source=source, factors=tuple(factors),
                    dynamic_factor=dynamic, outside_mckee_range=stretched,
                    defaulted_inputs=notes)  # fmt: skip
