"""Tests for tlo_domain.article (plan step P1.03).

Acceptance criteria: each shape type yields a bounding box and admissible orientations (tests
per shape); an offset centre of gravity outside the bounding box is rejected; ADR data requires
UN number, class and packing group when present (the packing group when the class has one).
"""

from __future__ import annotations

import types
import typing
from typing import Any

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st
from pydantic import BaseModel, TypeAdapter, ValidationError
from tlo_domain import article as a
from tlo_domain.geometry import Dimensions
from tlo_domain.orientation import Orientation, rotate

Ori = Orientation
ALL = frozenset(Ori)
UPRIGHT = frozenset({Ori.LWH, Ori.WLH})
LENGTH_HORIZONTAL = frozenset({Ori.LWH, Ori.WLH, Ori.LHW, Ori.HLW})
SHAPES: TypeAdapter[Any] = TypeAdapter(a.LoadUnitShape)


def size(length: float, width: float, height: float) -> dict[str, float]:
    return {"length_cm": length, "width_cm": width, "height_cm": height}


def article_data(**overrides: Any) -> dict[str, Any]:
    """A valid carton of glassware as plain data."""
    data: dict[str, Any] = {
        "reference": "C-4030",
        "designation": "Glassware",
        "shape": {"kind": "box", "size": size(60, 40, 40)},
        "gross_mass_kg": 12,
        "contents": {"categories": ["glass", "food"], "fragility": "high"},
        "packaging": {"type": "double_wall_carton", "flute": "BC", "ect_n_per_cm": 70,
                      "board_thickness_cm": 0.7},
        "orientation": {"this_side_up": True},
        "stacking": {"max_levels": 3, "max_load_on_top_kg": 40},
        "underside_material": "cardboard",
    }  # fmt: skip
    data.update(overrides)
    return data


# --- Shapes: bounding box and admissible orientations -------------------------------------


def cylinder(axis: str, d: float = 120, length: float = 150) -> dict[str, Any]:
    return {"kind": "cylinder", "diameter_cm": d, "length_cm": length, "axis": axis}


SHAPE_CASES = [
        ({"kind": "box", "size": size(60, 40, 30)}, (60, 40, 30), ALL),
        ({"kind": "pallet", "pallet_type": "eur", "size": size(120, 80, 150)}, (120, 80, 150),
         UPRIGHT),
        (cylinder("vertical", 58, 88), (58, 58, 88), UPRIGHT),
        (cylinder("longitudinal"), (150, 120, 120), frozenset({Ori.LWH, Ori.LHW})),
        (cylinder("transverse"), (150, 120, 120), frozenset({Ori.WLH, Ori.HLW})),
        (cylinder("horizontal"), (150, 120, 120), LENGTH_HORIZONTAL),
        (cylinder("any"), (150, 120, 120), ALL),
        ({"kind": "long_goods", "size": size(600, 20, 10)}, (600, 20, 10), LENGTH_HORIZONTAL),
        ({"kind": "bag", "size": size(100, 100, 120), "big_bag": True}, (100, 100, 120), UPRIGHT),
        ({"kind": "ibc", "size": size(120, 100, 116), "volume_l": 1000, "fill_ratio": 0.5},
         (120, 100, 116), UPRIGHT),
        ({"kind": "machine", "size": size(200, 120, 160)}, (200, 120, 160), UPRIGHT),
        ({"kind": "roll_cage", "size": size(80, 72, 180), "has_brakes": True}, (80, 72, 180),
         UPRIGHT),
]  # fmt: skip


@pytest.mark.req("MA-01", "MA-04")
@pytest.mark.parametrize(("shape", "box", "orientations"), SHAPE_CASES)
def test_each_shape_yields_a_bounding_box_and_orientations(
    shape: dict[str, Any], box: tuple[float, float, float], orientations: frozenset[Ori]
) -> None:
    parsed = SHAPES.validate_python(shape)
    assert parsed.bounding_box().as_tuple() == box
    assert parsed.admissible_orientations() == orientations


