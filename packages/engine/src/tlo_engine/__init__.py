"""Pure-Python load planning engine of the Truck Loading Optimizer.

No I/O and no framework imports (CLAUDE.md section 3). The extreme-point heuristic starts with
plan step P1.16.
"""

from tlo_domain import describe

__all__ = ["component_name"]
__version__ = "0.1.0"


def component_name() -> str:
    """Return the human-readable name of this component.

    Example:
        >>> component_name()
        'Truck Loading Optimizer engine (units: cm, kg, N)'
    """
    return describe("engine")
