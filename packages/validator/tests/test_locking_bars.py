"""Validator tests of the locking bars (plan step P2.94, ADR-0084).

Acceptance criteria: a bar is derived only on a vehicle with rails, behind a void towards the
doors deep enough for it, at a rail that reaches every unit it bears on at or above its centre
of gravity, with room behind it; the validator fails a plan that leaves a required bar out or
lists one that cannot be set; the force is summed over the chain in front and no capacity is
claimed.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_securing import RULES, box, plan, unit, vehicle
from tlo_domain.plan import LoadPlan, Severity, ViolationCode
from tlo_domain.rules import RuleSet
from tlo_validator.bars import check_locking_bars, listed_bar, required_locking_bars
from tlo_validator.securing import STANDARD_GRAVITY_M_S2 as G
from tlo_validator.securing import HintKind, check_securing

#: A 150 cm pallet of 100 kg, centre of gravity at 75 cm, wooden crate (no spreader board).
PALLET = box((120, 80, 150), packaging={"type": "wooden_crate"})
#: The same in cartons: the bar needs a spreader board.
CARTONS = box((120, 80, 150), packaging={"type": "double_wall_carton"})


def railed(heights: list[float] | None = None, count: int = 4, rails: bool = True
           ) -> dict[str, Any]:  # fmt: skip
    """The 600 cm box truck with rails (at ``heights``) and ``count`` bars on board."""
    equipment: dict[str, Any] = {"has_rails": rails, "locking_bar_count": count}
    if heights is not None:
        equipment["rail_heights_cm"] = heights
    return vehicle(**equipment)


def listing(p: LoadPlan, *bars: tuple[str, ...]) -> LoadPlan:
    """The plan with locking bars listed behind the given units."""
    ranks = {pl.unit_id: pl.loading_rank for pl in p.placements}
    items = [{"kind": "locking_bar", "unit_ids": sorted(b, key=lambda u: ranks[u]),
              "reason": "a void towards the doors"} for b in bars]  # fmt: skip
    items.sort(key=lambda i: (ranks[i["unit_ids"][0]], i["unit_ids"]))
    data = p.model_dump(mode="json")
    data["equipment"] = [e for e in data.get("equipment", []) if e["kind"] != "locking_bar"]
    data["equipment"] += items
    return LoadPlan.model_validate(data)


def listed_as_derived(p: LoadPlan, rules: RuleSet = RULES) -> LoadPlan:
    """The plan with exactly the validator's derived bars listed."""
    return listing(p, *(b.unit_ids for b in required_locking_bars(p, rules).bars))


def findings(p: LoadPlan, rules: RuleSet = RULES) -> list[Any]:
    """The locking-bar findings of the plan."""
    return check_locking_bars(p, rules)


def errors(p: LoadPlan, rules: RuleSet = RULES) -> list[str]:
    """The ``equipment`` error messages of the locking-bar check."""
    return [v.message for v in findings(p, rules) if v.code is ViolationCode.EQUIPMENT]


