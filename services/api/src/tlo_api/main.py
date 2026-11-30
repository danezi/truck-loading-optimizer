"""FastAPI application factory and health endpoint.

Run locally with ``uv run fastapi dev services/api/src/tlo_api/main.py`` (from step P0.03 on,
``make dev``).
"""

from typing import Literal, TypedDict

from fastapi import FastAPI

import tlo_engine
import tlo_validator
from tlo_api import __version__


class Health(TypedDict):
    """Body of the ``GET /health`` response."""

    status: Literal["ok"]
    version: str
    components: list[str]


def create_app() -> FastAPI:
    """Build the FastAPI application.

    A factory instead of a module-level singleton keeps tests isolated and lets later steps
    inject settings.

    Returns:
        The configured application.
    """
    app = FastAPI(title="Truck Loading Optimizer API", version=__version__)

    @app.get("/health", tags=["system"])
    def health() -> Health:
        """Report that the API is up and which core components are loaded."""
        return {
            "status": "ok",
            "version": __version__,
            "components": [tlo_engine.component_name(), tlo_validator.component_name()],
        }

    return app


app = create_app()
