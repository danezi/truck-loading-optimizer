"""Single sign-on with a tenant's OpenID Connect provider (P2.23; IN-10, SE-02, PD-01).

The flow of ADR-0054, against the database:

1. :meth:`OidcService.start` stores a login request (hashes of state and nonce, the PKCE
   challenge, 10 minutes) and returns the provider's authorization URL.
2. :meth:`OidcService.finish` deletes the request (one use, success or not) and checks its
   expiry, the PKCE verifier and the ``iss`` of the answer. It redeems the code, checks the ID
   token, maps the claim to roles, creates or updates the account, replaces its roles and
   opens the same session as a local login.

A person without a mapped role gets no account and no session (:class:`NoRoleError`). If
that person had an account, its roles and sessions are deleted then. Every other refusal
is an :class:`~tlo_api.auth.errors.AuthError` with one message; the log gets a short reason
code, never a token, code, claim or name.

Configuration (:meth:`get_config`, :meth:`put_config`, :meth:`delete_config`) belongs to
tenant-wide administrators (the routes check it). Saving reads the provider's discovery
document once, so a wrong issuer is reported at once.
"""

from __future__ import annotations

import logging
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from sqlalchemy import Engine, delete, func, select
from sqlalchemy.exc import IntegrityError

from tlo_api.auth.errors import AuthError
from tlo_api.auth.oidc import (
    Discovery,
    OidcClient,
    OidcError,
    ProviderError,
    RoleRule,
    UnknownKeyError,
    authorization_url,
    claim_values,
    digest,
    map_roles,
    pkce_challenge,
    sso_key,
    verify_id_token,
)
from tlo_api.auth.principal import Principal, Role
from tlo_api.auth.secret_box import SecretBox, SecretBoxError
from tlo_api.auth.service import LoginBusyError, LoginResult, TooManyAttemptsError, open_session
from tlo_api.db.models import (
    OidcLoginRow,
    OidcProviderRow,
    RoleAssignmentRow,
    SessionRow,
    SiteRow,
    UserRow,
)
from tlo_api.db.session import tenant_session

__all__ = [
    "LOGIN_TTL",
    "MAX_OPEN_LOGINS",
    "ConfigError",
    "NoRoleError",
    "OidcService",
    "ProviderConfig",
    "ProviderDownError",
    "SsoNotSetUpError",
    "SsoUnavailableError",
    "StartedLogin",
]

_LOG: Final = logging.getLogger("tlo_api.auth")

#: How long a started login may take at the provider.
LOGIN_TTL: Final = timedelta(minutes=10)
#: Open login requests a tenant may have (each start writes one).
MAX_OPEN_LOGINS: Final = 1000
#: The audit actor of single sign-on changes (accounts created, roles replaced).
ACTOR: Final = "auth:sso"

#: Roles with their site (``None``: every site).
type Grants = frozenset[tuple[Role, uuid.UUID | None]]


class SsoUnavailableError(Exception):
    """Single sign-on is not configured on this server (no ``TLO_OIDC_REDIRECT_URI``)."""


class SsoNotSetUpError(Exception):
    """The tenant has no enabled provider (or does not exist: the same answer)."""


class ProviderDownError(Exception):
    """The tenant's provider cannot be reached now."""


class NoRoleError(Exception):
    """The provider signed the person in, but no rule maps them to a TLO role (403)."""


class ConfigError(ValueError):
    """A provider configuration cannot be saved; ``field`` names the part at fault."""

    def __init__(self, field_name: str, message: str) -> None:
        """Name the field and the reason."""
        super().__init__(message)
        self.field = field_name


@dataclass(frozen=True)
class ProviderConfig:
    """A tenant's provider as administrators see and set it (never the secret itself)."""

    issuer: str
    client_id: str
    scopes: tuple[str, ...]
    role_claim: str
    rules: tuple[RoleRule, ...]
    enabled: bool = True
    has_client_secret: bool = False
    updated_at: datetime | None = None


@dataclass(frozen=True)
class StartedLogin:
    """Where to send the browser, the state it must keep, and until when it is valid."""

    authorization_url: str
    state: str
    expires_at: datetime


