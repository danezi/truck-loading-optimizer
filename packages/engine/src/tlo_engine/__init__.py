"""Pure-Python load planning engine of the Truck Loading Optimizer.

No I/O and no framework imports (CLAUDE.md section 3). :func:`build_plan` runs the
constructive heuristics, extreme points and walls (:mod:`tlo_engine.construct`), with the
engine's own check of every hard constraint (:mod:`tlo_engine.hold`); the validator re-checks
every plan (ADR-0004). With a search budget, a multi-start adaptive large neighbourhood search
(:mod:`tlo_engine.search`) improves the loading order and rotations.
:func:`analyse_free_space` reports the free spaces left by a plan (:mod:`tlo_engine.free_space`);
:mod:`tlo_engine.fill` suggests positions for extra units and minimal changes;
:func:`recommend_vehicle` finds the smallest vehicle that takes everything
(:mod:`tlo_engine.rental`); :func:`split_load` splits a load over the vehicles of a fleet
(:mod:`tlo_engine.fleet`).
"""

from tlo_domain import describe

from tlo_engine.construct import (
    BULKHEADS_PINNED,
    Builder,
    EngineParameters,
    Objective,
    Scoring,
    build_plan,
    default_scoring,
    ergonomic_excess,
)
from tlo_engine.fill import add_item, minimal_changes, suggest_positions, what_fits
from tlo_engine.fleet import FleetSplit, FleetVehicle, split_load
from tlo_engine.free_space import analyse_free_space
from tlo_engine.rental import recommend_vehicle

__all__ = [
    "BULKHEADS_PINNED",
    "Builder",
    "EngineParameters",
    "FleetSplit",
    "FleetVehicle",
    "Objective",
    "Scoring",
    "add_item",
    "analyse_free_space",
    "build_plan",
    "component_name",
    "default_scoring",
    "ergonomic_excess",
    "minimal_changes",
    "recommend_vehicle",
    "split_load",
    "suggest_positions",
    "what_fits",
]
__version__ = "0.1.0"


def component_name() -> str:
    """Return the human-readable name of this component.

    Example:
        >>> component_name()
        'Truck Loading Optimizer engine (units: cm, kg, N)'
    """
    return describe("engine")
