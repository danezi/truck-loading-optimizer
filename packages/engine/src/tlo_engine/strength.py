"""Conservative admissible load on top of a carton for the engine (EM-01, EM-02, EM-05).

The engine's own implementation (ADR-0004), deliberately never above the validator's value
(ADR-0018): it takes every reduction factor whatever the conditions (humid with the reefer
factor, overhang, cross stacking), each McKee input as the smaller of the article's value and
the wall-class default, and it lets nothing rest on a carton laid on its side. The simplified
McKee formula is ``BCT = 5.87 x ECT x sqrt(Z x t)`` (McKee, Gander and Wachuta 1963, spec
§4.2; secondary source), the same in N, N/cm and cm as in lbf, lbf/in and in.
"""

from __future__ import annotations

from math import sqrt
from typing import Final

from tlo_domain.article import Article, PackagingType, flute_thickness_range_cm
from tlo_domain.rules import PackagingFactors, SourcedValue

__all__ = ["MCKEE_CONSTANT", "admissible_n"]

#: Constant of the simplified McKee formula (dimensionless).
MCKEE_CONSTANT: Final = 5.87


def _v(value: SourcedValue | None) -> float | None:
    return value.value if value is not None else None


def _defaults(
    factors: PackagingFactors, packaging: PackagingType
) -> tuple[float | None, float | None]:
    """Wall-class ECT and board thickness; unknown packaging counts as single wall."""
    if packaging is PackagingType.DOUBLE_WALL_CARTON:
        return (_v(factors.default_ect_double_wall_n_per_cm),
                _v(factors.default_board_double_wall_cm))  # fmt: skip
    if packaging is PackagingType.TRIPLE_WALL_CARTON:
        return (_v(factors.default_ect_triple_wall_n_per_cm),
                _v(factors.default_board_triple_wall_cm))  # fmt: skip
    return (_v(factors.default_ect_single_wall_n_per_cm), _v(factors.default_board_single_wall_cm))


def admissible_n(article: Article, factors: PackagingFactors) -> float | None:
    """The static load the engine allows on top of an upright carton (N), or ``None``.

    ``None`` means the engine lets nothing rest on it: a factor or default is missing.

    Example:
        >>> # see packages/engine/tests/test_strength.py for worked examples
    """
    packaging = article.packaging
    needed = [
        _v(factors.safety_factor),
        _v(factors.k_humidity),
        _v(factors.k_humidity_reefer),
        _v(factors.k_duration),
        _v(factors.k_overhang),
        _v(factors.k_stacking),
    ]
    if any(v is None for v in needed):
        return None
    safety, humid, reefer, duration, overhang, stacking = (
        float(v) for v in needed if v is not None
    )
    if packaging.bct_n is not None:
        bct = packaging.bct_n
    else:
        default_ect, default_board = _defaults(factors, packaging.type)
        if default_ect is None or default_board is None:
            return None
        ect = min(packaging.ect_n_per_cm or default_ect, default_ect)
        thicknesses = [default_board]
        if packaging.board_thickness_cm is not None:
            thicknesses.append(packaging.board_thickness_cm)
        if packaging.flute is not None:
            thicknesses.append(flute_thickness_range_cm(packaging.flute)[0])
        size = article.bounding_box()
        perimeter = 2 * (size.length_cm + size.width_cm)
        bct = MCKEE_CONSTANT * ect * sqrt(perimeter * min(thicknesses))
    return bct * min(humid, reefer) * duration * overhang * stacking / safety
