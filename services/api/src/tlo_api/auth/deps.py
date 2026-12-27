"""FastAPI dependencies: the bearer principal and role requirements (SE-02; ADR-0028, ADR-0051).

Every route declares :class:`Requires` with the roles it accepts, or is listed in
:data:`PUBLIC_ROUTES`; a test walks every route of the application and fails otherwise
(deny by default, threat T21). A route opened to API keys also declares a :class:`Scope`;
a test pins which routes do.

Two parts of the public contract (ADR-0052) hang on these dependencies: each API key gets a
request rate limit (429 beyond it), and on a route declared ``idempotent`` (it creates or
changes records) a POST carrying an ``Idempotency-Key`` is claimed once the caller's role and
scope are checked. Routes whose answers hold secrets (API keys) or whose bodies hold
credentials (accounts) are never idempotent: their answers must not be stored.
"""

from __future__ import annotations

from typing import Annotated, Any, Final

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from tlo_api.auth.principal import Principal, PrincipalKind, Role, Scope, allows
from tlo_api.auth.rate_limit import KeyRateLimiter
from tlo_api.auth.service import AuthError, AuthService
from tlo_api.errors import ApiError
from tlo_api.idempotency import CLAIM, PENDING, IdempotencyStore, Pending

__all__ = ["ALL_ROLES", "PUBLIC_ROUTES", "Requires", "auth_service", "bearer_token",
           "current_principal", "route_guard"]  # fmt: skip

#: Routes reachable without an account: the health check and the logins themselves (local,
#: the two steps of single sign-on, ADR-0054, and SAML's metadata and answer, ADR-0055).
PUBLIC_ROUTES: Final = frozenset({("GET", "/health"), ("POST", "/v1/auth/login"),
                                  ("POST", "/v1/auth/oidc/start"),
                                  ("POST", "/v1/auth/oidc/callback"),
                                  ("POST", "/v1/auth/sso/start"),
                                  ("POST", "/v1/auth/sso/callback"),
                                  ("GET", "/v1/auth/saml/metadata/{tenant}"),
                                  ("POST", "/v1/auth/saml/acs/{tenant}")})  # fmt: skip

#: Every role: for routes any signed-in account may use (its own profile, logout).
ALL_ROLES: Final = frozenset(Role)

_BEARER: Final = HTTPBearer(auto_error=False)


def auth_service(request: Request) -> AuthService:
    """The application's authentication service.

    Raises:
        ApiError: 503 when no database is configured (authentication cannot work).
    """
    service: AuthService | None = getattr(request.app.state, "auth", None)
    if service is None:
        raise ApiError(503, "service_unavailable", "authentication is not configured")
    return service


def bearer_token(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_BEARER)]
                 ) -> str:  # fmt: skip
    """The bearer token of the request.

    Raises:
        ApiError: 401 without a bearer token.
    """
    if credentials is None or not credentials.credentials:
        raise ApiError(401, "unauthorized", "sign in first", headers={"WWW-Authenticate": "Bearer"})
    return credentials.credentials


def current_principal(
    request: Request,
    token: Annotated[str, Depends(bearer_token)],
    service: Annotated[AuthService, Depends(auth_service)],
) -> Principal:
    """The signed-in account, or the machine client of an API key.

    For an API key, the request log names the key (``key:<id>``): every use of a key is
    recorded (ADR-0051). Requests of people are logged without an actor (CLAUDE.md 2.7).
    Each key is held to its request rate (ADR-0052).

    Raises:
        ApiError: 401 for an invalid, expired or revoked token or key; 429 for a key above
            its rate, with ``Retry-After``.
    """
    try:
        principal = service.authenticate(token)
    except AuthError:
        raise ApiError(
            401,
            "unauthorized",
            "the session is invalid or has expired",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    if principal.kind is PrincipalKind.KEY:
        request.state.actor = principal.actor
        limiter: KeyRateLimiter | None = getattr(request.app.state, "key_limiter", None)
        wait_s = limiter.take(str(principal.subject_id)) if limiter is not None else 0.0
        if wait_s > 0:
            raise ApiError(
                429,
                "too_many_requests",
                "this API key sent too many requests",
                headers={"Retry-After": KeyRateLimiter.retry_after(wait_s)},
            )
    return principal


class Requires:
    """A route dependency: the principal must hold one of ``roles`` (else 403).

    With ``tenant_wide=True`` the role must be held on every site of the tenant. With a
    ``scope``, API keys holding that scope may use the route too; without one, no key may.
    With ``idempotent=True`` (POST routes that create or change records), a request with an
    ``Idempotency-Key`` is answered at most once (ADR-0052); other routes ignore the header.
    """

    def __init__(self, *roles: Role, tenant_wide: bool = False, scope: Scope | None = None,
                 idempotent: bool = False) -> None:  # fmt: skip
        """Accept any of ``roles``, tenant-wide only when asked, keys only with ``scope``."""
        if not roles:
            raise ValueError("name at least one role")
        self.roles, self.tenant_wide, self.scope = frozenset(roles), tenant_wide, scope
        self.idempotent = idempotent

    def __call__(
        self, request: Request, principal: Annotated[Principal, Depends(current_principal)]
    ) -> Principal:
        """Return the principal when it holds an accepted role.

        A POST with an idempotency key is claimed here, after the role check (ADR-0052).

        Raises:
            ApiError: 403 when it does not hold one; the idempotency errors (409, 422).
            Replay: The same request was answered already.
        """
        if not allows(principal, self.roles, tenant_wide=self.tenant_wide, scope=self.scope):
            if principal.kind is PrincipalKind.KEY:
                raise ApiError(403, "forbidden", "this API key does not allow this")
            raise ApiError(403, "forbidden", "your role does not allow this")
        pending = getattr(request.state, PENDING, None)
        if (self.idempotent and isinstance(pending, Pending)
                and getattr(request.state, CLAIM, None) is None):  # fmt: skip
            store: IdempotencyStore = request.app.state.idempotency
            setattr(request.state, CLAIM, store.claim(principal, pending))
        return principal


def route_guard(dependant: Any) -> Requires | None:
    """The :class:`Requires` a route depends on, also through nested dependencies.

    Args:
        dependant: ``route.dependant`` of a FastAPI route.

    Returns:
        The guard, or ``None`` for a public route.

    Raises:
        ValueError: If the route has more than one guard.
    """
    found: list[Requires] = []
    stack = [dependant]
    while stack:
        for sub in stack.pop().dependencies:
            if isinstance(sub.call, Requires):
                found.append(sub.call)
            stack.append(sub)
    if len(found) > 1:
        raise ValueError("a route must have at most one guard")
    return found[0] if found else None