@pytest.mark.req("MA-01")
def test_every_shape_kind_is_tested() -> None:
    union = typing.get_args(a.LoadUnitShape)[0]
    kinds = {t.model_fields["kind"].default for t in typing.get_args(union)}
    assert kinds == {case[0]["kind"] for case in SHAPE_CASES}


@pytest.mark.req("MA-04")
@given(
    diameter=st.floats(min_value=1, max_value=300),
    length=st.floats(min_value=1, max_value=1300),
    axis=st.sampled_from(list(a.CylinderAxis)),
)
def test_a_cylinder_axis_keeps_its_direction(
    diameter: float, length: float, axis: a.CylinderAxis
) -> None:
    assume(abs(length - diameter) > 1e-6)  # a cylinder as long as wide has no visible axis
    shape = a.CylinderShape(diameter_cm=diameter, length_cm=length, axis=axis)
    box = shape.bounding_box()
    assert box.volume_cm3 == pytest.approx(diameter * diameter * length)
    for orientation in shape.admissible_orientations():
        placed = rotate(box, orientation).as_tuple()
        along_x, along_y, along_z = (side == length for side in placed)
        expected = {
            a.CylinderAxis.VERTICAL: along_z,
            a.CylinderAxis.LONGITUDINAL: along_x,
            a.CylinderAxis.TRANSVERSE: along_y,
            a.CylinderAxis.HORIZONTAL: not along_z,
            a.CylinderAxis.ANY: True,
        }[axis]
        assert expected


@pytest.mark.req("MA-04")
def test_long_goods_never_stand_on_their_end() -> None:
    goods = a.LongGoodsShape(size=Dimensions(length_cm=600, width_cm=20, height_cm=10))
    heights = {rotate(goods.bounding_box(), o).height_cm for o in goods.admissible_orientations()}
    assert 600 not in heights
    with pytest.raises(ValidationError, match="longest side"):
        a.LongGoodsShape(size=Dimensions(length_cm=20, width_cm=600, height_cm=10))
    with pytest.raises(ValidationError, match="strictly"):  # a square panel has no clear length
        a.LongGoodsShape(size=Dimensions(length_cm=200, width_cm=200, height_cm=2))


@pytest.mark.req("MA-04")
@given(
    length=st.floats(min_value=10, max_value=1300),
    width_share=st.floats(min_value=0.01, max_value=0.99),
    height_share=st.floats(min_value=0.01, max_value=0.99),
)
def test_long_goods_length_is_never_vertical(
    length: float, width_share: float, height_share: float
) -> None:
    goods = a.LongGoodsShape(
        size=Dimensions(length_cm=length, width_cm=length * width_share,
                        height_cm=length * height_share)
    )  # fmt: skip
    for orientation in goods.admissible_orientations():
        assert rotate(goods.bounding_box(), orientation).height_cm != length


@pytest.mark.req("MA-01")
@pytest.mark.parametrize(
    ("pallet", "message"),
    [
        ({"pallet_type": "eur", "size": size(120, 80, 100)}, None),
        ({"pallet_type": "eur", "size": size(130, 90, 100)}, None),  # overhang
        ({"pallet_type": "eur", "size": size(119, 80, 100)}, "smaller than its pallet base"),
        ({"pallet_type": "industrial", "size": size(120, 99, 100)}, "smaller than"),
        ({"pallet_type": "eur", "size": size(120, 80, 100), "base_length_cm": 80,
          "base_width_cm": 120}, "base is 120 x 80"),
        ({"pallet_type": "eur", "size": size(120, 80, 100), "base_length_cm": 120},
         "both base sides"),
        ({"pallet_type": "custom", "size": size(110, 110, 100)}, "needs base_length_cm"),
        ({"pallet_type": "custom", "size": size(110, 110, 100), "base_length_cm": 80,
          "base_width_cm": 100}, "longer base side"),
        ({"pallet_type": "custom", "size": size(110, 110, 100), "base_length_cm": 110,
          "base_width_cm": 110, "base_height_cm": 15}, None),
        ({"pallet_type": "eur", "size": size(120, 80, 14), "base_height_cm": 14.4},
         "below the total height"),
    ],
)  # fmt: skip
def test_pallet_base(pallet: dict[str, Any], message: str | None) -> None:
    data = {"kind": "pallet", **pallet}
    if message is None:
        assert SHAPES.validate_python(data).bounding_box() == Dimensions(**pallet["size"])
    else:
        with pytest.raises(ValidationError, match=message):
            SHAPES.validate_python(data)


