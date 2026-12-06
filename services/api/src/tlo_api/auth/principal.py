"""Roles and the authenticated principal (SE-02; ADR-0028).

A :class:`Principal` is what any authenticator produces: today local accounts with bearer
tokens, from Phase 2 also OIDC or SAML (the routes only ever see a principal). Roles are given
per site or for every site of the tenant.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import StrEnum

__all__ = ["Principal", "Role"]


class Role(StrEnum):
    """The functions of the specification's user roles (§10.3); the database checks them too."""

    LOADER = "loader"
    DOCK_MANAGER = "dock_manager"
    PLANNER = "planner"
    QHSE = "qhse"
    DATA_MANAGER = "data_manager"
    ADMIN = "admin"
    DRIVER = "driver"


@dataclass(frozen=True)
class Principal:
    """An authenticated account and its roles.

    Attributes:
        user_id: The account.
        tenant_id: Its tenant; every query of the request is limited to it.
        roles: ``(role, site)`` pairs; ``site`` is ``None`` for every site of the tenant.
    """

    user_id: uuid.UUID
    tenant_id: uuid.UUID
    roles: frozenset[tuple[Role, uuid.UUID | None]]

    @property
    def actor(self) -> str:
        """The audit actor of this principal: an identifier, never a name."""
        return f"user:{self.user_id}"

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
