"""Tests for tlo_engine.rental (plan step P1.24; LO-02, LO-04, LO-05, CA-02; ADR-0025).

Acceptance criteria: the recommended vehicle is the smallest feasible one of the catalogue
(property test); a plan needing more than 3.5 t GVW raises the licence B warning.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from engine_scenarios import ADR, COMPAT, RULES, TRUCK, VAN, box, errors, load_list
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from tlo_domain.catalog import LicenceCategory
from tlo_domain.vehicle import Vehicle
from tlo_engine import build_plan
from tlo_engine.rental import (
    Candidate,
    DoorStatus,
    check_doors,
    covers,
    recommend_vehicle,
    required_licence,
)

CRATE = {"type": "wooden_crate"}
B = frozenset({LicenceCategory.B})


def van(length: float, name: str, gross: float = 3500, payload: float = 1200) -> Vehicle:
    data: dict[str, Any] = copy.deepcopy(VAN)
    data["name"] = name
    data["interior"]["length_cm"] = length
    data["weights"] = {"gross_vehicle_weight_kg": gross, "tare_kg": gross - payload - 0,
                       "payload_kg": payload}  # fmt: skip
    supports = data["supports"]
    supports[0]["tare_load_kg"] = (gross - payload) * 0.55
    supports[1]["tare_load_kg"] = (gross - payload) * 0.45
    supports[1]["x_cm"] = min(supports[1]["x_cm"], length - 50)
    return Vehicle.model_validate(data)


SMALL = Candidate("small", van(200, "Small van"))
MEDIUM = Candidate("medium", van(300, "Medium van"))
LARGE = Candidate("large", van(420, "Large van"))
TRUCK_C = Candidate("truck", Vehicle.model_validate(TRUCK))


def crates(count: int, size: tuple[float, float, float] = (100, 80, 80), mass: float = 40
           ) -> Any:  # fmt: skip
    return load_list([{"article": box(size, mass, packaging=CRATE), "quantity": count}])


@pytest.mark.req("LO-02", "CA-02")
def test_the_smallest_vehicle_taking_everything_is_recommended_with_its_fill_rate() -> None:
    answer = recommend_vehicle(crates(5), [LARGE, TRUCK_C, SMALL, MEDIUM], RULES, COMPAT, ADR)
    assert answer.recommended is not None
    assert answer.recommended.candidate_id == "medium"
    (plan,) = answer.recommended.plans
    assert plan.unplaced == ()
    assert errors(plan) == []
    (rate,) = answer.recommended.fill_rates
    assert rate == pytest.approx(5 * 100 * 80 * 80 / (300 * 175 * 190))
    assert answer.recommended.licence is LicenceCategory.B
    assert answer.recommended.licence_warning is False


@pytest.mark.req("LO-02")
def test_a_smaller_vehicle_in_two_trips_is_offered() -> None:
    answer = recommend_vehicle(crates(5), [SMALL, MEDIUM, LARGE], RULES, COMPAT, ADR)
    assert answer.two_trips is not None
    assert answer.two_trips.candidate_id == "small"
    first, second = answer.two_trips.plans
    loaded = [p.unit_id for p in first.placements] + [p.unit_id for p in second.placements]
    assert len(loaded) == 5
    assert second.unplaced == ()
    assert errors(first) == errors(second) == []


@pytest.mark.req("LO-02")
def test_when_nothing_fits_at_once_two_trips_may_still_do() -> None:
    answer = recommend_vehicle(crates(10), [SMALL, MEDIUM], RULES, COMPAT, ADR)
    assert answer.recommended is None
    assert answer.two_trips is not None
    assert answer.two_trips.candidate_id == "medium"


@pytest.mark.req("LO-05")
def test_a_vehicle_above_3_5_t_raises_the_licence_b_warning() -> None:
    heavy = crates(4, (120, 100, 100), 400)  # 1.6 t: no 3.5 t van takes it
    answer = recommend_vehicle(heavy, [LARGE, TRUCK_C], RULES, COMPAT, ADR)
    assert answer.recommended is not None
    assert answer.recommended.candidate_id == "truck"
    assert answer.recommended.licence is LicenceCategory.C
    assert answer.recommended.licence_warning is True
    held = frozenset({LicenceCategory.B, LicenceCategory.C})
    again = recommend_vehicle(heavy, [LARGE, TRUCK_C], RULES, COMPAT, ADR, licences=held)
    assert again.recommended is not None
    assert again.recommended.licence_warning is False


@pytest.mark.req("LO-05")
@pytest.mark.parametrize(("gross", "needed"), [(3500, LicenceCategory.B),
                                               (3500.01, LicenceCategory.C1),
                                               (7500, LicenceCategory.C1),
                                               (7500.01, LicenceCategory.C)])  # fmt: skip
def test_the_licence_follows_the_maximum_authorised_mass(
    gross: float, needed: LicenceCategory
) -> None:
    data = copy.deepcopy(VAN)
    data["supports"] = [{"label": "f", "kind": "axle_group", "x_cm": -150, "steering": True,
                         "max_load_kg": 20000},
                        {"label": "r", "kind": "axle_group", "x_cm": 250, "driven": True,
                         "max_load_kg": 20000}]  # only the mass matters here  # fmt: skip
    data["weights"] = {"gross_vehicle_weight_kg": gross, "tare_kg": gross - 1000,
                       "payload_kg": 1000}  # fmt: skip
    vehicle = Vehicle.model_validate(data)
    assert required_licence(Candidate("v", vehicle)) is needed
    assert required_licence(Candidate("v", vehicle, licence=LicenceCategory.BE)) is (
        LicenceCategory.BE)  # fmt: skip


@pytest.mark.req("LO-05")
def test_a_trailer_asks_to_verify_the_licence() -> None:
    data = copy.deepcopy(VAN)
    data["kind"] = "drawbar_trailer"
    data["supports"] = [{"label": "front", "kind": "axle_group", "x_cm": 50,
                         "max_load_kg": 2000, "steering": True},
                        {"label": "rear", "kind": "axle_group", "x_cm": 350,
                         "max_load_kg": 2000}]  # fmt: skip
    trailer = Candidate("trailer", Vehicle.model_validate(data))
    assert required_licence(trailer) is None
    assert not covers(frozenset(LicenceCategory), None)


categories = st.frozensets(st.sampled_from(list(LicenceCategory)))


@pytest.mark.req("LO-05")
@given(held=categories, extra=categories, needed=st.sampled_from(list(LicenceCategory)))
def test_more_categories_never_cover_less(held: frozenset[LicenceCategory],
                                          extra: frozenset[LicenceCategory],
                                          needed: LicenceCategory) -> None:  # fmt: skip
    if covers(held, needed):
        assert covers(held | extra, needed)
    assert covers(frozenset({needed}), needed)
    assert covers(frozenset({LicenceCategory.CE}), needed)


# --- doors and ceiling (LO-04) -----------------------------------------------------------------


def door_van(interior_height: float, door_height: float) -> Vehicle:
    data = copy.deepcopy(VAN)
    data["interior"]["height_cm"] = interior_height
    data["openings"] = [{"wall": "rear", "width_cm": 150, "height_cm": door_height}]
    return Vehicle.model_validate(data)


def wardrobe(**extra: Any) -> Any:
    # 100 wide, 60 deep, 180 tall: upright it is taller than a 170 cm door.
    return load_list([{"article": box((100, 60, 180), 80, **extra), "quantity": 1}])


@pytest.mark.req("LO-04")
def test_a_wardrobe_needs_tilting_only_when_it_can_stand_up_again_inside() -> None:
    # Upright, or on its back across the van (too wide for it): upright it is taller than the
    # door, so it passes only tilted.
    rules = {"orientation": {"allowed": ["LWH", "LHW"]}}
    # 180 tall and 60 deep needs 189.7 cm to stand up: not under a 185 cm ceiling.
    low = check_doors(wardrobe(**rules), door_van(185, 170), COMPAT)
    assert [c.status for c in low] == [DoorStatus.TOO_LARGE_FOR_DOOR]
    high = check_doors(wardrobe(**rules), door_van(190, 170), COMPAT)
    assert [c.status for c in high] == [DoorStatus.NEEDS_TILTING]
    # Allowed to lie down: it simply passes lying.
    assert check_doors(wardrobe(), door_van(190, 170), COMPAT) == ()


@pytest.mark.req("LO-04")
def test_an_upright_only_item_is_never_advised_to_tilt() -> None:
    upright = check_doors(wardrobe(orientation={"this_side_up": True}), door_van(190, 170), COMPAT)
    assert [c.status for c in upright] == [DoorStatus.TOO_LARGE_FOR_DOOR]


@pytest.mark.req("LO-04")
def test_doors_and_ceiling_are_checked_to_the_tolerance() -> None:
    fits = load_list([{"article": box((100, 60, 170), 50, orientation={"this_side_up": True}),
                       "quantity": 1}])  # fmt: skip
    assert check_doors(fits, door_van(190, 170), COMPAT) == ()
    assert [c.status for c in check_doors(fits, door_van(190, 169.99), COMPAT)] == [
        DoorStatus.TOO_LARGE_FOR_DOOR]  # fmt: skip
    assert [c.status for c in check_doors(fits, door_van(169.99, 169.99), COMPAT)] == [
        DoorStatus.TOO_LARGE_FOR_BODY]  # fmt: skip


def test_candidate_identifiers_are_unique() -> None:
    with pytest.raises(ValueError, match="unique"):
        recommend_vehicle(crates(1), [SMALL, SMALL], RULES, COMPAT, ADR)


# --- property: the smallest feasible candidate -------------------------------------------------

fleets = st.lists(st.tuples(st.sampled_from([150, 200, 300, 420]),
                            st.sampled_from([300, 600, 1200])),
                  min_size=1, max_size=4, unique=True)  # fmt: skip


@pytest.mark.req("LO-02", "CA-02")
@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(fleet=fleets, count=st.integers(1, 9), mass=st.sampled_from([20, 60, 120]))
def test_the_recommendation_is_the_smallest_feasible_candidate(
    fleet: list[tuple[int, int]], count: int, mass: int
) -> None:
    candidates = [Candidate(f"v{n}-{p}", van(n, f"Van {n}", payload=p)) for n, p in fleet]
    load = crates(count, mass=mass)
    answer = recommend_vehicle(load, candidates, RULES, COMPAT, ADR)
    # Brute force: plan every candidate, no pre-filter.
    feasible = [
        c
        for c in candidates
        if not build_plan(load, c.vehicle, RULES, COMPAT, ADR, seed=0).unplaced
    ]
    smallest = min(
        feasible,
        key=lambda c: (c.vehicle.interior.volume_cm3, c.vehicle.weights.payload_kg, c.id),
        default=None,
    )
    if smallest is None:
        assert answer.recommended is None
    else:
        assert answer.recommended is not None
        assert answer.recommended.candidate_id == smallest.id
        assert errors(answer.recommended.plans[0]) == []


def heavy_van(length: float) -> Vehicle:
    """A 7.49 t box van (category C1) with a given cargo length."""
    data = copy.deepcopy(VAN)
    data["name"] = "Box van 7.49 t"
    data["interior"]["length_cm"] = length
    data["weights"] = {"gross_vehicle_weight_kg": 7490, "tare_kg": 6290, "payload_kg": 1200}
    data["supports"][0].update({"max_load_kg": 4000, "tare_load_kg": 3460})
    data["supports"][1].update({"max_load_kg": 4500, "tare_load_kg": 2830,
                                "x_cm": min(250, length - 50)})  # fmt: skip
    return Vehicle.model_validate(data)


@pytest.mark.req("LO-05", "CA-02")
def test_a_b_licence_holder_also_gets_the_smallest_vehicle_they_may_drive() -> None:
    small_heavy = Candidate("c1-van", heavy_van(300))  # smaller cargo space, 7.49 t
    answer = recommend_vehicle(crates(5), [small_heavy, LARGE], RULES, COMPAT, ADR)
    assert answer.recommended is not None
    assert (answer.recommended.candidate_id, answer.recommended.licence) == (
        "c1-van", LicenceCategory.C1)  # fmt: skip
    assert answer.recommended.licence_warning is True
    assert answer.drivable is not None
    assert answer.drivable.candidate_id == "large"
    c1 = frozenset({LicenceCategory.B, LicenceCategory.C1})
    both = recommend_vehicle(crates(5), [small_heavy, LARGE], RULES, COMPAT, ADR, licences=c1)
    assert both.drivable == both.recommended


@pytest.mark.req("LO-04")
def test_a_drum_that_must_stand_is_never_advised_to_tilt() -> None:
    # Described lying (its axis L), "this side up": it must stand on its end, taller than the
    # door. Its up axis is L, not H (ADR-0009).
    drum = {"reference": "D", "designation": "Drum", "gross_mass_kg": 60,
            "shape": {"kind": "cylinder", "diameter_cm": 60, "length_cm": 180, "axis": "any"},
            "orientation": {"this_side_up": True},
            "contents": {"fragility": "low", "categories": ["general"]}}  # fmt: skip
    checks = check_doors(load_list([{"article": drum, "quantity": 1}]), door_van(190, 170),
                         COMPAT)  # fmt: skip
    assert [c.status for c in checks] == [DoorStatus.TOO_LARGE_FOR_DOOR]
