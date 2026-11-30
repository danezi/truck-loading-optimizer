"""Shared domain models and units of the Truck Loading Optimizer.

This is the only package shared by the engine, the validator and the API (CLAUDE.md section 3).
Lengths are in cm, masses in kg and forces in N everywhere inside the system.
"""

from tlo_domain.about import PROJECT_NAME, UNITS, describe

__all__ = ["PROJECT_NAME", "UNITS", "describe"]
__version__ = "0.1.0"