def side_by_side(article: dict[str, Any] = PALLET, x: float = 0.0) -> list[dict[str, Any]]:
    """Two units side by side at ``x`` with the rest of the body free behind them."""
    return [unit(article, x, 0), unit(article, x, 100)]


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
def test_a_row_with_a_void_behind_it_gets_one_bar_at_the_rail_in_its_band() -> None:
    p = plan(side_by_side(), railed([95.0]))
    [bar] = required_locking_bars(p, RULES).bars
    assert bar.unit_ids == ("L0/1", "L1/1")
    assert (bar.x_cm, bar.rail_cm, bar.after_rank) == (120.0, 95.0, 2)
    # Half the 30 cm fallback section above the floor, and the centre of gravity at 75 cm.
    assert bar.low_cm == pytest.approx(75.0)
    assert bar.high_cm == pytest.approx(135.0)
    assert not bar.spreader_board
    assert errors(p) == [
        "no locking bar listed behind L0/1, L1/1: a void of 480, 480 cm towards "
        "the doors on a vehicle with rails, and a bar fits (AR-06, AR-03)"
    ]
    done = listed_as_derived(p)
    assert errors(done) == []
    [required] = [v for v in findings(done) if v.code is ViolationCode.LOCKING_BAR_REQUIRED]
    assert required.severity is Severity.WARNING
    assert required.message.startswith(
        "Set a locking bar in the side-wall rails at 95 cm (the highest rail between 75 and 135 "
        "cm), against the rear faces of L0/1, L1/1 at 120 cm from the headboard, after step 2"
    )
    assert "No capacity is claimed by this plan." in required.message
    assert "held" not in required.message
    hints = {h.gap.unit_id: h.kind for h in check_securing(done, RULES).hints
             if h.gap.direction.value == "rearward"}  # fmt: skip
    assert hints == {"L0/1": HintKind.LOCKING_BAR, "L1/1": HintKind.LOCKING_BAR}


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
@pytest.mark.parametrize("equipment", [{"rails": False, "count": 0}, {"rails": False, "count": 3}])
def test_without_rails_no_bar_even_with_bars_on_board(equipment: dict[str, Any]) -> None:
    p = plan(side_by_side(), railed(**equipment))
    derived = required_locking_bars(p, RULES)
    assert derived.bars == ()
    assert derived.why_not["L0/1"] == "no rails declared"
    report = check_securing(p, RULES)
    assert {h.kind for h in report.hints if h.gap.direction.value == "rearward"} == {
        HintKind.TIMBER_BRACING
    }
    # Without rails no bar is ever possible: the void text keeps its measure, no bar reason.
    assert report.violations
    assert not any("no locking bar" in v.message for v in report.violations)


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
def test_the_void_must_exceed_the_dunnage_band_without_a_sourced_section() -> None:
    at = plan([unit(box((570, 80, 150), packaging={"type": "wooden_crate"}), 0)], railed([95.0]))
    above = plan([unit(box((569.5, 80, 150), packaging={"type": "wooden_crate"}), 0)],
                 railed([95.0]))  # fmt: skip
    assert required_locking_bars(at, RULES).bars == ()
    assert required_locking_bars(at, RULES).why_not["L0/1"] == "a 30 cm void is too small for a bar"
    assert [b.unit_ids for b in required_locking_bars(above, RULES).bars] == [("L0/1",)]


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
def test_a_sourced_section_sets_the_depth_and_the_band() -> None:
    rules = RULES.model_copy(
        update={
            "securing": RULES.securing.model_copy(
                update={
                    "locking_bar_section_cm": RULES.stowage.max_gap_cm.model_copy(
                        update={"value": 8.0}
                    )
                }
            )
        }
    )
    p = plan([unit(box((580, 80, 150), packaging={"type": "wooden_crate"}), 0)], railed([95.0]))
    [bar] = required_locking_bars(p, rules).bars
    assert bar.high_cm == pytest.approx(146.0)
    assert required_locking_bars(p, RULES).bars == ()  # 20 cm: a dunnage bag by the fallback


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
def test_a_row_below_the_lowest_rail_falls_back_to_timber_bracing() -> None:
    p = plan(side_by_side(), railed([200.0]))
    derived = required_locking_bars(p, RULES)
    assert derived.bars == ()
    assert derived.why_not["L0/1"] == "their band lies below the lowest rail"
    hints = {h.kind for h in check_securing(p, RULES).hints if h.gap.direction.value == "rearward"}
    assert hints == {HintKind.TIMBER_BRACING}


@pytest.mark.req("AR-06")
def test_a_tall_unit_takes_a_rail_at_or_above_its_centre_of_gravity() -> None:
    tall = box((120, 80, 250), packaging={"type": "wooden_crate"})
    [bar] = required_locking_bars(plan([unit(tall, 0)], railed([95.0, 180.0])), RULES).bars
    assert (bar.low_cm, bar.rail_cm) == (pytest.approx(125.0), 180.0)


