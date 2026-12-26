"""FastAPI dependencies: the bearer principal and role requirements (SE-02; ADR-0028, ADR-0051).

Every route declares :class:`Requires` with the roles it accepts, or is listed in
:data:`PUBLIC_ROUTES`; a test walks every route of the application and fails otherwise
(deny by default, threat T21). A route opened to API keys also declares a :class:`Scope`;
a test pins which routes do.
"""

from __future__ import annotations

from typing import Annotated, Final

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from tlo_api.auth.principal import Principal, PrincipalKind, Role, Scope, allows
from tlo_api.auth.service import AuthError, AuthService
from tlo_api.errors import ApiError

__all__ = ["ALL_ROLES", "PUBLIC_ROUTES", "Requires", "auth_service", "bearer_token",
           "current_principal"]  # fmt: skip

#: Routes reachable without an account: the health check and the login itself.
PUBLIC_ROUTES: Final = frozenset({("GET", "/health"), ("POST", "/v1/auth/login")})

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

    Raises:
        ApiError: 401 for an invalid, expired or revoked token or key.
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
    return principal


class Requires:
    """A route dependency: the principal must hold one of ``roles`` (else 403).

    With ``tenant_wide=True`` the role must be held on every site of the tenant. With a
    ``scope``, API keys holding that scope may use the route too; without one, no key may.
    """

    def __init__(self, *roles: Role, tenant_wide: bool = False,
                 scope: Scope | None = None) -> None:  # fmt: skip
        """Accept any of ``roles``, tenant-wide only when asked, keys only with ``scope``."""
        if not roles:
            raise ValueError("name at least one role")
        self.roles, self.tenant_wide, self.scope = frozenset(roles), tenant_wide, scope

    def __call__(self, principal: Annotated[Principal, Depends(current_principal)]) -> Principal:
        """Return the principal when it holds an accepted role.

        Raises:
            ApiError: 403 when it does not.
        """
        if not allows(principal, self.roles, tenant_wide=self.tenant_wide, scope=self.scope):
            if principal.kind is PrincipalKind.KEY:
                raise ApiError(403, "forbidden", "this API key does not allow this")
            raise ApiError(403, "forbidden", "your role does not allow this")
        return principal
