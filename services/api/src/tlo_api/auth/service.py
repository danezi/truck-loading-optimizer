"""Local accounts: login with lockout and throttling, bearer sessions, accounts (SE-02, PD-01).

- **Login.** Tenant, login and password. Unknown account, wrong password, inactive or locked
  account all give the same answer (no account enumeration); an unknown account still pays one
  password hash, so the hash, which dominates the time, is paid either way.
- **Lockout.** The account's ``login_attempts`` row is locked (``FOR UPDATE``) for the whole
  check, so concurrent guesses are counted one by one; ``max_failures`` wrong passwords in a row
  lock the account for ``lock_s`` seconds; when the lock has expired the count starts again.
  An inactive account counts nothing. Attempts are not audited (guessing is no change).
- **Throttling.** At most ``max_concurrent`` logins run at once (503 beyond: a flood cannot
  take every request slot), and at most ``rate_per_min`` attempts per tenant and minute (429).
  Per-client limits belong to the reverse proxy (the API keeps no client address).
- **Tokens.** ``<tenant id>.<32 random bytes, URL-safe>``: the tenant part selects the tenant
  session (row-level security), the whole token is the secret and only its SHA-256 is stored;
  a session expires after ``ttl_s`` seconds, is deleted at logout, and the account's expired
  sessions are purged at each login (PD-03).
- **API keys.** A token that starts with ``tlo_key_`` is checked by
  :class:`~tlo_api.auth.api_keys.ApiKeyService` (ADR-0051); every other token is a session.
- **Logs.** Login outcomes are logged with the account identifier (a UUID) only: never the
  login name, the password or a token.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import Engine, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tlo_api.auth.api_keys import ApiKeyService, is_api_key
from tlo_api.auth.errors import AuthError
from tlo_api.auth.passwords import hash_password, verify_password
from tlo_api.auth.principal import Grant, Principal, PrincipalKind, Role
from tlo_api.db.models import (
    CustomerRow,
    LoginAttemptRow,
    RoleAssignmentRow,
    SessionRow,
    SiteRow,
    UserRow,
)
from tlo_api.db.session import tenant_session

__all__ = ["AuthError", "AuthService", "LoginBusyError", "LoginResult", "LoginTakenError",
           "TooManyAttemptsError", "UnknownCustomerError", "UnknownSiteError", "create_user",
           "open_session"]  # fmt: skip

_LOG: Final = logging.getLogger("tlo_api.auth")


class LoginBusyError(Exception):
    """Raised when too many logins run at once (answered with 503)."""


class TooManyAttemptsError(Exception):
    """Raised when a tenant had too many login attempts in the last minute (answered 429)."""


class LoginTakenError(ValueError):
    """Raised when an account with this login exists already in the tenant."""


class UnknownSiteError(ValueError):
    """Raised when a role names a site the tenant does not have."""


class UnknownCustomerError(ValueError):
    """Raised when a role names a customer the tenant does not have (ADR-0056)."""


@dataclass(frozen=True)
class LoginResult:
    """A new session: the bearer token (shown once) and when it expires."""

    token: str
    expires_at: datetime
    user_id: uuid.UUID


def _digest(secret: str) -> str:
    """The stored form of a token: its SHA-256 in hex."""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def open_session(session: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, ttl_s: int,
                 now: datetime) -> LoginResult:  # fmt: skip
    """Open a bearer session for an account and purge its expired ones (PD-03).

    Used by the local login and by single sign-on (ADR-0054): both end in the same session.

    Args:
        session: A session of ``tenant_id``.
        tenant_id: The tenant of the account.
        user_id: The account.
        ttl_s: Lifetime of the session (s).
        now: The current time (UTC).

    Returns:
        The token (shown once), its expiry and the account.
    """
    session.execute(delete(SessionRow).where(
        SessionRow.tenant_id == tenant_id, SessionRow.user_id == user_id,
        SessionRow.expires_at <= now))  # fmt: skip
    token = f"{tenant_id}.{secrets.token_urlsafe(32)}"
    expires = now + timedelta(seconds=ttl_s)
    session.add(SessionRow(id=uuid.uuid4(), tenant_id=tenant_id, user_id=user_id,
                           token_hash=_digest(token), expires_at=expires))  # fmt: skip
    return LoginResult(token, expires, user_id)


def create_user(session: Session, tenant_id: uuid.UUID, login: str, password: str,
                roles: Sequence[Grant | tuple[Role, uuid.UUID | None]]) -> uuid.UUID:  # fmt: skip
    """Create an account with its roles inside a tenant session (audited; SE-02, PD-01).

    Args:
        session: A session of ``tenant_id`` (or the owner's, when provisioning).
        tenant_id: The tenant of the account.
        login: Login identifier, unique in the tenant.
        password: Password, 12 to 1024 characters (stored as a scrypt hash).
        roles: The grants (:class:`Grant`, or ``(role, site)`` for every customer); a site or
            customer ``None`` means every one of the tenant.

    Returns:
        The account identifier.

    Raises:
        ValueError: If the password is not acceptable.
        LoginTakenError: If the login exists already in the tenant.
        UnknownSiteError: If a role names a site the tenant does not have.
        UnknownCustomerError: If a role names a customer the tenant does not have.
    """
    taken = select(UserRow.id).where(UserRow.tenant_id == tenant_id, UserRow.login == login)
    if session.scalars(taken).first() is not None:
        raise LoginTakenError("this login is taken")
    grants = [Grant(*grant) for grant in roles]
    sites = {grant.site_id for grant in grants if grant.site_id is not None}
    if sites:
        query = select(SiteRow.id).where(SiteRow.tenant_id == tenant_id, SiteRow.id.in_(sites))
        if sites - set(session.scalars(query)):
            raise UnknownSiteError("a role names an unknown site")
    customers = {grant.customer_id for grant in grants if grant.customer_id is not None}
    if customers:
        query = select(CustomerRow.id).where(CustomerRow.tenant_id == tenant_id,
                                             CustomerRow.id.in_(customers))  # fmt: skip
        if customers - set(session.scalars(query)):
            raise UnknownCustomerError("a role names an unknown customer")
    user = UserRow(id=uuid.uuid4(), tenant_id=tenant_id, login=login,
                   password_hash=hash_password(password))  # fmt: skip
    session.add(user)
    try:
        session.flush()
    except IntegrityError:  # a concurrent request took the login first
        raise LoginTakenError("this login is taken") from None
    session.add(LoginAttemptRow(id=uuid.uuid4(), tenant_id=tenant_id, user_id=user.id))
    for grant in dict.fromkeys(grants):
        session.add(RoleAssignmentRow(id=uuid.uuid4(), tenant_id=tenant_id, user_id=user.id,
                                      role=grant.role.value, site_id=grant.site_id,
                                      customer_id=grant.customer_id))  # fmt: skip
    session.flush()
    return user.id


class AuthService:
    """Logins and sessions against the database."""

    def __init__(self, engine: Engine, *, ttl_s: int, max_failures: int, lock_s: int,
                 max_concurrent: int = 4, rate_per_min: int = 30) -> None:  # fmt: skip
        """Use ``engine`` (the API login) with the session, lockout and throttling limits."""
        self.engine, self.ttl_s = engine, ttl_s
        self.max_failures, self.lock_s = max_failures, lock_s
        self.rate_per_min = rate_per_min
        self._slots = threading.BoundedSemaphore(max_concurrent)
        self._attempts: defaultdict[uuid.UUID, deque[float]] = defaultdict(deque)
        self._attempts_lock = threading.Lock()
        # Computed now, so that the first unknown account does not pay two hashes.
        self._dummy_hash = hash_password(secrets.token_urlsafe(24))
        self.keys = ApiKeyService(engine)

    def _throttle(self, tenant_id: uuid.UUID) -> None:
        now = time.monotonic()
        with self._attempts_lock:
            window = self._attempts[tenant_id]
            while window and now - window[0] > 60:
                window.popleft()
            if len(window) >= self.rate_per_min:
                raise TooManyAttemptsError("too many login attempts, retry in a minute")
            window.append(now)
            # Logins are public and any tenant UUID is accepted before it is checked: forget
            # quiet tenants once many are kept, so made-up UUIDs cannot fill the memory.
            if len(self._attempts) > 10_000:
                for key in [k for k, w in self._attempts.items() if now - w[-1] > 60]:
                    del self._attempts[key]

    def login(self, tenant_id: uuid.UUID, login: str, password: str) -> LoginResult:
        """Open a session for valid credentials.

        Raises:
            AuthError: For every kind of refusal, with the same message.
            LoginBusyError: When too many logins run at once.
            TooManyAttemptsError: When the tenant had too many attempts in the last minute.
        """
        self._throttle(tenant_id)
        if not self._slots.acquire(blocking=False):
            raise LoginBusyError("too many logins at once, retry shortly")
        try:
            result, user_id = self._check(tenant_id, login, password)
        finally:
            self._slots.release()
        if result is None:
            _LOG.info("login refused", extra={"user": str(user_id)})
            raise AuthError("invalid credentials")
        _LOG.info("login", extra={"user": str(result.user_id)})
        return result

    def _check(self, tenant_id: uuid.UUID, login: str, password: str
               ) -> tuple[LoginResult | None, uuid.UUID | None]:  # fmt: skip
        now = datetime.now(UTC)
        with tenant_session(self.engine, tenant_id, "auth:login") as session:
            query = select(UserRow).where(UserRow.tenant_id == tenant_id, UserRow.login == login)
            user = session.scalars(query).first()
            if user is None or user.password_hash is None:
                # Unknown, or a single sign-on account (no password): the same refusal and
                # the same cost as a wrong password; nothing is counted.
                verify_password(password, self._dummy_hash)
                return None, None if user is None else user.id
            attempts = session.scalars(
                select(LoginAttemptRow)
                .where(LoginAttemptRow.tenant_id == tenant_id, LoginAttemptRow.user_id == user.id)
                .with_for_update()).one()  # fmt: skip
            if attempts.locked_until is not None and attempts.locked_until <= now:
                attempts.failed_logins, attempts.locked_until = 0, None  # the lock has expired
            locked = attempts.locked_until is not None
            valid = verify_password(password, user.password_hash)
            if valid and user.active and not locked:
                attempts.failed_logins = 0
                return open_session(session, tenant_id, user.id, self.ttl_s, now), user.id
            if not valid and user.active and not locked:
                attempts.failed_logins += 1
                if attempts.failed_logins >= self.max_failures:
                    attempts.locked_until = now + timedelta(seconds=self.lock_s)
            return None, user.id

    def authenticate(self, token: str) -> Principal:
        """The principal of a valid, unexpired session token or API key.

        Raises:
            AuthError: If the token or key is malformed, unknown, revoked or expired.
        """
        if is_api_key(token):
            return self.keys.authenticate(token)
        tenant_part, _, secret = token.partition(".")
        try:
            tenant_id = uuid.UUID(tenant_part)
        except ValueError:
            raise AuthError("invalid token") from None
        if not secret:
            raise AuthError("invalid token")
        with tenant_session(self.engine, tenant_id, "auth:token") as session:
            row = session.scalars(select(SessionRow).where(
                SessionRow.tenant_id == tenant_id, SessionRow.token_hash == _digest(token),
                SessionRow.expires_at > datetime.now(UTC))).first()  # fmt: skip
            if row is None:
                raise AuthError("invalid token")
            user = session.get(UserRow, row.user_id)
            if user is None or not user.active:
                raise AuthError("invalid token")
            assignments = session.scalars(select(RoleAssignmentRow).where(
                RoleAssignmentRow.tenant_id == tenant_id,
                RoleAssignmentRow.user_id == user.id)).all()  # fmt: skip
            grants = frozenset(Grant(Role(a.role), a.site_id, a.customer_id) for a in assignments)
            return Principal(
                subject_id=user.id, tenant_id=tenant_id, grants=grants, kind=PrincipalKind.USER
            )

    def logout(self, principal: Principal, token: str) -> None:
        """End the session of ``token``."""
        with tenant_session(self.engine, principal.tenant_id, principal.actor) as session:
            session.execute(delete(SessionRow).where(
                SessionRow.tenant_id == principal.tenant_id,
                SessionRow.token_hash == _digest(token)))  # fmt: skip

    def add_user(self, principal: Principal, login: str, password: str,
                 roles: Sequence[Grant]) -> uuid.UUID:  # fmt: skip
        """Create an account in the principal's tenant (the route requires a tenant-wide admin).

        Raises:
            ValueError: If the password is not acceptable.
            LoginTakenError: If the login is taken.
            UnknownSiteError: If a role names an unknown site.
            UnknownCustomerError: If a role names an unknown customer.
        """
        with tenant_session(self.engine, principal.tenant_id, principal.actor) as session:
            return create_user(session, principal.tenant_id, login, password, roles)