@pytest.mark.req("AR-06")
def test_an_upper_tier_above_the_band_is_left_out_and_keeps_its_void() -> None:
    top = box((120, 80, 100), packaging={"type": "wooden_crate"})
    p = plan([unit(PALLET, 0), unit(top, 0, 0, 150)], railed([95.0]))
    derived = required_locking_bars(p, RULES)
    assert [b.unit_ids for b in derived.bars] == [("L0/1",)]
    assert derived.why_not["L1/1"] == "no declared rail lies in their height band"
    voids = [v.message for v in check_securing(p, RULES).violations
             if v.code is ViolationCode.VOID and "rearward of L1/1" in v.message]  # fmt: skip
    assert voids
    assert "no locking bar: no declared rail" in voids[0]


@pytest.mark.req("AR-06")
def test_a_recessed_unit_is_not_in_the_bar_and_has_no_room_for_its_own() -> None:
    short = box((100, 80, 150), packaging={"type": "wooden_crate"})
    p = plan([unit(PALLET, 0, 0), unit(short, 0, 100)], railed([95.0]))
    derived = required_locking_bars(p, RULES)
    assert [b.unit_ids for b in derived.bars] == [("L0/1",)]
    assert derived.why_not["L1/1"] == "no room for the bar: L0/1 stands where it would go"
    bad = listing(listed_as_derived(p), ("L0/1",), ("L1/1",))
    assert errors(bad) == [
        "the locking bar listed behind L1/1 cannot be used as listed: no room "
        "for the bar: L0/1 stands where it would go (AR-06, AR-03)"
    ]


@pytest.mark.req("AR-06")
def test_cartons_need_a_spreader_board() -> None:
    p = listed_as_derived(plan(side_by_side(CARTONS), railed([95.0])))
    [required] = [v for v in findings(p) if v.code is ViolationCode.LOCKING_BAR_REQUIRED]
    assert "Put a spreader board between the bar and the rear faces" in required.message


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-02")
def test_the_force_sums_the_chain_in_front_of_the_bar() -> None:
    p = plan([unit(PALLET, 0), unit(PALLET, 120), unit(PALLET, 240)], railed([95.0]))
    [bar] = required_locking_bars(p, RULES).bars
    assert bar.unit_ids == ("L2/1",)
    rearward = RULES.accelerations.rearward_g
    assert rearward is not None
    # No declared floor friction: no friction credit (DM-03).
    assert bar.force_n == pytest.approx(G * 300 * rearward.value)
    without = RULES.model_copy(update={"accelerations": RULES.accelerations.model_copy(
        update={"rearward_g": None})})  # fmt: skip
    [unsized] = required_locking_bars(p, without).bars
    assert unsized.force_n is None
    [required] = [v for v in findings(listed_as_derived(p, without), without)
                  if v.code is ViolationCode.LOCKING_BAR_REQUIRED and v.unit_ids]  # fmt: skip
    assert "cannot be sized: the rule set lacks accelerations.rearward_g (DM-03)" in (
        required.message
    )


@pytest.mark.req("AR-06")
def test_undeclared_rail_heights_give_a_conditional_bar() -> None:
    p = listed_as_derived(plan(side_by_side(), railed()))
    [required] = [v for v in findings(p) if v.code is ViolationCode.LOCKING_BAR_REQUIRED
                  and v.unit_ids]  # fmt: skip
    assert (
        "in a side-wall rail between 75 and 135 cm above the floor, if there is one (rail "
        "heights not declared, DM-03); otherwise timber bracing"
    ) in required.message


@pytest.mark.req("AR-06")
@pytest.mark.parametrize(("count", "text"), [
    (0, "no locking bars declared on board: bring at least 2, one per position"),
    (1, "the plan sets locking bars at 2 positions; the vehicle declares 1: bring at least 1 "
        "more"),
])  # fmt: skip
def test_bars_on_board_are_compared_with_the_bars_in_use(count: int, text: str) -> None:
    rows = [unit(PALLET, 0, 0), unit(PALLET, 0, 100), unit(PALLET, 240, 160)]
    p = listed_as_derived(plan(rows, railed([95.0], count=count)))
    assert len(required_locking_bars(p, RULES).bars) == 2
    short = [v.message for v in findings(p) if v.code is ViolationCode.LOCKING_BAR_REQUIRED
             and not v.unit_ids]  # fmt: skip
    assert short == [f"{text} (AR-06, AR-03, AR-07)"]


