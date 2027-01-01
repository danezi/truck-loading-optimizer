"""FastAPI application factory: settings, errors, logs, health and the first endpoints.

Run locally with ``make dev-api``. The structure (ADR-0002, IN-01):

- :mod:`tlo_api.settings`: ``TLO_*`` environment variables, validated at start-up;
- :mod:`tlo_api.errors`: one typed error shape with field details for every failure;
- :mod:`tlo_api.observability`: JSON logs, request identifiers, body limit and timeout;
- :mod:`tlo_api.idempotency`, :mod:`tlo_api.paging`, :mod:`tlo_api.auth.rate_limit` and
  :mod:`tlo_api.contract`: the public v1 contract (ADR-0052);
- this module: the application and its routes, versioned under ``/v1``.

The OpenAPI schema is exported to ``docs/api/openapi.json`` and ``docs/api.md`` by
``tools/api/export_openapi.py``; a test fails when the committed files are out of date.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, Final, Literal

import anyio
import anyio.to_thread
import tlo_engine
import tlo_validator
from fastapi import APIRouter, Depends, FastAPI, Request, Response
from pydantic import BaseModel
from sqlalchemy import Engine
from tlo_domain.data_quality import Finding, check_load_list
from tlo_domain.load_list import LoadList

from tlo_api import __version__
from tlo_api.ai.ports import AiGuard, AssistantPort, Disabled, VisionPort
from tlo_api.ai.routes import router as ai_router
from tlo_api.auth.deps import Requires
from tlo_api.auth.keys_routes import router as keys_router
from tlo_api.auth.oidc import OidcClient
from tlo_api.auth.oidc_routes import router as oidc_router
from tlo_api.auth.oidc_service import OidcService
from tlo_api.auth.principal import Principal, Role, Scope
from tlo_api.auth.rate_limit import KeyRateLimiter
from tlo_api.auth.routes import router as auth_router
from tlo_api.auth.saml_routes import router as saml_router
from tlo_api.auth.saml_service import SamlService
from tlo_api.auth.service import AuthService
from tlo_api.auth.sso_routes import router as sso_router
from tlo_api.contract import annotate
from tlo_api.customers import router as customers_router
from tlo_api.db.session import make_engine
from tlo_api.errors import ErrorResponse, install_error_handlers
from tlo_api.fleet import router as fleet_router
from tlo_api.idempotency import REPLAYED, IdempotencyMiddleware, IdempotencyStore, Replay
from tlo_api.load_lists import router as lists_router
from tlo_api.observability import RequestGuard, configure_logging
from tlo_api.planning import Jobs, Planner
from tlo_api.plans import router as plans_router
from tlo_api.settings import Environment, LashingMode, Settings, load_settings
from tlo_api.splits import router as splits_router
from tlo_api.variants import router as variants_router
from tlo_api.webhooks.delivery import Deliverer
from tlo_api.webhooks.routes import router as webhooks_router

__all__ = ["Health", "LoadListCheck", "create_app"]

#: Error responses every route can give, documented once in the schema.
_ERRORS: dict[int | str, dict[str, object]] = {
    status: {"model": ErrorResponse, "description": description}
    for status, description in (
        (400, "An invalid header (Content-Length, Idempotency-Key)"),
        (401, "Not signed in, or the session is invalid or has expired"),
        (403, "The signed-in role does not allow this"),
        (404, "No such record for this account"),
        (409, "A conflict: the record exists, or a request with this idempotency key runs"),
        (413, "The request body is too large"),
        (415, "The body type is not supported"),
        (429, "Too many attempts or requests; retry after the Retry-After delay"),
        (503, "Too many requests at once; retry after the Retry-After delay"),
        (422, "The request is invalid; details give the field paths"),
        (500, "An unexpected error occurred"),
        (504, "The request took too long"),
    )
}


#: How often the expired idempotent answers of every tenant are deleted (s, ADR-0052).
PURGE_EVERY_S: Final = 600.0

_logger = logging.getLogger("tlo_api.idempotency")


async def purge_idempotency(store: IdempotencyStore, every_s: float = PURGE_EVERY_S) -> None:
    """Delete expired idempotent answers now and then every ``every_s`` seconds, until cancelled.

    A failed purge is logged (its error type only: no message reaches the logs, threat T13)
    and tried again at the next turn: the answers then stay a little longer, which never
    changes a request's result (an expired record is taken over). The loop only ends when
    cancelled at shutdown.
    """
    while True:
        try:
            gone = await anyio.to_thread.run_sync(store.purge)
            if gone:
                _logger.info("idempotency purge deleted %d records", gone)
        except Exception as error:  # noqa: BLE001 - logged; retention must not stop silently
            _logger.error("idempotency purge failed", extra={"error_type": type(error).__name__})
        await anyio.sleep(every_s)


#: How often due webhook deliveries are looked for (s, ADR-0053).
DELIVER_EVERY_S: Final = 5.0


async def deliver_webhooks(deliverer: Deliverer, every_s: float = DELIVER_EVERY_S,
                           purge_every: int = 720) -> None:  # fmt: skip
    """Send due webhook deliveries every ``every_s`` seconds, until cancelled.

    Old finished deliveries are purged every ``purge_every`` turns (once an hour), on the
    first turn too. A failed delivery or purge is logged (its error type only) and the loop
    goes on.
    """
    # A thread of its own: the worker never takes a thread the synchronous routes need.
    limiter = anyio.CapacityLimiter(1)
    turns = 0
    while True:
        for job, name in ((deliverer.run_once, "delivery"), (deliverer.purge, "purge")):
            if job == deliverer.purge and turns % purge_every != 0:
                continue
            try:
                await anyio.to_thread.run_sync(job, limiter=limiter)
            except Exception as error:  # noqa: BLE001 - logged; delivery must not stop silently
                _logger.error("webhook %s turn failed", name,
                              extra={"error_type": type(error).__name__})  # fmt: skip
        turns += 1
        await anyio.sleep(every_s)


#: Roles that may check load lists: those who prepare loads and their data.
LIST_ROLES: Final = (Role.PLANNER, Role.DATA_MANAGER, Role.ADMIN)


class Health(BaseModel):
    """Body of the ``GET /health`` response."""

    status: Literal["ok"]
    version: str
    components: list[str]


class LoadListCheck(BaseModel):
    """Result of checking a load list before a calculation (SA-05, DM-02, DM-03)."""

    units: int
    findings: list[Finding]


def create_app(
    settings: Settings | None = None,
    *,
    engine: Engine | None = None,
    planner: Planner | None = None,
    assistant: AssistantPort | None = None,
    vision: VisionPort | None = None,
    oidc_client: OidcClient | None = None,
) -> FastAPI:
    """Build the FastAPI application.

    A factory instead of a module-level singleton keeps tests isolated and lets them inject
    settings.

    Args:
        settings: The settings; read from the environment when ``None``.
        engine: The database engine (the API login); built from ``TLO_DATABASE_URL`` when
            ``None``. Without either, authentication answers 503.
        planner: The engine behind the plan routes; the real engine when ``None`` (tests
            inject a faulty one to prove that the validator catches it).
        assistant: The assistant adapter; used only when ``TLO_AI_ENABLED`` is true, else
            (and when ``None``) the assistant is off and the forms are the only way (AS-06).
        vision: The photo measurement adapter, under the same rule.
        oidc_client: The OpenID Connect client; built from the ``TLO_OIDC_*`` settings when
            ``None`` (tests inject one that talks to a fake provider).

    Returns:
        The configured application.

    Raises:
        SettingsError: If an environment variable holds an invalid setting.
    """
    settings = settings or load_settings(os.environ)
    configure_logging(settings.log_level.value)
    hidden = settings.env is Environment.PRODUCTION
    jobs = Jobs(settings.plan_workers, settings.plan_max_pending)
    ai_guard = AiGuard(settings.ai_max_concurrent)

    @asynccontextmanager
    async def lifespan(started: FastAPI) -> AsyncIterator[None]:
        # Queued computations are dropped at shutdown; running ones finish (ADR-0030).
        # Stored idempotent answers are purged on a timer, whatever the traffic (ADR-0052).
        store: IdempotencyStore | None = started.state.idempotency
        deliverer: Deliverer | None = started.state.deliverer
        tasks = [asyncio.create_task(purge_idempotency(store))] if store is not None else []
        if deliverer is not None:  # webhooks: sent every few seconds (ADR-0053)
            tasks.append(asyncio.create_task(deliver_webhooks(deliverer)))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            jobs.shutdown()
            ai_guard.shutdown()

    app = FastAPI(title="Truck Loading Optimizer API", version=__version__, responses=_ERRORS,
                  docs_url=None if hidden else "/docs", redoc_url=None if hidden else "/redoc",
                  openapi_url=None if hidden else "/openapi.json",
                  lifespan=lifespan)  # fmt: skip
    install_error_handlers(app)
    if engine is None and settings.database_url is not None:
        engine = make_engine(settings.database_url.get_secret_value())
    # A claim older than the request timeout belongs to a process that stopped (ADR-0052).
    idempotency = (IdempotencyStore(engine, stale_after_s=settings.request_timeout_s + 30)
                   if engine is not None else None)  # fmt: skip
    # The last middleware added runs first: the guard (limits, timeout, log) wraps the rest.
    app.add_middleware(IdempotencyMiddleware, store=idempotency)
    app.add_middleware(RequestGuard, settings=settings)
    app.state.engine = engine
    app.state.idempotency = idempotency
    app.state.key_limiter = KeyRateLimiter(settings.api_key_rate_per_min)
    signing = settings.webhook_signing_key
    app.state.webhook_key = signing.get_secret_value().encode() if signing else None
    app.state.webhook_allow_http = settings.webhook_allow_http
    app.state.deliverer = (Deliverer(engine, app.state.webhook_key,
                                     timeout_s=settings.webhook_timeout_s,
                                     allow_http=settings.webhook_allow_http)
                           if engine is not None and app.state.webhook_key else None)  # fmt: skip

    @app.exception_handler(Replay)
    async def replay(_: Request, answer: Replay) -> Response:
        headers = [(name, value) for name, value in answer.headers if name != "content-length"]
        response = Response(answer.body, status_code=answer.status)
        for name, value in [*headers, (REPLAYED, "true")]:
            response.headers.append(name, value)
        return response

    app.state.planner = planner or Planner()
    app.state.jobs = jobs
    app.state.plan_wait_s = settings.plan_wait
    # The top-over lashing mode only in pilot deployments (ADR-0079 section 4).
    app.state.lashing_mode = settings.lashing_mode is LashingMode.PILOT
    if app.state.lashing_mode:  # auditable: a pilot deployment says so once at start-up
        logging.getLogger("tlo_api.settings").warning(
            "top-over lashing mode accepted (TLO_LASHING_MODE=pilot, ADR-0079)"
        )
    # AI only when switched on and given an adapter; otherwise degraded mode (AS-06, ADR-0031).
    off = Disabled()
    app.state.assistant = assistant if settings.ai_enabled and assistant is not None else off
    app.state.vision = vision if settings.ai_enabled and vision is not None else off
    app.state.ai_timeout_s = settings.ai_timeout
    app.state.ai_guard = ai_guard
    app.state.search_budget_s = settings.plan_search_budget_s
    app.state.split_limit_s = settings.plan_split_limit_s
    app.state.auth = (AuthService(engine, ttl_s=settings.session_ttl_s,
                                  max_failures=settings.login_max_failures,
                                  lock_s=settings.login_lock_s,
            max_concurrent=settings.max_concurrent_logins,
            rate_per_min=settings.login_rate_per_min)
                      if engine is not None else None)  # fmt: skip
    # Single sign-on (ADR-0054): on when the server knows the web app's callback address.
    client = oidc_client or OidcClient(timeout_s=settings.oidc_timeout,
                                       allow_http=settings.oidc_allow_http,
                                       private_hosts=settings.oidc_hosts)  # fmt: skip
    oidc_key = settings.oidc_secret_key
    # One limit for sign-ins of both kinds (ADR-0055): callbacks and SAML answers share it.
    sso_slots = threading.BoundedSemaphore(settings.max_concurrent_logins)
    app.state.oidc = (OidcService(engine, client, redirect_uri=settings.oidc_redirect_uri,
                                  secret_key=oidc_key.get_secret_value() if oidc_key else None,
                                  ttl_s=settings.session_ttl_s,
                                  rate_per_min=settings.login_rate_per_min,
                                  max_concurrent=settings.max_concurrent_logins,
                                  budget_s=settings.oidc_budget, slots=sso_slots)
                      if engine is not None else None)  # fmt: skip
    # SAML (ADR-0055): on when the server also knows its own public address.
    app.state.saml = (SamlService(engine, client, base_url=settings.saml_base_url,
                                  redirect_uri=settings.oidc_redirect_uri,
                                  ttl_s=settings.session_ttl_s,
                                  rate_per_min=settings.login_rate_per_min,
                                  max_concurrent=settings.max_concurrent_logins,
                                  budget_s=settings.oidc_budget, slots=sso_slots)
                      if engine is not None else None)  # fmt: skip

    @app.get("/health", tags=["system"], summary="Report that the API is up")
    def health() -> Health:
        """Report that the API is up and which core components are loaded."""
        components = [tlo_engine.component_name(), tlo_validator.component_name()]
        return Health(status="ok", version=__version__, components=components)

    v1 = APIRouter(prefix="/v1")

    @v1.post(
        "/load-lists/check", tags=["load lists"], summary="Check a load list before a calculation"
    )
    def check(
        load_list: LoadList,
        _: Annotated[Principal, Depends(Requires(*LIST_ROLES, scope=Scope.LOAD_LISTS_WRITE))],
    ) -> LoadListCheck:
        """Validate a load list and report suspicious or estimated data (SA-05, DM-02).

        The list is validated against the domain model: an invalid list gets a 422 with the
        field path of every problem. A valid list returns its unit count and the data-quality
        findings, which are warnings: the list can still be computed.
        """
        return LoadListCheck(units=len(load_list.expand()),
                             findings=list(check_load_list(load_list)))  # fmt: skip

    app.include_router(v1)
    app.include_router(auth_router)
    app.include_router(oidc_router)
    app.include_router(sso_router)
    app.include_router(saml_router)
    app.include_router(keys_router)
    app.include_router(fleet_router)
    app.include_router(customers_router)
    app.include_router(lists_router)
    app.include_router(plans_router)
    app.include_router(splits_router)
    app.include_router(variants_router)
    app.include_router(ai_router)
    app.include_router(webhooks_router)

    def openapi() -> dict[str, Any]:
        # The schema FastAPI builds, plus the parts of the contract routes cannot declare.
        if app.openapi_schema is None:
            app.openapi_schema = annotate(FastAPI.openapi(app), app.routes)
        return app.openapi_schema

    app.openapi = openapi  # type: ignore[method-assign]
    return app
