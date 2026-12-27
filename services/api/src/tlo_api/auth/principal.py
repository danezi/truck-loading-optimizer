"""Roles, API key scopes and the authenticated principal (SE-02, SE-05; ADR-0028, ADR-0051).

A :class:`Principal` is what any authenticator produces: a local account with a bearer
session, or (since P2.18) an API key of a machine client; from Phase 2 also OIDC or SAML. The
routes only ever see a principal. A role is granted on one site or every site of the tenant,
and for one customer of the tenant or every customer (ADR-0056); an API key additionally
carries scopes, and reaches only the routes that declare one of them.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum, StrEnum
from typing import Final, NamedTuple

__all__ = [
    "ANY_CUSTOMER",
    "KEY_ROLES",
    "AnyCustomer",
    "Grant",
    "Principal",
    "PrincipalKind",
    "Role",
    "Scope",
    "Visibility",
    "allows",
    "visibility",
]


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
    CUSTOMERS_READ = "customers:read"
    CUSTOMERS_WRITE = "customers:write"


class PrincipalKind(StrEnum):
    """Who authenticated: a person's account or a machine client's API key."""

    USER = "user"
    KEY = "key"


class Grant(NamedTuple):
    """A role, on one site or every site, for one customer or every customer (SE-02, ADR-0056).

    Attributes:
        role: The function.
        site_id: The site; ``None`` for every site of the tenant.
        customer_id: The customer; ``None`` for every customer and for records without one.
            A grant for one customer never covers a record without a customer.
    """

    role: Role
    site_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None

    @property
    def unrestricted(self) -> bool:
        """True for a grant on every site and every customer (tenant-wide)."""
        return self.site_id is None and self.customer_id is None


class AnyCustomer(Enum):
    """The type of :data:`ANY_CUSTOMER`."""

    ANY = "any"


#: Passed to :meth:`Principal.has` when the check is not about a customer's records (route
#: guards, vehicles, articles). It must be written on purpose: the default asks for a grant on
#: every customer, so a forgotten argument refuses a restricted person (ADR-0056).
ANY_CUSTOMER: Final = AnyCustomer.ANY


#: The roles of every API key: the office functions that prepare data and plans, on every site
#: of the tenant. The scope is what limits a key. A key holds no administrator role (it never
#: manages keys or accounts) and none of the people's functions at the dock (loader, driver,
#: dock manager, QHSE), so it can never sign or approve in their place (ADR-0051).
KEY_ROLES: Final = frozenset({Grant(Role.PLANNER), Grant(Role.DATA_MANAGER)})


@dataclass(frozen=True)
class Principal:
    """An authenticated account or API key and what it may do.

    Attributes:
        subject_id: The account or the API key.
        tenant_id: Its tenant; every query of the request is limited to it.
        grants: The roles with their site and customer (:class:`Grant`).
        kind: An account (``user``) or an API key (``key``).
        scopes: The scopes of an API key; empty for an account.
    """

    subject_id: uuid.UUID
    tenant_id: uuid.UUID
    grants: frozenset[Grant]
    kind: PrincipalKind  # required: every authenticator must say what it produced
    scopes: frozenset[Scope] = field(default_factory=frozenset)

    @property
    def actor(self) -> str:
        """The audit actor of this principal: ``user:<id>`` or ``key:<id>``, never a name."""
        return f"{self.kind.value}:{self.subject_id}"

    def has(self, allowed: frozenset[Role], site_id: uuid.UUID | None = None,
            customer_id: uuid.UUID | AnyCustomer | None = None, *,
            tenant_wide: bool = False) -> bool:  # fmt: skip
        """True if one grant holds a role of ``allowed`` on the record's site and customer.

        Site and customer are checked in the same grant, never across grants (SE-02,
        ADR-0056). With ``tenant_wide``, only an unrestricted grant counts (account management:
        a restricted administrator must not grant itself more).

        Args:
            allowed: The roles the action accepts.
            site_id: The record's site; ``None`` when it has none (then a role on any site
                counts, as before ADR-0056).
            customer_id: The record's customer. ``None`` (the default) for a record without a
                customer, which only a grant on every customer covers; :data:`ANY_CUSTOMER`
                when the check is not about a customer's records.
            tenant_wide: Only a grant on every site and every customer counts.

        Example:
            >>> c = uuid.uuid4()
            >>> g = frozenset({Grant(Role.PLANNER, None, c)})
            >>> p = Principal(uuid.uuid4(), uuid.uuid4(), g, PrincipalKind.USER)
            >>> p.has(frozenset({Role.PLANNER}), None, c), p.has(frozenset({Role.PLANNER}))
            (True, False)
        """
        return any(grant.role in allowed and _covers(grant, site_id, customer_id, tenant_wide)
                   for grant in self.grants)  # fmt: skip


def _covers(grant: Grant, site_id: uuid.UUID | None,
            customer_id: uuid.UUID | AnyCustomer | None, tenant_wide: bool) -> bool:  # fmt: skip
    if tenant_wide:
        return grant.unrestricted
    if not (site_id is None or grant.site_id in (None, site_id)):
        return False
    if customer_id is ANY_CUSTOMER:
        return True
    return grant.customer_id is None or grant.customer_id == customer_id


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
    if not principal.has(roles, customer_id=ANY_CUSTOMER, tenant_wide=tenant_wide):
        return False
    if principal.kind is PrincipalKind.USER:
        return True
    return scope is not None and scope in principal.scopes


#: Which records a principal may list: ``None`` for all, else the ``(site, customer)`` pairs of
#: its grants, each ``None`` meaning "every" (see :func:`visibility`).
Visibility = frozenset[tuple[uuid.UUID | None, uuid.UUID | None]] | None


def visibility(principal: Principal, roles: frozenset[Role]) -> Visibility:
    """The scope a list of records is filtered to, from the grants holding one of ``roles``.

    ``None`` when one such grant is unrestricted (no filter). Otherwise the ``(site, customer)``
    pairs of those grants: a record is listed when one pair covers it, its site and its customer
    in the same pair, as :meth:`Principal.has` decides for one record (SE-02, ADR-0056). An empty
    set lists nothing.

    Example:
        >>> c = uuid.uuid4()
        >>> p = Principal(uuid.uuid4(), uuid.uuid4(), frozenset({Grant(Role.LOADER, None, c)}),
        ...               PrincipalKind.USER)
        >>> visibility(p, frozenset({Role.LOADER})) == {(None, c)}
        True
    """
    held = [grant for grant in principal.grants if grant.role in roles]
    if any(grant.unrestricted for grant in held):
        return None
    return frozenset((grant.site_id, grant.customer_id) for grant in held)
