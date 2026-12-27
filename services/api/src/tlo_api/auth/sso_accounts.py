"""Accounts of single sign-on: create or update them and open a session (ADR-0054, ADR-0055).

Shared by both kinds of provider (OpenID Connect and SAML): once a provider's answer has been
checked, :class:`SsoAccounts` finds the account by its pseudonymous key, replaces its roles with
those the role rules grant now and opens the same session as a local login. A person without
a mapped role gets no account and no session (:class:`NoRoleError`); if that person had an
account, its roles and sessions are deleted then.

Also :class:`StartWindow`, the per-tenant rate limit of login starts.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final

from sqlalchemy import Engine, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tlo_api.auth.errors import AuthError
from tlo_api.auth.oidc import RoleRule
from tlo_api.auth.principal import Grant, Role
from tlo_api.auth.service import LoginResult, open_session
from tlo_api.db.models import CustomerRow, RoleAssignmentRow, SessionRow, SiteRow, UserRow
from tlo_api.db.session import tenant_session

__all__ = [
    "ACTOR",
    "Grants",
    "NoRoleError",
    "SsoAccounts",
    "StartWindow",
    "grants_from_json",
    "grants_to_json",
    "rules_from_json",
    "rules_to_json",
    "unknown_scope",
]

_LOG: Final = logging.getLogger("tlo_api.auth")

#: The audit actor of single sign-on changes (accounts created, roles replaced).
ACTOR: Final = "auth:sso"

#: Grants: roles with their site and customer (``None``: every one; ADR-0056).
type Grants = frozenset[Grant]

#: Tenants whose recent starts are kept before quiet ones are forgotten.
_MAX_WINDOWS: Final = 10_000


class NoRoleError(Exception):
    """The provider signed the person in, but no rule maps them to a TLO role (403)."""


@dataclass
class StartWindow:
    """Login starts per tenant in the last minute."""

    rate_per_min: int
    lock: threading.Lock = field(default_factory=threading.Lock)
    seen: defaultdict[uuid.UUID, deque[float]] = field(default_factory=lambda: defaultdict(deque))

    def take(self, tenant_id: uuid.UUID) -> bool:
        """Count a start; ``False`` when the tenant reached its starts of the last minute."""
        now = time.monotonic()
        with self.lock:
            window = self.seen[tenant_id]
            while window and now - window[0] > 60:
                window.popleft()
            if len(window) >= self.rate_per_min:
                return False
            window.append(now)
            # Starts are public and any UUID is accepted before the tenant is known: forget
            # quiet tenants once many are kept, so made-up UUIDs cannot fill the memory.
            if len(self.seen) > _MAX_WINDOWS:
                for key in [k for k, w in self.seen.items() if now - w[-1] > 60]:
                    del self.seen[key]
            return True


def rules_from_json(raw: Iterable[dict[str, Any]]) -> tuple[RoleRule, ...]:
    """The stored rules as :class:`RoleRule` (the database holds what the routes validated)."""
    return tuple(
        RoleRule(str(r["value"]), Role(r["role"]),
                 uuid.UUID(r["site_id"]) if r.get("site_id") else None,
                 uuid.UUID(r["customer_id"]) if r.get("customer_id") else None)
        for r in raw
    )  # fmt: skip


def rules_to_json(rules: Iterable[RoleRule]) -> list[dict[str, Any]]:
    """The rules as stored (JSONB)."""
    return [{"value": r.value, "role": r.role.value,
             "site_id": None if r.site_id is None else str(r.site_id),
             "customer_id": None if r.customer_id is None else str(r.customer_id)}
            for r in rules]  # fmt: skip


def unknown_scope(session: Session, tenant_id: uuid.UUID,
                  rules: Iterable[RoleRule]) -> str | None:  # fmt: skip
    """Why the rules cannot be saved (a site or customer the tenant does not have), or ``None``."""
    rules = list(rules)
    sites = {r.site_id for r in rules if r.site_id is not None}
    if sites and sites - set(session.scalars(select(SiteRow.id).where(
            SiteRow.tenant_id == tenant_id, SiteRow.id.in_(sites)))):  # fmt: skip
        return "a rule names an unknown site"
    customers = {r.customer_id for r in rules if r.customer_id is not None}
    if customers and customers - set(session.scalars(select(CustomerRow.id).where(
            CustomerRow.tenant_id == tenant_id, CustomerRow.id.in_(customers)))):  # fmt: skip
        return "a rule names an unknown customer"
    return None


def grants_to_json(grants: Grants) -> list[list[str | None]]:
    """Grants as stored between a SAML answer and the callback, in a stable order."""
    return sorted(([g.role.value, _text(g.site_id), _text(g.customer_id)] for g in grants),
                  key=lambda g: (g[0] or "", g[1] or "", g[2] or ""))  # fmt: skip


def _text(value: uuid.UUID | None) -> str | None:
    return None if value is None else str(value)


def _uuid(value: str | None) -> uuid.UUID | None:
    return None if value is None else uuid.UUID(value)


def grants_from_json(raw: Sequence[Sequence[str | None]]) -> Grants:
    """Stored grants back as :data:`Grants`.

    A grant stored before ADR-0056 has no customer (``[role, site]``): every customer, as it
    meant then.
    """
    return frozenset(Grant(Role(str(g[0])), _uuid(g[1]), _uuid(g[2]) if len(g) > 2 else None)
                     for g in raw)  # fmt: skip


class SsoAccounts:
    """Creates or updates single sign-on accounts and opens their sessions."""

    def __init__(self, engine: Engine, ttl_s: int) -> None:
        """Use ``engine`` (the API login); sessions last ``ttl_s`` seconds."""
        self.engine, self.ttl_s = engine, ttl_s

    @staticmethod
    def refuse(reason: str) -> AuthError:
        """The one refusal of every failed check; ``reason`` goes to the log only."""
        _LOG.info("sso refused", extra={"reason": reason})
        return AuthError("invalid sign-in")

    def sign_in(self, tenant_id: uuid.UUID, key: str, grants: Grants, now: datetime
                ) -> LoginResult:  # fmt: skip
        """Create or update the account of ``key``, replace its roles and open a session.

        Raises:
            NoRoleError: If no role is granted (the account, if any, loses roles and sessions).
            AuthError: If the account is deactivated or its login is held by another account.
        """
        for attempt in (1, 2):
            try:
                result = self._apply(tenant_id, key, grants, now)
            except IntegrityError:  # a parallel first login created the account: read it
                if attempt == 2:  # e.g. a local account holds the login: refuse, never a 500
                    raise self.refuse("account_conflict") from None
                continue
            if result is None:
                raise NoRoleError("no role is mapped for this account")
            return result
        raise AssertionError("unreachable")  # pragma: no cover

    def _apply(self, tenant_id: uuid.UUID, key: str, grants: Grants, now: datetime
               ) -> LoginResult | None:  # fmt: skip
        """Create or update the account and its roles; ``None`` when no role is mapped."""
        with tenant_session(self.engine, tenant_id, ACTOR) as session:
            user = session.scalars(select(UserRow).where(
                UserRow.tenant_id == tenant_id, UserRow.sso_key == key).with_for_update()
            ).first()  # fmt: skip
            sites = {g.site_id for g in grants if g.site_id is not None}
            if sites:  # a rule may name a site deleted since: that grant is dropped whole
                known = set(session.scalars(select(SiteRow.id).where(
                    SiteRow.tenant_id == tenant_id, SiteRow.id.in_(sites))))  # fmt: skip
                grants = frozenset(g for g in grants if g.site_id is None or g.site_id in known)
            customers = {g.customer_id for g in grants if g.customer_id is not None}
            if customers:  # never widened to every customer: an unknown one drops the grant
                known = set(session.scalars(select(CustomerRow.id).where(
                    CustomerRow.tenant_id == tenant_id,
                    CustomerRow.id.in_(customers))))  # fmt: skip
                grants = frozenset(g for g in grants
                                   if g.customer_id is None or g.customer_id in known)  # fmt: skip
            if user is None and not grants:
                _LOG.info("sso refused", extra={"reason": "no_role"})
                return None
            if user is None:
                user = UserRow(id=uuid.uuid4(), tenant_id=tenant_id, login=f"sso.{key[:40]}",
                               password_hash=None, sso_key=key)  # fmt: skip
                session.add(user)
                session.flush()
            elif not user.active:
                raise self.refuse("inactive")
            current = session.scalars(select(RoleAssignmentRow).where(
                RoleAssignmentRow.tenant_id == tenant_id,
                RoleAssignmentRow.user_id == user.id)).all()  # fmt: skip
            for row in current:  # the directory decides: roles no rule grants now are removed
                if Grant(Role(row.role), row.site_id, row.customer_id) not in grants:
                    session.delete(row)
            held = {Grant(Role(row.role), row.site_id, row.customer_id) for row in current}
            for g in sorted(grants - held, key=lambda g: (g.role.value, str(g.site_id),
                                                          str(g.customer_id))):  # fmt: skip
                session.add(RoleAssignmentRow(
                    id=uuid.uuid4(), tenant_id=tenant_id, user_id=user.id, role=g.role.value,
                    site_id=g.site_id, customer_id=g.customer_id))  # fmt: skip
            if not grants:
                session.execute(delete(SessionRow).where(
                    SessionRow.tenant_id == tenant_id, SessionRow.user_id == user.id))  # fmt: skip
                _LOG.info("sso refused", extra={"reason": "no_role", "user": str(user.id)})
                return None
            session.flush()
            result = open_session(session, tenant_id, user.id, self.ttl_s, now)
        _LOG.info("sso login", extra={"user": str(result.user_id)})
        return result
