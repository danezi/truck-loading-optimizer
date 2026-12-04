"""Tests for tlo_domain.compatibility (plan step P1.08).

Acceptance criteria: every category of spec 4.3 has defaults, and article-level overrides take
precedence; the matrix is symmetric where the rule is symmetric.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError
from tlo_domain import compatibility as c
from tlo_domain.article import Article, ContentCategory

DATA = c.load_default_compatibility()
TAGS = list(c.Tag)
TRAITS = ("emits_odour", "odour_sensitive", "soiling")


def article(categories: list[str] | None = None, **fields: Any) -> Article:
    data: dict[str, Any] = {
        "reference": "A",
        "designation": "Item",
        "gross_mass_kg": 10,
        "shape": {"kind": "box", "size": {"length_cm": 40, "width_cm": 30, "height_cm": 30}},
        "contents": {"categories": categories or [], "fragility": "low"},
    }
    for key, value in fields.items():
        if key in (*TRAITS, "fragility", "temperature_min_c", "temperature_max_c"):
            data["contents"][key] = value
        else:
            data[key] = value
    return Article.model_validate(data)


def handle(item: Article) -> Any:
    return c.effective_handling(item, DATA).handling


def on(handling: Any) -> set[str]:
    return {name for name, value in handling.model_dump().items() if value}


# --- MA-02: category defaults ----------------------------------------------------------------


@pytest.mark.req("MA-02")
def test_every_category_has_defaults_with_a_source() -> None:
    assert {d.category for d in DATA.defaults} == set(ContentCategory)
    for defaults in DATA.defaults:
        assert defaults.source.startswith(("Specification 4.3", "Treated like food"))


def test_every_category_is_a_tag() -> None:
    assert {x.value for x in ContentCategory} <= {t.value for t in c.Tag}


@pytest.mark.req("MA-02")
@pytest.mark.parametrize(
    ("category", "expected"),
    [
        ("glass", {"this_side_up", "nothing_on_top", "limited_load_on_top", "avoid_door_row",
                   "lateral_blocking"}),
        ("liquid", {"this_side_up", "prefer_floor"}),
        ("electronics", {"shock_sensitive", "moisture_sensitive", "prefer_centre"}),
        ("heavy_metal", {"prefer_floor", "prefer_centre", "limited_load_on_top"}),
        ("textile", {"prefer_top"}),
        ("general", set()),
    ],
)  # fmt: skip
def test_defaults_follow_the_specification(category: str, expected: set[str]) -> None:
    assert on(DATA.defaults_of(ContentCategory(category))) == expected


@pytest.mark.req("MA-02")
def test_several_categories_combine_their_restrictions() -> None:
    wine = handle(article(["glass", "liquid", "food"]))
    assert {"this_side_up", "nothing_on_top", "prefer_floor", "temperature_controlled"} <= on(wine)
    mixed = handle(article(["textile", "heavy_metal"]))
    assert (mixed.prefer_floor, mixed.prefer_top) == (True, False)


@pytest.mark.req("MA-02")
def test_article_overrides_take_precedence() -> None:
    robust_glass = article(
        ["glass"],
        handling_overrides={
            "nothing_on_top": False,
            "protect_corners": True,
            "source": "shipper test report 12",
        },
    )
    handling = handle(robust_glass)
    assert not handling.nothing_on_top  # lifted by the article
    assert handling.limited_load_on_top  # glass falls back to a very limited load
    assert handling.protect_corners  # added by the article
    assert handling.this_side_up  # untouched default stays


@pytest.mark.req("MA-02")
def test_lifting_a_default_needs_a_source() -> None:
    with pytest.raises(ValidationError, match="setting nothing_on_top to false needs a source"):
        article(["glass"], handling_overrides={"nothing_on_top": False})
    assert article(["glass"], handling_overrides={"protect_corners": True})  # adding needs none


@pytest.mark.req("MA-02", "MA-04", "MA-05", "TE-01", "AD-04", "DM-03")
def test_declared_and_legal_restrictions_cannot_be_lifted() -> None:
    lift_all = {"this_side_up": False, "nothing_on_top": False, "temperature_controlled": False,
                "accessible": False, "limited_load_on_top": False, "source": "client"}  # fmt: skip
    item = article(["textile"], orientation={"this_side_up": True}, stacking={"max_levels": 1},
                   temperature_max_c=25, fragility=None,
                   dangerous_goods={"un_number": "1203", "adr_class": "3", "packing_group": "II",
                                    "physical_state": "liquid"},
                   handling_overrides=lift_all)  # fmt: skip
    handling = handle(item)
    assert {"this_side_up", "nothing_on_top", "temperature_controlled", "accessible",
            "limited_load_on_top"} <= on(handling)  # fmt: skip


@pytest.mark.req("MA-02")
def test_preferring_the_floor_always_beats_the_top() -> None:
    liquid = article(["liquid"], handling_overrides={"prefer_top": True})
    handling = handle(liquid)
    assert (handling.prefer_floor, handling.prefer_top) == (True, False)


@pytest.mark.req("MA-02", "DM-03")
def test_an_article_without_category_gets_general_defaults_and_unknown_contents() -> None:
    item = article()
    assert on(handle(item)) == set()
    assert c.tags_of(item) == (c.Tag.UNKNOWN_CONTENTS,)


@pytest.mark.req("MA-02")
@given(
    categories=st.lists(st.sampled_from(list(ContentCategory)), max_size=4, unique=True),
    extra=st.sampled_from(list(ContentCategory)),
)
def test_adding_a_category_never_clears_a_restriction(
    categories: list[ContentCategory], extra: ContentCategory
) -> None:
    before = on(handle(article([x.value for x in categories])))
    after = on(handle(article(sorted({x.value for x in [*categories, extra]}))))
    assert before - {"prefer_top"} <= after  # only the top preference may give way to the floor


# --- Tags ----------------------------------------------------------------------------------


@pytest.mark.req("CO-02", "AD-04")
@pytest.mark.parametrize(
    "fields",
    [
        {"shape": {"kind": "ibc", "size": {"length_cm": 120, "width_cm": 100, "height_cm": 116}}},
        {"packaging": {"type": "drum"}},
        {"dangerous_goods": {"un_number": "1203", "adr_class": "3", "packing_group": "II",
                             "physical_state": "liquid"}},
    ],
)  # fmt: skip
def test_liquids_are_recognised_whatever_their_category(fields: dict[str, Any]) -> None:
    item = article(**fields)
    assert c.Tag.LIQUID in c.tags_of(item)
    assert DATA.article_never_above(item, article(["electronics"]))
    assert DATA.article_never_above(item, article(["food"]))


@pytest.mark.req("AD-04")
def test_dangerous_goods_are_tagged_and_never_under_heavy_loads() -> None:
    battery = article(dangerous_goods={"un_number": "3480", "adr_class": "9"})
    assert c.Tag.DANGEROUS_GOODS in c.tags_of(battery)
    assert DATA.article_never_above(article(["heavy_metal"]), battery)


# --- CO-01, CO-02: compatibility -----------------------------------------------------------


@pytest.mark.req("CO-01")
@given(a=st.sampled_from(TAGS), b=st.sampled_from(TAGS))
def test_relations_and_never_next_to_are_symmetric(a: c.Tag, b: c.Tag) -> None:
    assert DATA.relation(a, b) == DATA.relation(b, a)
    assert DATA.never_next_to(a, b) == DATA.never_next_to(b, a)


@st.composite
def articles(draw: st.DrawFn) -> Article:
    categories = draw(st.lists(st.sampled_from(list(ContentCategory)), max_size=3, unique=True))
    traits = {t: draw(st.booleans()) for t in TRAITS}
    return article([x.value for x in categories], **traits)


@pytest.mark.req("CO-01", "CO-02")
@given(first=articles(), second=articles())
def test_article_checks_are_symmetric_and_mirror_above_and_below(
    first: Article, second: Article
) -> None:
    forward, backward = DATA.between(first, second), DATA.between(second, first)
    assert (forward.relation, forward.min_distance_cm, forward.partition_allowed) == (
        backward.relation,
        backward.min_distance_cm,
        backward.partition_allowed,
    )
    assert (forward.never_above, forward.never_below) == (backward.never_below,
                                                          backward.never_above)  # fmt: skip
    relations = [DATA.relation(x, y)[0] for x in c.tags_of(first) for y in c.tags_of(second)]
    ranks = [c.Relation.FORBIDDEN, c.Relation.SEPARATED, c.Relation.ALLOWED]
    assert forward.relation == min(relations, key=ranks.index)


@pytest.mark.req("CO-01")
@given(base=articles(), extra=st.sampled_from(list(ContentCategory)), other=articles())
def test_adding_a_category_never_makes_a_pair_more_lenient(
    base: Article, extra: ContentCategory, other: Article
) -> None:
    ranks = [c.Relation.FORBIDDEN, c.Relation.SEPARATED, c.Relation.ALLOWED]
    categories = sorted({*base.contents.categories, extra})
    bigger = base.model_copy(update={"contents": base.contents.model_copy(
        update={"categories": tuple(categories)})})  # fmt: skip
    before, after = DATA.between(base, other), DATA.between(bigger, other)
    if c.Tag.UNKNOWN_CONTENTS in c.tags_of(base):
        return  # declaring a category replaces the unknown-contents precaution
    assert ranks.index(after.relation) <= ranks.index(before.relation)
    assert after.never_above >= before.never_above


@pytest.mark.req("CO-01", "OP-06")
def test_food_is_separated_and_the_rule_is_explained() -> None:
    food = article(["food"])
    check = DATA.between(food, article(["chemical"]))
    assert (check.relation, check.min_distance_cm, check.partition_allowed) == (
        c.Relation.SEPARATED,
        80,
        True,
    )
    assert check.rules
    assert all(r.source for r in check.rules)
    odour = DATA.between(food, article(["general"], emits_odour=True))
    assert (odour.relation, odour.min_distance_cm) == (c.Relation.SEPARATED, 50)
    assert DATA.between(food, article(["textile"])).relation is c.Relation.ALLOWED


@pytest.mark.req("CO-01", "DM-03")
def test_undeclared_contents_are_kept_apart_like_food() -> None:
    unknown, chemical = article(), article(["chemical"])
    check = DATA.between(unknown, chemical)
    assert (check.relation, check.min_distance_cm) == (c.Relation.SEPARATED, 80)
    assert DATA.article_never_above(article(["heavy_metal"]), unknown)


@pytest.mark.req("CO-01")
def test_partition_is_allowed_only_if_every_separated_pair_allows_it() -> None:
    base = json.loads(DATA.model_dump_json())
    base["pairs"] = [
        {"a": "food", "b": "chemical", "relation": "separated", "min_distance_cm": 80,
         "source": "test"},
        {"a": "food", "b": "odorous", "relation": "separated", "min_distance_cm": 120,
         "partition_allowed": False, "source": "test"},
    ]  # fmt: skip
    data = c.parse_compatibility(json.dumps(base))
    check = data.between(article(["food"]), article(["chemical"], emits_odour=True))
    assert (check.min_distance_cm, check.partition_allowed) == (120, False)


@pytest.mark.req("CO-02")
def test_never_above_is_directional() -> None:
    liquid, laptop = article(["liquid"]), article(["electronics"])
    assert DATA.article_never_above(liquid, laptop)
    assert not DATA.article_never_above(laptop, liquid)
    chemical = article(["chemical"])
    assert DATA.article_never_above(chemical, liquid)
    assert DATA.article_never_above(liquid, chemical)  # never_below encodes the reverse
    assert DATA.article_never_above(article(["heavy_metal"]), liquid)


@pytest.mark.req("CO-02")
def test_never_next_to_is_refused_until_its_threshold_is_defined() -> None:
    base = json.loads(DATA.model_dump_json())
    base["pairs"] = [{"a": "chemical", "b": "food", "never_next_to": True, "source": "test"}]
    with pytest.raises(c.CompatibilityError, match="needs its distance threshold"):
        c.parse_compatibility(json.dumps(base))


@pytest.mark.req("CO-02")
def test_a_same_tag_rule_blocks_both_directions() -> None:
    base = json.loads(DATA.model_dump_json())
    base["pairs"] = [{"a": "liquid", "b": "liquid", "never_above": True, "source": "test"}]
    data = c.parse_compatibility(json.dumps(base))
    check = data.between(article(["liquid"]), article(["liquid", "food"]))
    assert (check.never_above, check.never_below) == (True, True)


def test_an_article_with_every_tag_works() -> None:
    everything = article([x.value for x in ContentCategory], **dict.fromkeys(TRAITS, True))
    check = DATA.between(everything, everything)
    assert check.relation is c.Relation.SEPARATED
    assert handle(everything).this_side_up


# --- Data validation -----------------------------------------------------------------------


def _base() -> dict[str, Any]:
    raw = json.loads(DATA.model_dump_json())
    raw["pairs"] = []
    return raw


@pytest.mark.req("CO-01", "MA-02")
@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"defaults": []}, "every category needs defaults"),
        ({"pairs": [{"a": "food", "b": "chemical", "relation": "separated", "source": "x"}]},
         "needs min_distance_cm"),
        ({"pairs": [{"a": "food", "b": "chemical", "relation": "separated", "min_distance_cm": 0,
                     "source": "x"}]}, "greater than 0"),
        ({"pairs": [{"a": "food", "b": "chemical", "relation": "allowed", "min_distance_cm": 10,
                     "source": "x"}]}, "needs min_distance_cm, and only it"),
        ({"pairs": [{"a": "food", "b": "chemical", "source": "x"}]}, "says nothing"),
        ({"pairs": [{"a": "food", "b": "chemical", "never_above": True, "source": "x"},
                    {"a": "chemical", "b": "food", "never_above": True, "source": "x"}]},
         "given twice"),
        ({"pairs": [{"a": "food", "b": "plutonium", "never_above": True, "source": "x"}]}, "b"),
    ],
)  # fmt: skip
def test_invalid_compatibility_data_are_rejected(change: dict[str, Any], message: str) -> None:
    with pytest.raises(c.CompatibilityError, match=message):
        c.parse_compatibility(json.dumps({**_base(), **change}))


def test_every_shipped_rule_cites_a_source() -> None:
    assert len(DATA.pairs) >= 40
    for rule in DATA.pairs:
        assert len(rule.source) >= 20


@pytest.mark.req("OP-05")
def test_shipped_data_round_trip() -> None:
    assert c.parse_compatibility(DATA.model_dump_json()) == DATA
    assert c.load_default_compatibility() == DATA


@pytest.mark.req("MA-02", "CO-02")
@pytest.mark.parametrize(
    "fields",
    [
        {"shape": {"kind": "ibc", "size": {"length_cm": 120, "width_cm": 100, "height_cm": 116}}},
        {"packaging": {"type": "drum"}},
    ],
)  # fmt: skip
def test_derived_liquids_get_the_liquid_handling(fields: dict[str, Any]) -> None:
    handling = handle(article(["general"], **fields))
    assert (handling.this_side_up, handling.prefer_floor) == (True, True)


@pytest.mark.req("DM-03")
def test_high_fragility_agrees_with_the_stacking_default() -> None:
    from tlo_domain.data_quality import conservative_stacking

    fragile = article(["general"], fragility="high")
    assert handle(fragile).nothing_on_top
    assert conservative_stacking(fragile).nothing_on_top


@pytest.mark.req("MA-02")
def test_lifted_defaults_are_reported_with_their_source() -> None:
    robust_glass = article(
        ["glass"], handling_overrides={"nothing_on_top": False, "source": "shipper test report 12"}
    )
    result = c.effective_handling(robust_glass, DATA)
    assert (result.lifted, result.source) == (("nothing_on_top",), "shipper test report 12")
    plain = c.effective_handling(article(["glass"]), DATA)
    assert (plain.lifted, plain.source) == ((), None)


FLAGS = [name for name in c.Handling.model_fields if name not in ("prefer_floor", "prefer_top")]


@pytest.mark.req("MA-02", "MA-04", "MA-05", "TE-01", "AD-04", "DM-03")
@given(
    categories=st.lists(st.sampled_from(list(ContentCategory)), max_size=3, unique=True),
    lift=st.sets(st.sampled_from(FLAGS)),
    this_side_up=st.booleans(),
    levels=st.sampled_from([None, 1, 3]),
    temperature=st.booleans(),
    fragility=st.sampled_from([None, "none", "low", "medium", "high"]),
    liquid_goods=st.booleans(),
)
def test_declared_and_legal_restrictions_survive_any_override(
    categories: list[ContentCategory],
    lift: set[str],
    this_side_up: bool,
    levels: int | None,
    temperature: bool,
    fragility: str | None,
    liquid_goods: bool,
) -> None:
    overrides = {**dict.fromkeys(sorted(lift), False), "source": "client"} if lift else None
    fields: dict[str, Any] = {"orientation": {"this_side_up": this_side_up},
                              "stacking": {"max_levels": levels}, "fragility": fragility,
                              "handling_overrides": overrides}  # fmt: skip
    if temperature:
        fields["temperature_max_c"] = 25
    if liquid_goods:
        fields["dangerous_goods"] = {"un_number": "1203", "adr_class": "3", "packing_group": "II",
                                     "physical_state": "liquid"}  # fmt: skip
    handling = handle(article(sorted(x.value for x in categories), **fields))
    assert not (handling.prefer_floor and handling.prefer_top)
    assert handling.this_side_up >= (this_side_up or liquid_goods)
    assert handling.nothing_on_top >= (levels == 1 or fragility == "high")
    assert handling.temperature_controlled >= temperature
    assert handling.limited_load_on_top >= (fragility in (None, "high"))
    assert handling.accessible >= liquid_goods


@pytest.mark.req("CO-01")
def test_separator_units_apply_only_to_a_separated_relation() -> None:
    with pytest.raises(ValueError, match="separator units"):
        c.PairRule.model_validate({"a": "liquid", "b": "food", "never_above": True,
                                   "separator_units_allowed": True, "source": "s"})  # fmt: skip


@pytest.mark.req("CO-01")
def test_a_wall_of_units_counts_only_if_every_separated_rule_allows_it() -> None:
    data = c.load_default_compatibility()
    food = article(contents={"categories": ["food"]})
    chemical = article(contents={"categories": ["chemical"]})
    smelly = article(contents={"categories": ["chemical"], "emits_odour": True})
    assert data.between(chemical, food).separator_units_allowed
    assert not data.between(smelly, food).separator_units_allowed


@pytest.mark.req("AD-02")
def test_dangerous_goods_without_categories_are_not_unknown_contents() -> None:
    goods = article(dangerous_goods={"un_number": "1203", "adr_class": "3"})
    assert c.Tag.UNKNOWN_CONTENTS not in c.tags_of(goods)
    assert c.Tag.UNKNOWN_CONTENTS in c.tags_of(article())