#: Tenants whose recent starts are kept before quiet ones are forgotten.
_MAX_WINDOWS: Final = 10_000


@dataclass
class _Window:
    """Login starts per tenant in the last minute."""

    rate_per_min: int
    lock: threading.Lock = field(default_factory=threading.Lock)
    seen: defaultdict[uuid.UUID, deque[float]] = field(default_factory=lambda: defaultdict(deque))

    def take(self, tenant_id: uuid.UUID) -> bool:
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


def _rules(raw: list[dict[str, Any]]) -> tuple[RoleRule, ...]:
    """The stored rules as :class:`RoleRule` (the database holds what the routes validated)."""
    return tuple(
        RoleRule(str(r["value"]), Role(r["role"]),
                 uuid.UUID(r["site_id"]) if r.get("site_id") else None)
        for r in raw
    )  # fmt: skip


def _view(row: OidcProviderRow) -> ProviderConfig:
    return ProviderConfig(issuer=row.issuer, client_id=row.client_id, scopes=tuple(row.scopes),
                          role_claim=row.role_claim, rules=_rules(row.role_rules),
                          enabled=row.enabled, has_client_secret=row.client_secret_enc is not None,
                          updated_at=row.updated_at)  # fmt: skip


class OidcService:
    """Single sign-on logins and provider configuration; see the module docstring."""

    def __init__(self, engine: Engine, client: OidcClient, *, redirect_uri: str | None,
                 secret_key: str | None, ttl_s: int, rate_per_min: int = 30,
                 max_concurrent: int = 4, budget_s: float = 12.0) -> None:  # fmt: skip
        """Use ``engine`` (the API login) and ``client``.

        Args:
            engine: Engine of the API login.
            client: The OpenID Connect client (outbound requests).
            redirect_uri: The web app's callback address (``TLO_OIDC_REDIRECT_URI``); without
                it single sign-on is off (:class:`SsoUnavailableError`).
            secret_key: ``TLO_OIDC_SECRET_KEY``; without it no client secret can be stored.
            ttl_s: Lifetime of a session (s), as for local logins.
            rate_per_min: Login starts per tenant and minute.
            max_concurrent: Callbacks handled at once (each makes outbound requests).
            budget_s: Time all provider requests of one start or callback may take (s).
        """
        self.engine, self.client, self.redirect_uri = engine, client, redirect_uri
        self.box = SecretBox(secret_key) if secret_key else None
        self.ttl_s, self.budget_s = ttl_s, budget_s
        self._starts = _Window(rate_per_min)
        self._slots = threading.BoundedSemaphore(max_concurrent)

    # --- login ------------------------------------------------------------------------------

    def _redirect(self) -> str:
        if self.redirect_uri is None:
            raise SsoUnavailableError("single sign-on is not configured on this server")
        return self.redirect_uri

    def start(self, tenant_id: uuid.UUID, code_challenge: str) -> StartedLogin:
        """Store a login request and return the provider's authorization URL.

        Raises:
            SsoUnavailableError: If single sign-on is not configured on the server.
            SsoNotSetUpError: If the tenant has no enabled provider.
            ProviderDownError: If the provider's discovery document cannot be read.
            TooManyAttemptsError: Above the tenant's starts per minute or open requests.
        """
        redirect_uri = self._redirect()
        if not self._starts.take(tenant_id):
            raise TooManyAttemptsError("too many login attempts, retry in a minute")
        with tenant_session(self.engine, tenant_id, "auth:sso-start") as session:
            provider = session.scalars(select(OidcProviderRow).where(
                OidcProviderRow.tenant_id == tenant_id)).first()  # fmt: skip
            if provider is None or not provider.enabled:
                raise SsoNotSetUpError("single sign-on is not set up for this company")
            issuer, client_id, scopes = provider.issuer, provider.client_id, provider.scopes
        try:
            with self.client.deadline(self.budget_s):
                discovery = self.client.discover(issuer, f"oidc:{tenant_id}")
        except ProviderError as error:
            _LOG.warning("sso start failed", extra={"reason": error.code})
            raise ProviderDownError("the identity provider cannot be reached") from None
        now = datetime.now(UTC)
        state = f"{tenant_id}.{secrets.token_urlsafe(32)}"
        nonce = secrets.token_urlsafe(32)
        with tenant_session(self.engine, tenant_id, "auth:sso-start") as session:
            session.execute(delete(OidcLoginRow).where(
                OidcLoginRow.tenant_id == tenant_id, OidcLoginRow.expires_at <= now))  # fmt: skip
            open_count = session.scalar(select(func.count()).select_from(OidcLoginRow).where(
                OidcLoginRow.tenant_id == tenant_id))  # fmt: skip
            if (open_count or 0) >= MAX_OPEN_LOGINS:
                raise TooManyAttemptsError("too many open logins, retry in a few minutes")
            expires = now + LOGIN_TTL
            row = OidcLoginRow(id=uuid.uuid4(), tenant_id=tenant_id, state_hash=digest(state),
                               nonce_hash=digest(nonce), code_challenge=code_challenge,
                               expires_at=expires)  # fmt: skip
            session.add(row)
        url = authorization_url(discovery, client_id=client_id, redirect_uri=redirect_uri,
                                scopes=scopes, state=state, nonce=nonce,
                                challenge=code_challenge)  # fmt: skip
        return StartedLogin(url, state, expires)

    def finish(self, state: str, code: str, verifier: str, iss: str | None = None
               ) -> LoginResult:  # fmt: skip
        """Complete a login: check everything, then open a session.

        Raises:
            AuthError: For every refusal (one message; the reason goes to the log).
            NoRoleError: If no rule maps the person to a role.
            ProviderDownError: If the provider cannot be reached now (busy lookup, timeout,
                network, HTTP 5xx): the person may try again (503, not a refusal).
            LoginBusyError: When too many callbacks run at once.
            SsoUnavailableError: If single sign-on is not configured on the server.
        """
        redirect_uri = self._redirect()
        tenant_part, _, random_part = state.partition(".")
        try:
            tenant_id = uuid.UUID(tenant_part)
        except ValueError:
            raise AuthError("invalid sign-in") from None
        if not random_part:
            raise AuthError("invalid sign-in")
        if not self._slots.acquire(blocking=False):
            raise LoginBusyError("too many logins at once, retry shortly")
        try:
            with self.client.deadline(self.budget_s):
                return self._finish(tenant_id, state, code, verifier, iss, redirect_uri)
        except ProviderError as error:
            _LOG.warning("sso callback failed", extra={"reason": error.code})
            if error.transient:
                raise ProviderDownError("the identity provider cannot be reached") from None
            raise AuthError("invalid sign-in") from None
        except OidcError as error:
            _LOG.info("sso refused", extra={"reason": error.code})
            raise AuthError("invalid sign-in") from None
        finally:
            self._slots.release()

    def _refuse(self, reason: str) -> AuthError:
        _LOG.info("sso refused", extra={"reason": reason})
        return AuthError("invalid sign-in")

    def _finish(self, tenant_id: uuid.UUID, state: str, code: str, verifier: str,
                iss: str | None, redirect_uri: str) -> LoginResult:  # fmt: skip
        now = datetime.now(UTC)
        with tenant_session(self.engine, tenant_id, ACTOR) as session:
            request = session.execute(delete(OidcLoginRow).where(
                OidcLoginRow.tenant_id == tenant_id,
                OidcLoginRow.state_hash == digest(state)).returning(
                OidcLoginRow.nonce_hash, OidcLoginRow.code_challenge,
                OidcLoginRow.expires_at)).first()  # fmt: skip
            provider = session.scalars(select(OidcProviderRow).where(
                OidcProviderRow.tenant_id == tenant_id)).first()  # fmt: skip
            config = None if provider is None else (
                provider.issuer, provider.client_id, provider.client_secret_enc,
                provider.role_claim, _rules(provider.role_rules), provider.enabled)  # fmt: skip
        # The request is gone now, whatever happens next: a state works once.
        if request is None:
            raise self._refuse("unknown_state")
        nonce_hash, challenge, expires_at = request
        if expires_at <= now:
            raise self._refuse("expired")
        if config is None or not config[5]:
            raise self._refuse("not_set_up")
        issuer, client_id, sealed, role_claim, rules, _ = config
        if not secrets.compare_digest(pkce_challenge(verifier), challenge):
            raise self._refuse("pkce_mismatch")
        client_secret = None
        if sealed is not None:
            if self.box is None:
                raise self._refuse("secret_key_missing")
            try:
                client_secret = self.box.open(tenant_id, sealed)
            except SecretBoxError:
                raise self._refuse("secret_unreadable") from None
        owner = f"oidc:{tenant_id}"
        discovery = self.client.discover(issuer, owner)
        # RFC 9207: the answer came from another issuer, or lacks the iss the provider promised.
        if (iss is not None and iss != issuer) or (iss is None and discovery.iss_parameter):
            raise self._refuse("issuer_mismatch")
        id_token = self.client.redeem(discovery, client_id=client_id,
                                      client_secret=client_secret, code=code, verifier=verifier,
                                      redirect_uri=redirect_uri, owner=owner)  # fmt: skip
        claims = self._verified(discovery, id_token, client_id, nonce_hash, owner)
        grants = map_roles(claim_values(claims, role_claim), rules)
        return self._sign_in(tenant_id, sso_key(issuer, claims["sub"]), grants, now)

    def _verified(self, discovery: Discovery, id_token: str, client_id: str, nonce_hash: str,
                  owner: str) -> dict[str, Any]:  # fmt: skip
        keys = self.client.keys(discovery, owner)
        try:
            return verify_id_token(id_token, keys, issuer=discovery.issuer,
                                   client_id=client_id, nonce_hash=nonce_hash)  # fmt: skip
        except UnknownKeyError:
            # The provider may have rotated its keys: fetch them again (rate limited) once.
            keys = self.client.keys(discovery, owner, refresh=True)
            return verify_id_token(id_token, keys, issuer=discovery.issuer,
                                   client_id=client_id, nonce_hash=nonce_hash)  # fmt: skip

    def _sign_in(self, tenant_id: uuid.UUID, key: str, grants: Grants, now: datetime
                 ) -> LoginResult:  # fmt: skip
        for attempt in (1, 2):
            try:
                result = self._apply(tenant_id, key, grants, now)
            except IntegrityError:  # a parallel first login created the account: read it
                if attempt == 2:  # e.g. a local account holds the login: refuse, never a 500
                    raise self._refuse("account_conflict") from None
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
            sites = {site for _, site in grants if site is not None}
            if sites:  # a rule may name a site deleted since: that grant is dropped
                known = set(session.scalars(select(SiteRow.id).where(
                    SiteRow.tenant_id == tenant_id, SiteRow.id.in_(sites))))  # fmt: skip
                grants = frozenset(g for g in grants if g[1] is None or g[1] in known)
            if user is None and not grants:
                _LOG.info("sso refused", extra={"reason": "no_role"})
                return None
            if user is None:
                user = UserRow(id=uuid.uuid4(), tenant_id=tenant_id, login=f"sso.{key[:40]}",
                               password_hash=None, sso_key=key)  # fmt: skip
                session.add(user)
                session.flush()
            elif not user.active:
                raise self._refuse("inactive")
            current = session.scalars(select(RoleAssignmentRow).where(
                RoleAssignmentRow.tenant_id == tenant_id,
                RoleAssignmentRow.user_id == user.id)).all()  # fmt: skip
            for row in current:  # the directory decides: roles no rule grants now are removed
                if (Role(row.role), row.site_id) not in grants:
                    session.delete(row)
            held = {(Role(row.role), row.site_id) for row in current}
            for role, site in sorted(grants - held, key=lambda g: (g[0].value, str(g[1]))):
                session.add(RoleAssignmentRow(
                    id=uuid.uuid4(), tenant_id=tenant_id, user_id=user.id, role=role.value,
                    site_id=site))  # fmt: skip
            if not grants:
                session.execute(delete(SessionRow).where(
                    SessionRow.tenant_id == tenant_id, SessionRow.user_id == user.id))  # fmt: skip
                _LOG.info("sso refused", extra={"reason": "no_role", "user": str(user.id)})
                return None
            session.flush()
            result = open_session(session, tenant_id, user.id, self.ttl_s, now)
        _LOG.info("sso login", extra={"user": str(result.user_id)})
        return result

    # --- configuration ----------------------------------------------------------------------

    def get_config(self, principal: Principal) -> ProviderConfig | None:
        """The tenant's provider, or ``None``."""
        with tenant_session(self.engine, principal.tenant_id, principal.actor) as session:
            row = session.scalars(select(OidcProviderRow).where(
                OidcProviderRow.tenant_id == principal.tenant_id)).first()  # fmt: skip
            return None if row is None else _view(row)

    def put_config(self, principal: Principal, config: ProviderConfig, *,
                   client_secret: str | None, keep_secret: bool) -> ProviderConfig:  # fmt: skip
        """Create or replace the tenant's provider (audited, without the secret).

        Args:
            principal: A tenant-wide administrator (the route checks it).
            config: The new settings (``has_client_secret`` and ``updated_at`` are ignored).
            client_secret: A new secret, or ``None`` for none.
            keep_secret: Keep the stored secret (the request did not mention one).

        Raises:
            ConfigError: If a rule names an unknown site, a secret cannot be stored, or the
                provider's discovery document cannot be read or does not fit.
        """
        tenant_id = principal.tenant_id
        if client_secret is not None and self.box is None:
            raise ConfigError("client_secret", "client secrets cannot be stored: the server "
                              "has no TLO_OIDC_SECRET_KEY (use a public client)")  # fmt: skip
        try:
            self.client.check_address(config.issuer)
            self.client.discover(config.issuer, f"oidc:{tenant_id}", fresh=True)
        except ProviderError as error:
            raise ConfigError("issuer", str(error)) from None
        sealed = (self.box.seal(tenant_id, client_secret)
                  if client_secret is not None and self.box is not None else None)  # fmt: skip
        rules = [{"value": r.value, "role": r.role.value,
                  "site_id": None if r.site_id is None else str(r.site_id)}
                 for r in config.rules]  # fmt: skip
        with tenant_session(self.engine, tenant_id, principal.actor) as session:
            sites = {r.site_id for r in config.rules if r.site_id is not None}
            if sites:
                known = set(session.scalars(select(SiteRow.id).where(
                    SiteRow.tenant_id == tenant_id, SiteRow.id.in_(sites))))  # fmt: skip
                if sites - known:
                    raise ConfigError("rules", "a rule names an unknown site")
            row = session.scalars(select(OidcProviderRow).where(
                OidcProviderRow.tenant_id == tenant_id).with_for_update()).first()  # fmt: skip
            if row is None:
                row = OidcProviderRow(id=uuid.uuid4(), tenant_id=tenant_id)
                session.add(row)
            elif keep_secret:
                sealed = row.client_secret_enc
            if keep_secret and row.client_secret_enc is not None and self.box is None:
                raise ConfigError("client_secret", "the stored client secret cannot be kept: "
                                  "the server has no TLO_OIDC_SECRET_KEY")  # fmt: skip
            row.issuer, row.client_id = config.issuer, config.client_id
            row.client_secret_enc, row.scopes = sealed, list(config.scopes)
            row.role_claim, row.role_rules, row.enabled = config.role_claim, rules, config.enabled
            session.flush()
            session.refresh(row)
            return _view(row)

    def delete_config(self, principal: Principal) -> bool:
        """Remove the tenant's provider; ``False`` when there was none.

        Accounts created by single sign-on stay (with their roles) for the audit trail, but
        nobody can sign in to them any more; their sessions end as usual.
        """
        with tenant_session(self.engine, principal.tenant_id, principal.actor) as session:
            gone = session.execute(delete(OidcProviderRow).where(
                OidcProviderRow.tenant_id == principal.tenant_id).returning(
                OidcProviderRow.id)).first()  # fmt: skip
            session.execute(delete(OidcLoginRow).where(
                OidcLoginRow.tenant_id == principal.tenant_id))  # fmt: skip
            return gone is not None
