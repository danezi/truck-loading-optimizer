"""Tests for tlo_validator.strength (plan step P1.11, ADR-0013).

Acceptance criteria: data priority measured > estimated > default is respected; the McKee
estimate matches reference values within 1 %; the admissible load decreases monotonically with
the humidity factor (property test).
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tlo_domain.article import Article
from tlo_domain.data_quality import conservative_stacking, has_strength_model
from tlo_domain.rules import SourcedValue, load_default_rule_sets, with_overrides
from tlo_validator.strength import BctSource, StrengthError, admissible_load, mckee_bct_n

RULES = load_default_rule_sets()["TLO-DEFAULTS"]
LBF_N = 4.4482216152605
IN_CM = 2.54
BASE = (30.48, 25.4)
PERIMETER = 2 * sum(BASE)


def carton(shape: dict[str, Any] | None = None, **packaging: Any) -> Article:
    return Article.model_validate({
        "reference": "C", "designation": "Carton", "gross_mass_kg": 10,
        "shape": shape or {"kind": "box", "size": {"length_cm": BASE[0], "width_cm": BASE[1],
                                                   "height_cm": 30}},
        "packaging": packaging or {"type": "unknown"},
    })  # fmt: skip


def load(article: Article, rules: Any = RULES, **options: Any) -> Any:
    settings = {"placed_base_cm": BASE, "upright": True, "humid": False, "overhang": False,
                "misaligned": False, **options}  # fmt: skip
    return admissible_load(article, rules, **settings)


# --- McKee ---------------------------------------------------------------------------------


@pytest.mark.req("EM-01")
def test_mckee_matches_a_quoted_example_within_one_percent() -> None:
    # Consistency with a worked example as commonly quoted (secondary source): 32 lb/in ECT,
    # 12 x 10 in base, 0.16 in board give 498.4 lbf, about 2217 N. Validation against measured
    # reference boxes is deferred to the verification of the sources (risk R1).
    bct_n = mckee_bct_n(32 * LBF_N / IN_CM, 44 * IN_CM, 0.16 * IN_CM)
    assert bct_n / LBF_N == pytest.approx(498.4, rel=0.01)


@pytest.mark.req("EM-01")
@given(
    ect=st.floats(min_value=1, max_value=500),
    perimeter=st.floats(min_value=10, max_value=1000),
    thickness=st.floats(min_value=0.05, max_value=2),
    k=st.floats(min_value=0.1, max_value=10),
)
def test_mckee_is_unit_invariant_and_scales(
    ect: float, perimeter: float, thickness: float, k: float
) -> None:
    metric = mckee_bct_n(ect, perimeter, thickness)
    imperial = 5.87 * (ect * IN_CM / LBF_N) * ((perimeter / IN_CM) * (thickness / IN_CM)) ** 0.5
    assert metric == pytest.approx(imperial * LBF_N, rel=1e-9)
    assert mckee_bct_n(k * ect, perimeter, thickness) == pytest.approx(k * metric, rel=1e-9)
    assert mckee_bct_n(ect, 4 * perimeter, thickness) == pytest.approx(2 * metric, rel=1e-9)


# --- EM-01: data priority ------------------------------------------------------------------


@pytest.mark.req("EM-01")
def test_data_priority_measured_then_estimated_then_default() -> None:
    measured = load(carton(type="double_wall_carton", bct_n=500, ect_n_per_cm=70,
                           board_thickness_cm=0.7))  # fmt: skip
    assert (measured.source, measured.bct_n) == (BctSource.MEASURED, 500)  # never raised
    estimated = load(carton(type="double_wall_carton", ect_n_per_cm=70, board_thickness_cm=0.7))
    assert estimated.source is BctSource.ESTIMATED
    assert estimated.bct_n == pytest.approx(mckee_bct_n(70, PERIMETER, 0.7))
    default = load(carton(type="double_wall_carton"))
    assert default.source is BctSource.DEFAULT
    assert default.bct_n == pytest.approx(mckee_bct_n(70, PERIMETER, 0.45))


@pytest.mark.req("EM-01", "DM-03")
def test_missing_inputs_are_replaced_one_by_one() -> None:
    weak_ect = load(carton(type="single_wall_carton", ect_n_per_cm=25))
    assert weak_ect.bct_n == pytest.approx(mckee_bct_n(25, PERIMETER, 0.15))  # not 30 N/cm
    e_flute = load(carton(type="single_wall_carton", flute="E", ect_n_per_cm=25))
    assert e_flute.bct_n == pytest.approx(mckee_bct_n(25, PERIMETER, 0.10))  # E lower bound
    assert e_flute.source is BctSource.ESTIMATED
    assert e_flute.defaulted_inputs == ("thickness:flute_low",)


@pytest.mark.req("EM-01")
def test_estimated_needs_a_known_edge_crush_value() -> None:
    flute_only = load(carton(type="single_wall_carton", flute="B"))
    assert flute_only.source is BctSource.DEFAULT
    assert flute_only.defaulted_inputs == ("ect:default", "thickness:flute_low")
    thickness_only = load(carton(type="single_wall_carton", board_thickness_cm=0.3))
    assert thickness_only.source is BctSource.DEFAULT
    assert thickness_only.defaulted_inputs == ("ect:default",)
    assert load(carton(type="single_wall_carton")).defaulted_inputs == (
        "ect:default", "thickness:default")  # fmt: skip


@pytest.mark.req("EM-01")
def test_upright_uses_the_cartons_own_perimeter() -> None:
    article = carton(type="single_wall_carton", ect_n_per_cm=50, board_thickness_cm=0.3)
    assert load(article).bct_n == load(article, placed_base_cm=(1000, 1000)).bct_n


@pytest.mark.req("EM-01")
def test_unknown_packaging_counts_as_the_weakest_carton() -> None:
    unknown, single = load(carton()), load(carton(type="single_wall_carton"))
    double, triple = (
        load(carton(type="double_wall_carton")),
        load(carton(type="triple_wall_carton")),
    )
    assert unknown.bct_n == single.bct_n < double.bct_n < triple.bct_n


@pytest.mark.req("EM-01", "DM-03")
@given(bct=st.floats(min_value=1, max_value=50_000), side=st.floats(min_value=10, max_value=200))
def test_a_lying_carton_never_carries_more_than_standing(bct: float, side: float) -> None:
    article = carton(type="single_wall_carton", bct_n=bct)
    upright = load(article)
    lying = load(article, upright=False, placed_base_cm=(30.48, side))
    assert lying.admissible_n <= upright.admissible_n
    assert lying.source is BctSource.DEFAULT
    assert ("k_lying", 0.5) in lying.factors


@pytest.mark.req("EM-01", "DM-03")
def test_a_lying_carton_keeps_the_articles_weaker_data() -> None:
    # 60 x 40 x 20 cm, ECT 25 N/cm declared, laid on its 60 x 20 face: the placed perimeter
    # (160 cm) is smaller than the base perimeter, so the article's ECT must be used there.
    shape = {"kind": "box", "size": {"length_cm": 60, "width_cm": 40, "height_cm": 20}}
    article = carton(shape, type="single_wall_carton", ect_n_per_cm=25)
    lying = load(article, upright=False, placed_base_cm=(60, 20))
    assert lying.bct_n == pytest.approx(mckee_bct_n(25, 160, 0.15))


@pytest.mark.req("EM-01")
def test_the_range_flag_follows_the_placed_pose() -> None:
    shape = {"kind": "box", "size": {"length_cm": 60, "width_cm": 40, "height_cm": 15}}
    article = carton(shape, type="single_wall_carton", bct_n=900)
    assert not load(article, placed_base_cm=(60, 40)).outside_mckee_range
    # Lying on its 60 x 15 face, the height as placed (40 cm) exceeds twice the 15 cm side.
    assert load(article, upright=False, placed_base_cm=(60, 15)).outside_mckee_range


@pytest.mark.req("EM-01")
@pytest.mark.parametrize("base", [(0.0, 10.0), (-1.0, 10.0), (float("nan"), 10.0)])
def test_an_invalid_placed_base_is_an_error(base: tuple[float, float]) -> None:
    with pytest.raises(StrengthError, match="placed base"):
        load(carton(type="single_wall_carton"), placed_base_cm=base)


@pytest.mark.req("EM-01")
def test_mckee_outside_its_range_is_flagged() -> None:
    big = carton({"kind": "box", "size": {"length_cm": 150, "width_cm": 100, "height_cm": 50}})
    tall = carton({"kind": "box", "size": {"length_cm": 30, "width_cm": 20, "height_cm": 70}})
    assert load(big).outside_mckee_range
    assert load(tall).outside_mckee_range
    assert not load(carton()).outside_mckee_range
    narrow = carton({"kind": "box", "size": {"length_cm": 30, "width_cm": 10, "height_cm": 50}})
    assert load(narrow).outside_mckee_range  # height above twice the smaller side
    assert not load(carton(type="single_wall_carton", bct_n=900)).outside_mckee_range


# --- One definition of "has a strength model" ------------------------------------------------

SHAPES = [
    {"kind": "box", "size": {"length_cm": 60, "width_cm": 40, "height_cm": 40}},
    {"kind": "pallet", "pallet_type": "eur", "size": {"length_cm": 120, "width_cm": 80,
                                                      "height_cm": 100}},
    {"kind": "bag", "size": {"length_cm": 60, "width_cm": 40, "height_cm": 20}},
    {"kind": "cylinder", "diameter_cm": 50, "length_cm": 80, "axis": "vertical"},
]  # fmt: skip
PACKAGING = ["unknown", "none", "single_wall_carton", "double_wall_carton", "wooden_crate", "drum"]


@pytest.mark.req("EM-01", "DM-03")
@given(shape=st.sampled_from(SHAPES), packaging=st.sampled_from(PACKAGING))
def test_every_item_is_bounded_by_strength_or_by_the_stacking_default(
    shape: dict[str, Any], packaging: str
) -> None:
    article = Article.model_validate({
        "reference": "A", "designation": "A", "gross_mass_kg": 50, "shape": shape,
        "packaging": {"type": packaging}, "contents": {"fragility": "low"},
    })  # fmt: skip
    strength = load(article, placed_base_cm=(60, 40))
    assert (strength is not None) == has_strength_model(article)
    if strength is None:
        limits = conservative_stacking(article)
        assert limits.nothing_on_top or limits.max_levels is not None


# --- EM-02, EM-05: factors -----------------------------------------------------------------


@pytest.mark.req("EM-02", "EM-04", "EM-05")
def test_admissible_load_formula() -> None:
    result = load(carton(type="single_wall_carton", bct_n=2000), overhang=True, misaligned=True)
    # 2000 x 0.8 x 0.6 x 0.6 x 0.4 / 2.0; the dynamic factor is returned for the load side.
    assert result.admissible_n == pytest.approx(2000 * 0.8 * 0.6 * 0.6 * 0.4 / 2.0)
    assert [name for name, _ in result.factors] == ["k_humidity", "k_duration", "k_overhang",
                                                    "k_stacking", "safety_factor"]  # fmt: skip
    assert result.dynamic_factor == 1.3


@pytest.mark.req("EM-05")
def test_a_stricter_dynamic_factor_reaches_the_load_side() -> None:
    article = carton(type="single_wall_carton", bct_n=2000)
    rules = with_overrides(
        RULES, {"accelerations.vertical_dynamic_factor": SourcedValue(value=1.5, source="c")}
    )
    strict, base = load(article, rules), load(article)
    assert strict.dynamic_factor == 1.5
    assert strict.admissible_n == base.admissible_n  # f_dyn multiplies the load, not F_adm


@pytest.mark.req("EM-02")
def test_humid_conditions_use_the_reefer_factor() -> None:
    article = carton(bct_n=2000, type="single_wall_carton")
    assert load(article, humid=True).admissible_n == pytest.approx(
        load(article).admissible_n * 0.45 / 0.8
    )


@pytest.mark.req("EM-02")
@given(
    low=st.floats(min_value=0.05, max_value=1),
    high=st.floats(min_value=0.05, max_value=1),
    humid=st.booleans(),
)
def test_admissible_load_decreases_with_the_humidity_factor(
    low: float, high: float, humid: bool
) -> None:
    low, high = sorted((low, high))
    article = carton(type="single_wall_carton", bct_n=3000)

    def with_humidity(k: float) -> float:
        rules = with_overrides(RULES, {"packaging.k_humidity": SourcedValue(value=k, source="t")})
        return float(load(article, rules, humid=humid).admissible_n)

    assert with_humidity(low) <= with_humidity(high)


@pytest.mark.req("EM-02", "EM-04")
@given(humid=st.booleans(), overhang=st.booleans(), misaligned=st.booleans())
def test_every_penalty_only_lowers_the_load(humid: bool, overhang: bool, misaligned: bool) -> None:
    article = carton(type="single_wall_carton", bct_n=3000)
    base = load(article).admissible_n
    assert load(article, humid=humid, overhang=overhang, misaligned=misaligned).admissible_n <= base


@pytest.mark.req("EM-02")
def test_client_parameters_change_the_result() -> None:
    article = carton(type="single_wall_carton", bct_n=3000)
    strict = with_overrides(RULES, {"packaging.safety_factor": SourcedValue(value=4, source="c")})
    assert load(article, strict).admissible_n == pytest.approx(load(article).admissible_n / 2)


@pytest.mark.req("EM-01", "EM-02")
def test_a_missing_factor_is_an_error() -> None:
    bare = RULES.model_copy(update={"packaging": type(RULES.packaging)()})
    with pytest.raises(StrengthError, match="k_humidity"):
        load(carton(type="single_wall_carton", bct_n=2000), bare)
    with pytest.raises(StrengthError, match="default ECT"):
        load(carton(), bare)
    no_lying = RULES.model_copy(
        update={"packaging": RULES.packaging.model_copy(update={"k_lying": None})}
    )
    with pytest.raises(StrengthError, match="k_lying"):
        load(carton(type="single_wall_carton", bct_n=2000), no_lying, upright=False)
