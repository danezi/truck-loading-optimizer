"""The public API v1 contract, written into the OpenAPI schema (P2.19; IN-01; ADR-0052).

FastAPI derives paths, parameters and bodies from the routes. This module adds what the
routes do not say by themselves, so that ``docs/api/openapi.json`` is the whole contract a
machine client needs:

- ``x-tlo-api-key-scope`` on every operation an API key may call, with the scope it needs
  (ADR-0051); an operation without it is for signed-in people only;
- the ``Idempotency-Key`` header on every POST that creates or changes records;
- the ``Link`` (next page) and ``Deprecation`` headers of the paged lists;
- the versioning, pagination, idempotency, rate-limit and deprecation rules in the API
  description.

Example:
    >>> schema = {"info": {}, "paths": {}}
    >>> annotate(schema, [])["info"]["description"].startswith("Public API v1")
    True
"""

from __future__ import annotations

import copy
from collections.abc import Iterable, Iterator
from typing import Any, Final

from fastapi.routing import APIRoute
from starlette.routing import BaseRoute

from tlo_api.auth.deps import Requires, route_guard

__all__ = ["DESCRIPTION", "SCOPE_FIELD", "annotate", "api_routes"]

#: The OpenAPI extension naming the API key scope of an operation.
SCOPE_FIELD: Final = "x-tlo-api-key-scope"

DESCRIPTION: Final = """\
Public API v1 of the Truck Loading Optimizer (ADR-0052). The web app uses this API and nothing
else: a contract test fails when a web feature has no route here.

**Authentication.** `Authorization: Bearer <token>`: the token of a signed-in account, or an
API key (`tlo_key_...`) for machine clients. An operation marked `x-tlo-api-key-scope` accepts
keys holding that scope; the others are for signed-in people only (ADR-0051).

**Versioning.** Everything lives under `/v1`. Within v1, changes are additive only: new
routes, new optional parameters, new response fields. A client must ignore response fields it
does not know. Removing or renaming anything, or making an optional input required, needs
`/v2`.

**Deprecation.** A deprecated element is marked `deprecated` here and listed in the changelog;
an answer to a request that uses it carries `Deprecation` (RFC 9745). It keeps working for at
least 12 months after that date; a removal date is announced with `Sunset` (RFC 8594) at least
6 months ahead, and happens only in a new major version.

**Pagination.** Lists are ordered by name (or reference), then identifier. When more records
follow, the answer carries `Link: <...>; rel="next"` (RFC 8288) with an opaque `cursor`: send
that URL to read the next page. `offset` is deprecated.

**Idempotency.** The POST operations that create or change records take `Idempotency-Key`
(1 to 255 visible ASCII characters, e.g. a UUID; an invalid value gets 400 on any POST). Within
24 hours the same caller sending the same key and the same request gets the first successful
answer again, marked `Idempotent-Replayed: true`. The same key with another request gets 422;
while the first request runs, 409 `idempotency_key_in_use`. A refused request (4xx, 503) frees
the key. A request that ended without a known outcome (500, timeout) is never run again for
its key: 409 `idempotency_outcome_unknown`, check with a GET. A replayed 202 names a plan job
that may have expired (15 minutes); list the plans to find the result. Other POST operations
store nothing and are safe to repeat; they ignore the header.

**Rate limits.** Each API key may send `TLO_API_KEY_RATE_PER_MIN` requests a minute (600 by
default, short bursts allowed); beyond, 429 with `Retry-After`.

**Units.** Lengths in cm, masses in kg, forces in N. Every computed plan is re-checked by an
independent validator; a plan is decision support and must be validated by a trained person.
"""

_IDEMPOTENCY: Final = {
    "name": "Idempotency-Key",
    "in": "header",
    "required": False,
    "description": "Makes the POST safe to retry: the same key and request within 24 hours "
                   "get the first successful answer again (ADR-0052).",
    "schema": {"type": "string", "minLength": 1, "maxLength": 255,
               "pattern": "^[\\x21-\\x7e]+$"},
}  # fmt: skip

_PAGE_HEADERS: Final = {
    "Link": {
        "description": 'The next page, when there is one: `<url>; rel="next"` (RFC 8288).',
        "schema": {"type": "string"},
    },
    "Deprecation": {
        "description": "Set when the request used the deprecated `offset` (RFC 9745).",
        "schema": {"type": "string"},
    },
}


def api_routes(routes: Iterable[BaseRoute], inherited: tuple[Requires, ...] = ()
               ) -> Iterator[tuple[APIRoute, Requires | None]]:  # fmt: skip
    """Every API route, also inside included routers, with its role and scope guard.

    FastAPI keeps an included router whole (``original_router``); a guard declared on the
    inclusion applies to each of its routes.

    Raises:
        ValueError: If a route has more than one guard.
    """
    for route in routes:
        if isinstance(route, APIRoute):
            own = route_guard(route.dependant)
            guards = [g for g in (*inherited, own) if g is not None]
            if len(guards) > 1:
                raise ValueError(f"{route.path} has more than one guard")
            yield route, (guards[0] if guards else None)
        elif hasattr(route, "original_router"):
            context = getattr(route, "include_context", None)
            extra = tuple(d.dependency for d in getattr(context, "dependencies", ())
                          if isinstance(d.dependency, Requires))  # fmt: skip
            yield from api_routes(route.original_router.routes, (*inherited, *extra))


def annotate(schema: dict[str, Any], routes: Iterable[BaseRoute]) -> dict[str, Any]:
    """Add the contract to an OpenAPI ``schema`` built from ``routes``; returns it.

    Args:
        schema: The schema of ``FastAPI.openapi()``, changed in place.
        routes: The routes of the application.
    """
    schema["info"]["description"] = DESCRIPTION
    components = schema.setdefault("components", {})
    components.setdefault("parameters", {})["IdempotencyKey"] = _IDEMPOTENCY
    for route, guard in api_routes(routes):
        if not route.include_in_schema:
            continue
        for method in sorted(route.methods or ()):
            operation = schema["paths"].get(route.path_format, {}).get(method.lower())
            if operation is None:
                continue
            if guard is not None and guard.scope is not None:
                operation[SCOPE_FIELD] = guard.scope.value
            if guard is not None and guard.idempotent and method == "POST":
                operation.setdefault("parameters", []).append(
                    {"$ref": "#/components/parameters/IdempotencyKey"}
                )
            names = {p.get("name") for p in operation.get("parameters", [])}
            if "cursor" in names:
                operation["responses"]["200"]["headers"] = copy.deepcopy(_PAGE_HEADERS)
    return schema