@pytest.mark.req("AR-06")
def test_without_the_section_values_no_bar_and_a_listed_one_is_refused() -> None:
    stowage = RULES.stowage.model_copy(update={"void_dunnage_bag_max_cm": None})
    rules = RULES.model_copy(update={"stowage": stowage})
    p = plan(side_by_side(), railed([95.0]))
    derived = required_locking_bars(p, rules)
    assert derived.bars == ()
    assert derived.missing is not None
    assert "locking_bar_section_cm or stowage.void_dunnage_bag_max_cm" in derived.missing
    assert errors(listing(p, ("L0/1", "L1/1")), rules) == [
        "the locking bar listed behind L0/1, L1/1 cannot be used as listed: the rule set needs "
        "securing.locking_bar_section_cm or stowage.void_dunnage_bag_max_cm (DM-03) (AR-06, "
        "AR-03)"
    ]


@pytest.mark.req("AR-06")
def test_a_bar_behind_a_unit_without_a_void_is_refused() -> None:
    p = plan([unit(PALLET, 0), unit(PALLET, 120)], railed([95.0]))
    assert listed_bar(p, RULES, ["L0/1"]) == "L0/1 has no void towards the doors above 10 cm"


# --- properties -----------------------------------------------------------------------------


@st.composite
def rows(draw: st.DrawFn) -> list[dict[str, Any]]:
    """Up to four units on the floor of the 600 x 240 body, in two lanes, without overlap."""
    found = []
    for lane in (0.0, 120.0):
        x = 0.0
        for _ in range(draw(st.integers(0, 2))):
            length = draw(st.sampled_from([80.0, 100.0, 120.0]))
            height = draw(st.sampled_from([60.0, 150.0, 240.0]))
            x += draw(st.sampled_from([0.0, 5.0, 40.0]))
            if x + length > 600:
                break
            packaging = draw(st.sampled_from(["wooden_crate", "double_wall_carton"]))
            found.append(unit(box((length, 100, height), packaging={"type": packaging}), x,
                              lane))  # fmt: skip
            x += length
    return found


HEIGHTS = st.one_of(st.none(), st.lists(st.sampled_from([40.0, 95.0, 130.0, 200.0]), min_size=1,
                                       max_size=3, unique=True).map(sorted))  # fmt: skip


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(units=rows(), heights=HEIGHTS, rails=st.booleans())
def test_the_derived_bars_are_valid_and_each_is_required(units: list[dict[str, Any]],
                                                         heights: list[float] | None,
                                                         rails: bool) -> None:  # fmt: skip
    if not units:
        return
    p = plan(units, railed(heights if rails else None, rails=rails))
    derived = required_locking_bars(p, RULES)
    if not rails:
        assert derived.bars == ()
        return
    for bar in derived.bars:
        assert bar.low_cm <= bar.high_cm + 1e-6
        if heights:
            assert bar.rail_cm in heights
        assert bar.force_n is not None
        assert bar.force_n >= 0
    done = listed_as_derived(p)
    assert errors(done) == []
    for index in range(len(derived.bars)):
        kept = [b.unit_ids for i, b in enumerate(derived.bars) if i != index]
        assert errors(listing(p, *kept)) != []


