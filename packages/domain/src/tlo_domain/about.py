"""Project identity and internal unit conventions (CLAUDE.md section 8).

Placeholder module of the Phase 0 skeleton; the real domain model starts with plan step P1.01.
"""

from types import MappingProxyType
from typing import Final

PROJECT_NAME: Final = "Truck Loading Optimizer"

# Internal units. Conversion from user units happens only at the system boundary.
UNITS: Final = MappingProxyType({"length": "cm", "mass": "kg", "force": "N"})


def describe(component: str) -> str:
    """Return a one-line description of a project component.

    Args:
        component: Name of the component, e.g. ``"engine"``. Must not be blank.

    Returns:
        A sentence naming the project, the component and the internal units.

    Raises:
        ValueError: If ``component`` is empty or only whitespace.

    Example:
        >>> describe("engine")
        'Truck Loading Optimizer engine (units: cm, kg, N)'
    """
    name = component.strip()
    if not name:
        raise ValueError("component must not be blank")
    units = ", ".join(UNITS.values())
    return f"{PROJECT_NAME} {name} (units: {units})"
