"""FastAPI application factory: settings, errors, logs, health and the first endpoints.

Run locally with ``make dev-api``. The structure (ADR-0002, IN-01):

- :mod:`tlo_api.settings`: ``TLO_*`` environment variables, validated at start-up;
- :mod:`tlo_api.errors`: one typed error shape with field details for every failure;
- :mod:`tlo_api.observability`: JSON logs, request identifiers, body limit and timeout;
- this module: the application and its routes, versioned under ``/v1``.

The OpenAPI schema is exported to ``docs/api/openapi.json`` and ``docs/api.md`` by
``tools/api/export_openapi.py``; a test fails when the committed files are out of date.
"""

from __future__ import annotations

import os
from typing import Literal

import tlo_engine
import tlo_validator
from fastapi import APIRouter, FastAPI
from pydantic import BaseModel
from tlo_domain.data_quality import Finding, check_load_list
from tlo_domain.load_list import LoadList

from tlo_api import __version__
from tlo_api.errors import ErrorResponse, install_error_handlers
from tlo_api.observability import RequestGuard, configure_logging
from tlo_api.settings import Environment, Settings, load_settings

__all__ = ["Health", "LoadListCheck", "create_app"]

#: Error responses every route can give, documented once in the schema.
_ERRORS: dict[int | str, dict[str, object]] = {
    status: {"model": ErrorResponse, "description": description}
    for status, description in (
        (413, "The request body is too large"),
        (503, "Too many requests at once; retry after the Retry-After delay"),
        (422, "The request is invalid; details give the field paths"),
        (500, "An unexpected error occurred"),
        (504, "The request took too long"),
    )
}


class Health(BaseModel):
    """Body of the ``GET /health`` response."""

    status: Literal["ok"]
    version: str
    components: list[str]


class LoadListCheck(BaseModel):
    """Result of checking a load list before a calculation (SA-05, DM-02, DM-03)."""

    units: int
    findings: list[Finding]


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI application.

    A factory instead of a module-level singleton keeps tests isolated and lets them inject
    settings.

    Args:
        settings: The settings; read from the environment when ``None``.

    Returns:
        The configured application.

    Raises:
        SettingsError: If an environment variable holds an invalid setting.
    """
    settings = settings or load_settings(os.environ)
    configure_logging(settings.log_level.value)
    hidden = settings.env is Environment.PRODUCTION
    app = FastAPI(title="Truck Loading Optimizer API", version=__version__, responses=_ERRORS,
                  docs_url=None if hidden else "/docs", redoc_url=None if hidden else "/redoc",
                  openapi_url=None if hidden else "/openapi.json")  # fmt: skip
    install_error_handlers(app)
    app.add_middleware(RequestGuard, settings=settings)

    @app.get("/health", tags=["system"], summary="Report that the API is up")
    def health() -> Health:
        """Report that the API is up and which core components are loaded."""
        components = [tlo_engine.component_name(), tlo_validator.component_name()]
        return Health(status="ok", version=__version__, components=components)

    v1 = APIRouter(prefix="/v1")

    @v1.post(
        "/load-lists/check", tags=["load lists"], summary="Check a load list before a calculation"
    )
    def check(load_list: LoadList) -> LoadListCheck:
        """Validate a load list and report suspicious or estimated data (SA-05, DM-02).

        The list is validated against the domain model: an invalid list gets a 422 with the
        field path of every problem. A valid list returns its unit count and the data-quality
        findings, which are warnings: the list can still be computed.
        """
        return LoadListCheck(units=len(load_list.expand()),
                             findings=list(check_load_list(load_list)))  # fmt: skip

    app.include_router(v1)
    return app