@pytest.mark.req("AR-06")
@pytest.mark.req("FL-07")
def test_a_forbidden_zone_in_the_slab_gives_no_bar_and_a_bar_listed_there_fails() -> None:
    arch = {"label": "arch", "kind": "wheel_arch", "forbidden": True,
            "region": {"origin": {"x_cm": 125, "y_cm": 0, "z_cm": 0},
                       "size": {"length_cm": 40, "width_cm": 30, "height_cm": 110}}}  # fmt: skip
    vehicle_data = {**railed([95.0]), "zones": [arch]}
    p = plan(side_by_side(), vehicle_data)
    derived = required_locking_bars(p, RULES)
    assert derived.bars == ()
    assert derived.why_not["L0/1"] == "no room for the bar: zone arch lies where it would go"
    wrong = listing(p, ("L0/1", "L1/1"))
    assert any("zone arch" in m for m in errors(wrong))


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
def test_a_unit_that_would_cost_the_row_its_rail_is_left_out_of_the_group() -> None:
    # The pallet's band is 75 to 135 cm; a 90 cm box beside it would narrow it to 75 cm, below
    # the only rail at 95 cm. The pallet keeps its bar; the box keeps its void warning.
    low_box = box((120, 80, 90), packaging={"type": "wooden_crate"})
    p = plan([unit(PALLET, 0, 0), unit(low_box, 0, 100)], railed([95.0]))
    derived = required_locking_bars(p, RULES)
    assert [(b.unit_ids, b.rail_cm) for b in derived.bars] == [(("L0/1",), 95.0)]
    assert derived.why_not["L1/1"] == "their band lies below the lowest rail"


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-07")
def test_the_required_text_rounds_the_band_inwards_and_the_force_up() -> None:
    from tlo_validator.bars import LockingBar, _required_text

    bar = LockingBar(("L0/1",), 120.0, 15.4, 94.6, None, 4124.6, False, 1)
    text = _required_text(bar)
    assert "between 16 and 94 cm" in text
    assert "must take 413 daN" in text
    narrow = LockingBar(("L0/1",), 120.0, 60.2, 60.8, None, None, False, 1)
    assert "between 60.2 and 60.8 cm" in _required_text(narrow)
    flat = LockingBar(("L0/1",), 120.0, 60.03, 60.03, None, None, False, 1)
    assert "between 60.1 and 60.1 cm" in _required_text(flat)
    # A centre of gravity taken at mid-height is said, with what to do (DM-03).
    assumed = LockingBar(("L0/1",), 120.0, 60.0, 90.0, 95.0, 100.0, False, 1, ("L0/1",))
    assert "The centre of gravity of L0/1 is not declared" in _required_text(assumed)


@pytest.mark.req("AR-06")
@pytest.mark.req("OP-01")
def test_long_unit_names_are_counted_and_every_message_fits() -> None:
    from tlo_validator.bars import LockingBar, _required_text

    ids = tuple(f"{'x' * 60}/{k}" for k in range(12))
    bar = LockingBar(ids, 120.0, 60.0, 90.0, None, 4000.0, True, 12, ids)
    text = _required_text(bar)
    assert len(text) <= 1000
    assert "12 units (see the listed bar)" in text
    # The worst case: decimals, a long force and step, board and centre sentences.
    many = tuple(f"{'y' * 70}/{k}" for k in range(99_999))
    worst = LockingBar(many, 12345.67, 60.03, 60.07, None, 9.9e12, True, 99_999, many)
    assert len(_required_text(worst)) <= 1000


@pytest.mark.req("AR-03")
@pytest.mark.req("TE-02")
def test_a_forward_void_to_a_bulkhead_never_says_the_listed_bar_covers_it() -> None:
    from test_bulkhead_voids import CUBE, Y, bplan

    # Behind the bulkhead: 30 cm forward to its back face, a deep void rearward to the doors.
    p = bplan([unit(CUBE, 200 + 6 + 30, Y)], has_rails=True, rail_heights_cm=[60.0])
    done = listed_as_derived(p)
    assert errors(done) == []
    voids = {v.message.split(" of ")[0]: v.message for v in check_securing(done, RULES).violations
             if v.code is ViolationCode.VOID}  # fmt: skip
    rearward = next(m for k, m in voids.items() if "rearward" in k)
    forward = next(m for k, m in voids.items() if "forward" in k)
    assert "as listed in the securing equipment" in rearward
    assert "as listed in the securing equipment" not in forward


@pytest.mark.req("AR-06")
@pytest.mark.req("AR-03")
def test_a_lying_cylinder_that_rolls_along_the_length_gets_chocks_not_a_bar() -> None:
    drum = {"reference": "D", "designation": "Drum", "gross_mass_kg": 200,
            "shape": {"kind": "cylinder", "diameter_cm": 60, "length_cm": 100,
                      "axis": "longitudinal"},
            "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip
    # Lying with its axis across the width: it rolls along the length.
    p = plan([unit(drum, 0, 0, 0, "-W+L+H")], railed([40.0]))
    derived = required_locking_bars(p, RULES)
    assert derived.bars == ()
    assert derived.why_not["L0/1"] == "a lying cylinder rolls: chocks"