@pytest.mark.req("MA-01")
def test_pallet_base_size() -> None:
    eur = a.PalletShape(pallet_type=a.PalletType.EUR, size=Dimensions(length_cm=130,
                        width_cm=90, height_cm=100), fork_entry=a.ForkEntry.FOUR_WAY)  # fmt: skip
    assert eur.base_cm == (120, 80)
    custom = a.PalletShape(pallet_type=a.PalletType.CUSTOM, base_length_cm=110,
                           base_width_cm=110, size=Dimensions(length_cm=110, width_cm=110,
                                                              height_cm=100))  # fmt: skip
    assert custom.base_cm == (110, 110)


@pytest.mark.req("MA-01")
def test_unknown_shape_kind_is_rejected() -> None:
    with pytest.raises(ValidationError):
        SHAPES.validate_python({"kind": "sphere", "size": size(1, 1, 1)})


@pytest.mark.req("MA-01")
def test_ibc_volume_is_bounded_by_the_adr_definition() -> None:
    with pytest.raises(ValidationError):
        SHAPES.validate_python({"kind": "ibc", "size": size(120, 100, 116), "volume_l": 3001})


# --- Article -------------------------------------------------------------------------------


@pytest.mark.req("MA-01", "MA-02", "MA-03", "MA-04", "MA-05")
def test_valid_article_round_trips() -> None:
    article = a.Article.model_validate(article_data())
    assert article.bounding_box().as_tuple() == (60, 40, 40)
    text = article.model_dump_json()
    assert a.Article.model_validate_json(text) == article
    assert a.Article.model_validate_json(text).model_dump_json() == text


@pytest.mark.req("MA-01")
def test_estimated_values_are_flagged() -> None:
    article = a.Article.model_validate(
        article_data(mass_source="estimated", dimensions_source="measured")
    )
    assert article.mass_source is a.DataSource.ESTIMATED
    assert article.dimensions_source is a.DataSource.MEASURED


@pytest.mark.req("MA-02", "MA-03", "MA-05")
def test_undeclared_data_are_unknown_never_optimistic() -> None:
    minimal = a.Article(
        reference="X",
        designation="Unknown box",
        shape=a.BoxShape(size=Dimensions(length_cm=50, width_cm=40, height_cm=30)),
        gross_mass_kg=10,
    )
    assert minimal.contents.categories == ()
    assert minimal.contents.fragility is None
    assert minimal.contents.moisture_sensitive is None
    assert minimal.packaging.type is a.PackagingType.UNKNOWN
    assert minimal.stacking.may_rest_on_others is None
    assert minimal.stacking.nothing_on_top is None
    assert minimal.stacking.max_load_on_top_kg is None
    assert minimal.underside_material is None


# --- MA-06: centre of gravity, handling and lashing points --------------------------------

coords = st.floats(min_value=-50, max_value=250)


@pytest.mark.req("MA-06")
@given(x=coords, y=coords, z=coords)
def test_centre_of_gravity_must_lie_inside_the_bounding_box(x: float, y: float, z: float) -> None:
    data = article_data(
        shape={"kind": "machine", "size": size(200, 120, 160)},
        center_of_gravity={"x_cm": x, "y_cm": y, "z_cm": z},
    )
    inside = 0 <= x <= 200 and 0 <= y <= 120 and 0 <= z <= 160
    if inside:
        assert a.Article.model_validate(data).center_of_gravity is not None
    else:
        with pytest.raises(ValidationError, match=r"center_of_gravity .* outside the bounding box"):
            a.Article.model_validate(data)


@pytest.mark.req("MA-06")
def test_centre_of_gravity_uses_the_shape_bounding_box() -> None:
    lying = cylinder("horizontal", 100, 300)
    cog = {"x_cm": 250, "y_cm": 50, "z_cm": 50}
    assert a.Article.model_validate(article_data(shape=lying, center_of_gravity=cog))
    with pytest.raises(ValidationError, match="outside the bounding box"):
        a.Article.model_validate(
            article_data(shape=cylinder("vertical", 100, 300), center_of_gravity=cog)
        )


