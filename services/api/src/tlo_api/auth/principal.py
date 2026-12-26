"""Roles, API key scopes and the authenticated principal (SE-02, SE-05; ADR-0028, ADR-0051).

A :class:`Principal` is what any authenticator produces: a local account with a bearer
session, or (since P2.18) an API key of a machine client; from Phase 2 also OIDC or SAML. The
routes only ever see a principal. Roles are given per site or for every site of the tenant;
an API key additionally carries scopes, and reaches only the routes that declare one of them.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

__all__ = ["KEY_ROLES", "Principal", "PrincipalKind", "Role", "Scope", "allows"]


class Role(StrEnum):
    """The functions of the specification's user roles (§10.3); the database checks them too."""

    LOADER = "loader"
    DOCK_MANAGER = "dock_manager"
    PLANNER = "planner"
    QHSE = "qhse"
    DATA_MANAGER = "data_manager"
    ADMIN = "admin"
    DRIVER = "driver"


class Scope(StrEnum):
    """What an API key may do: one resource and one action (IN-01, ADR-0051).

    A route opened to keys declares exactly one scope; a route without a scope is closed to
    every key (account and key management, sign-in, the AI routes).
    """

    FLEET_READ = "fleet:read"
    FLEET_WRITE = "fleet:write"
    ARTICLES_READ = "articles:read"
    ARTICLES_WRITE = "articles:write"
    LOAD_LISTS_READ = "load_lists:read"
    LOAD_LISTS_WRITE = "load_lists:write"
    PLANS_READ = "plans:read"
    PLANS_WRITE = "plans:write"


class PrincipalKind(StrEnum):
    """Who authenticated: a person's account or a machine client's API key."""

    USER = "user"
    KEY = "key"


#: The roles of every API key: the office functions that prepare data and plans, on every site
#: of the tenant. The scope is what limits a key. A key holds no administrator role (it never
#: manages keys or accounts) and none of the people's functions at the dock (loader, driver,
#: dock manager, QHSE), so it can never sign or approve in their place (ADR-0051).
KEY_ROLES: Final = frozenset({(Role.PLANNER, None), (Role.DATA_MANAGER, None)})


@dataclass(frozen=True)
class Principal:
    """An authenticated account or API key and what it may do.

    Attributes:
        subject_id: The account or the API key.
        tenant_id: Its tenant; every query of the request is limited to it.
        roles: ``(role, site)`` pairs; ``site`` is ``None`` for every site of the tenant.
        kind: An account (``user``) or an API key (``key``).
        scopes: The scopes of an API key; empty for an account.
    """

    subject_id: uuid.UUID
    tenant_id: uuid.UUID
    roles: frozenset[tuple[Role, uuid.UUID | None]]
    kind: PrincipalKind  # required: every authenticator must say what it produced
    scopes: frozenset[Scope] = field(default_factory=frozenset)

    @property
    def actor(self) -> str:
        """The audit actor of this principal: ``user:<id>`` or ``key:<id>``, never a name."""
        return f"{self.kind.value}:{self.subject_id}"

    def has(self, allowed: frozenset[Role], site_id: uuid.UUID | None = None, *,
            tenant_wide: bool = False) -> bool:  # fmt: skip
        """True if the principal holds one of ``allowed`` where it is needed.

        With ``tenant_wide``, only a role on every site counts (account management: a site
        administrator must not grant itself more). Otherwise, without a site (a request about
        no particular site) a role on any site counts; with a site, only a role on that site or
        on every site.
        """
        if tenant_wide:
            return any(role in allowed and site is None for role, site in self.roles)
        return any(role in allowed and (site_id is None or site in (None, site_id))
                   for role, site in self.roles)  # fmt: skip


def allows(principal: Principal, roles: frozenset[Role], *, tenant_wide: bool = False,
           scope: Scope | None = None) -> bool:  # fmt: skip
    """True if ``principal`` may use a route guarded by ``roles`` and ``scope`` (SE-02, IN-01).

    An account needs one of the roles; the scope does not matter to it. An API key needs the
    roles too, and in addition the route must declare a scope that the key holds: a route
    without a scope is closed to every key (deny by default, threat T21).

    Example:
        >>> key = Principal(uuid.uuid4(), uuid.uuid4(), KEY_ROLES, PrincipalKind.KEY,
        ...                 frozenset({Scope.PLANS_READ}))
        >>> allows(key, frozenset({Role.PLANNER}), scope=Scope.PLANS_READ)
        True
        >>> allows(key, frozenset({Role.PLANNER}), scope=Scope.PLANS_WRITE)
        False
    """
    if not principal.has(roles, tenant_wide=tenant_wide):
        return False
    if principal.kind is PrincipalKind.USER:
        return True
    return scope is not None and scope in principal.scopes