@pytest.mark.req("MA-06")
@pytest.mark.parametrize(
    ("field", "points", "message"),
    [
        ("handling_points", [{"x_cm": 0, "y_cm": 0, "z_cm": 0}, {"x_cm": 61, "y_cm": 0,
                                                                  "z_cm": 0}], "handling point 1"),
        ("lashing_points", [{"position": {"x_cm": 0, "y_cm": 0, "z_cm": 41},
                             "capacity_n": 10000}], "lashing point 0"),
    ],
)  # fmt: skip
def test_item_points_must_lie_inside_the_bounding_box(
    field: str, points: list[dict[str, Any]], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        a.Article.model_validate(article_data(**{field: points}))


# --- MA-07: dangerous goods ----------------------------------------------------------------


@pytest.mark.req("MA-07")
@pytest.mark.parametrize(
    "dangerous",
    [
        {"un_number": "1203", "adr_class": "3", "packing_group": "II", "tunnel_code": "D/E",
         "labels": ["3"], "physical_state": "liquid", "volume_l": 20},
        {"un_number": "1950", "adr_class": "2", "limited_quantity": True, "labels": ["2.1"]},
        {"un_number": "2915", "adr_class": "7", "labels": ["7A"]},
        {"un_number": "3480", "adr_class": "9", "labels": ["9A"]},  # lithium batteries: no PG
        {"un_number": "3291", "adr_class": "6.2", "packing_group": "II"},  # clinical waste
        {"un_number": "0336", "adr_class": "1", "classification_code": "1.4G",
         "net_explosive_mass_kg": 5, "tunnel_code": "E"},
        {"un_number": "1830", "adr_class": "8", "packing_group": "II", "net_quantity_kg": 200,
         "proper_shipping_name": "SULPHURIC ACID", "tunnel_code": "B1000C"},
        {"un_number": "1263", "adr_class": "3", "packing_group": "III", "tunnel_code": "-",
         "excepted_quantity": True},
        {"un_number": "0081", "adr_class": "1", "classification_code": "1.1D", "labels": ["1"],
         "tunnel_code": "B1000C"},
        {"un_number": "0012", "adr_class": "1", "labels": ["1.4"], "tunnel_code": "C5000D"},
        {"un_number": "1789", "adr_class": "8", "packing_group": "II", "labels": ["8", "6.1"]},
    ],
)  # fmt: skip
def test_valid_dangerous_goods(dangerous: dict[str, Any]) -> None:
    article = a.Article.model_validate(article_data(dangerous_goods=dangerous))
    assert article.dangerous_goods is not None


@pytest.mark.req("MA-07")
@pytest.mark.parametrize(
    ("dangerous", "message"),
    [
        ({"adr_class": "3", "packing_group": "II"}, "un_number"),
        ({"un_number": "1203", "packing_group": "II"}, "adr_class"),
        ({"un_number": "1950", "adr_class": "2", "packing_group": "III"}, "has no packing group"),
        ({"un_number": "0336", "adr_class": "1", "packing_group": "II"}, "has no packing group"),
        ({"un_number": "2915", "adr_class": "7", "packing_group": "I"}, "has no packing group"),
        ({"un_number": "UN1203", "adr_class": "3"}, "pattern"),
        ({"un_number": "348", "adr_class": "9"}, "pattern"),
        ({"un_number": 1203, "adr_class": "3"}, "string"),
        ({"un_number": "1203", "adr_class": "10"}, "adr_class"),
        ({"un_number": "1203", "adr_class": "3", "packing_group": "IV"}, "packing_group"),
        ({"un_number": "1203", "adr_class": "3", "tunnel_code": "A"}, "tunnel_code"),
        ({"un_number": "1203", "adr_class": "3", "labels": ["11"]}, "pattern"),
        ({"un_number": "\u0661\u0662\u0660\u0663", "adr_class": "3"}, "pattern"),
        ({"un_number": "0081", "adr_class": "1", "labels": ["1.1"]}, "pattern"),
        ({"un_number": "2915", "adr_class": "7", "labels": ["7"]}, "pattern"),
        ({"un_number": "1203", "adr_class": "3", "labels": ["8"]}, "does not belong"),
        ({"un_number": "1950", "adr_class": "2", "labels": ["3"]}, "does not belong"),
        ({"un_number": "1203", "adr_class": "3", "labels": ["3", "3"]}, "must not repeat"),
        ({"un_number": "1203", "adr_class": "3", "net_explosive_mass_kg": 1}, "class 1 only"),
        ({"un_number": "1203", "adr_class": "3", "limited_quantity": True,
          "excepted_quantity": True}, "not both"),
    ],
)  # fmt: skip
def test_incomplete_or_wrong_dangerous_goods_are_rejected(
    dangerous: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        a.Article.model_validate(article_data(dangerous_goods=dangerous))


# --- MA-02 to MA-05: contents, packaging, orientation, stacking ----------------------------


@pytest.mark.req("MA-02")
@pytest.mark.parametrize(
    ("contents", "message"),
    [
        ({"temperature_min_c": 8, "temperature_max_c": 2}, "above"),
        ({"categories": ["plutonium"]}, "categories"),
        ({"categories": ["food", "food"]}, "must not repeat"),
    ],
)
def test_inconsistent_contents_are_rejected(contents: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        a.Contents.model_validate(contents)


@pytest.mark.req("MA-02")
@pytest.mark.parametrize(
    "contents",
    [{"temperature_max_c": 25}, {"temperature_min_c": 0}, {"temperature_min_c": 4,
                                                           "temperature_max_c": 4}],
)  # fmt: skip
def test_one_sided_temperature_ranges_are_accepted(contents: dict[str, Any]) -> None:
    assert a.Contents.model_validate(contents)


@pytest.mark.req("MA-03")
@pytest.mark.parametrize(
    ("packaging", "message"),
    [
        ({"type": "wooden_crate", "ect_n_per_cm": 70}, "cartons only"),
        ({"type": "unknown", "flute": "C"}, "cartons only"),
        ({"type": "single_wall_carton", "ect_n_per_cm": 7000}, "less than or equal to 500"),
        ({"type": "single_wall_carton", "board_thickness_cm": 4}, "less than or equal to 2"),
        ({"type": "single_wall_carton", "flute": "E", "board_thickness_cm": 1.5}, "implausible"),
        ({"type": "single_wall_carton", "flute": "BC"}, "does not match"),
        ({"type": "double_wall_carton", "flute": "C"}, "does not match"),
        ({"type": "triple_wall_carton", "flute": "BC"}, "does not match"),
        ({"type": "single_wall_carton", "board_thickness_cm": 1.5}, "implausible for a single"),
        ({"type": "double_wall_carton", "board_thickness_cm": 0.15}, "implausible for a double"),
    ],
)
def test_implausible_packaging_is_rejected(packaging: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        a.Packaging.model_validate(packaging)


@pytest.mark.req("MA-03")
def test_measured_bct_on_any_packaging() -> None:
    assert a.Packaging(type=a.PackagingType.WOODEN_CRATE, bct_n=50000).bct_n == 50000
    assert a.Packaging(type=a.PackagingType.DOUBLE_WALL_CARTON, board_thickness_cm=0.7)
    carton = a.Packaging(type=a.PackagingType.SINGLE_WALL_CARTON, flute=a.FluteType.C,
                         board_thickness_cm=0.4, ect_n_per_cm=60)  # fmt: skip
    assert carton.flute is a.FluteType.C


@pytest.mark.req("MA-04")
@pytest.mark.parametrize(
    ("rules", "message"),
    [
        ({"allowed": []}, "must not be empty"),
        ({"allowed": ["LWH", "LWH"]}, "must not repeat"),
        ({"this_side_up": True, "allowed": ["HWL"]}, "contradicts"),
    ],
)
def test_inconsistent_orientation_rules_are_rejected(rules: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        a.OrientationRules.model_validate(rules)


@pytest.mark.req("MA-04")
def test_orientation_rules_are_data_for_the_rules() -> None:
    rules = a.OrientationRules.model_validate({"allowed": ["WLH", "LWH"], "this_side_up": True})
    assert rules.allowed == (Ori.WLH, Ori.LWH)  # order preserved
    assert a.OrientationRules() == a.OrientationRules(this_side_up=False, allowed=None)


@pytest.mark.req("MA-05")
@pytest.mark.parametrize(
    ("stacking", "message"),
    [
        ({"nothing_on_top": True, "max_load_on_top_kg": 5}, "max_load_on_top_kg"),
        ({"nothing_on_top": True, "max_levels": 2}, "max_levels"),
        ({"max_levels": 0}, "greater than or equal to 1"),
        ({"max_levels": 1, "max_load_on_top_kg": 10}, "max_levels 1"),
    ],
)
def test_inconsistent_stacking_is_rejected(stacking: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        a.Stacking.model_validate(stacking)


@pytest.mark.req("MA-05")
def test_non_stackable_sets_both_restrictions() -> None:
    stacking = a.Stacking(may_rest_on_others=False, nothing_on_top=True, max_load_on_top_kg=0,
                          max_levels=1)  # fmt: skip
    assert (stacking.may_rest_on_others, stacking.nothing_on_top) == (False, True)


@pytest.mark.req("MA-01")
def test_photos_are_references() -> None:
    article = a.Article.model_validate(article_data(photos=["photos/c-4030.jpg"]))
    assert article.photos == ("photos/c-4030.jpg",)
    with pytest.raises(ValidationError):
        a.Article.model_validate(article_data(photos=[""]))


# --- Units in every field name --------------------------------------------------------------


def _numeric(annotation: Any) -> bool:
    origin = typing.get_origin(annotation)
    if origin in (typing.Union, types.UnionType):
        return any(_numeric(x) for x in typing.get_args(annotation))
    if origin is typing.Annotated:
        return _numeric(typing.get_args(annotation)[0])
    return annotation in (int, float)


@pytest.mark.req("MA-01")
def test_every_numeric_article_field_names_its_unit() -> None:
    models: list[type[BaseModel]] = [
        a.Article, a.Contents, a.Packaging, a.OrientationRules, a.Stacking, a.DangerousGoods,
        a.ArticleLashingPoint, a.BoxShape, a.PalletShape, a.CylinderShape, a.LongGoodsShape,
        a.BagShape, a.IbcShape, a.MachineShape, a.RollCageShape,
    ]  # fmt: skip
    suffixes = ("_cm", "_kg", "_n", "_c", "_l", "_n_per_cm")
    dimensionless = {"max_levels", "min_supports", "fill_ratio"}
    offenders = [
        f"{m.__name__}.{name}"
        for m in models
        for name, field in m.model_fields.items()
        if _numeric(field.annotation) and not name.endswith(suffixes) and name not in dimensionless
    ]
    assert offenders == []


@pytest.mark.req("OP-05")
@pytest.mark.parametrize("container", [set, frozenset, iter])
@pytest.mark.parametrize(
    "build",
    [
        lambda c: article_data(contents={"categories": c(["glass"])}),
        lambda c: article_data(orientation={"allowed": c(["LWH"])}),
        lambda c: article_data(dangerous_goods={"un_number": "1203", "adr_class": "3",
                                                "labels": c(["3"])}),
        lambda c: article_data(handling_points=c([a.Point3(x_cm=0, y_cm=0, z_cm=0)])),
    ],
)  # fmt: skip
def test_unordered_input_is_rejected_in_nested_article_fields(build: Any, container: Any) -> None:
    with pytest.raises(ValidationError, match="use a list"):
        a.Article.model_validate(build(container))


@pytest.mark.req("OP-05")
def test_unordered_input_is_rejected_inside_the_shape_union() -> None:
    with pytest.raises(ValidationError, match="use a list"):
        SHAPES.validate_python({"kind": "long_goods", "size": size(600, 20, 10),
                                "max_overhang_cm": 5, "extra": {1, 2}})  # fmt: skip
