"""Single sign-on with a tenant's SAML 2.0 identity provider (P2.24; IN-10, SE-02, PD-01).

The flow of ADR-0055, against the database:

1. :meth:`SamlService.start` stores a login request (hashes of the state and of the
   AuthnRequest ID, the PKCE challenge, 10 minutes) and returns the provider's sign-in URL
   with the request (HTTP-Redirect binding). The RelayState is the random part of the state.
2. The provider posts its answer to the assertion consumer service; :meth:`SamlService.answer`
   checks it (:func:`tlo_api.auth.saml.verify_response`), records the assertion ID against
   replay, maps the role attribute and stores a one-time code (2 minutes) with the account key
   and roles. It returns where to send the browser: the web app's callback with the code and
   the state, or with ``error=denied|invalid|busy``.
3. :meth:`SamlService.finish` deletes the request (one use, success or not), checks the code,
   its expiry, the PKCE verifier and that the provider is still enabled, then signs in through
   :class:`~tlo_api.auth.sso_accounts.SsoAccounts`.

The browser never holds the assertion after step 2, and a code is useless without the PKCE
verifier that only the browser that started the login has.

Configuration belongs to tenant-wide administrators (the routes check it). The provider's
metadata is pasted or read from a URL; from a URL it is read again at a start when older than
24 hours (one try per tenant every 10 minutes at most), keeping the stored values on failure.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import re
import secrets
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, Literal
from urllib.parse import urlencode, urlsplit

from cryptography import x509
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tlo_api.auth.errors import AuthError
from tlo_api.auth.oidc import OidcClient, ProviderError, RoleRule, digest, map_roles, pkce_challenge
from tlo_api.auth.oidc_service import (
    LOGIN_TTL,
    MAX_OPEN_LOGINS,
    ConfigError,
    OtherKindError,
    SsoNotSetUpError,
    SsoUnavailableError,
    StartedLogin,
)
from tlo_api.auth.principal import Principal
from tlo_api.auth.saml import (
    IdpMetadata,
    MetadataError,
    SamlDeniedError,
    SamlError,
    authn_request,
    parse_idp_metadata,
    redirect_url,
    saml_key,
    sp_metadata,
    verify_response,
)
from tlo_api.auth.service import LoginBusyError, LoginResult, TooManyAttemptsError
from tlo_api.auth.sso_accounts import (
    ACTOR,
    SsoAccounts,
    StartWindow,
    grants_from_json,
    grants_to_json,
    rules_from_json,
    rules_to_json,
)
from tlo_api.db.models import (
    OidcProviderRow,
    SamlAssertionIdRow,
    SamlLoginRow,
    SamlProviderRow,
    SiteRow,
)
from tlo_api.db.session import tenant_session

__all__ = [
    "CODE_TTL",
    "METADATA_MAX_AGE",
    "RELAY_PATTERN",
    "Certificate",
    "SamlConfig",
    "SamlService",
    "provider_kind",
]

_LOG: Final = logging.getLogger("tlo_api.auth")

#: How long the web app has to redeem the code of a checked answer.
CODE_TTL: Final = timedelta(minutes=2)
#: Metadata read from a URL is read again at a start when older than this.
METADATA_MAX_AGE: Final = timedelta(hours=24)
#: Wait between two refresh attempts of one tenant (seconds).
REFRESH_BACKOFF_S: Final = 600.0
#: The random part of a state, sent as RelayState: 32 random bytes, base64url.
RELAY_PATTERN: Final = r"^[A-Za-z0-9_-]{43}$"
_RELAY: Final = re.compile(RELAY_PATTERN)


def _one_kind(error: IntegrityError) -> bool:
    """Whether ``error`` comes from the one-provider-kind trigger ``tlo_sso_one_kind``."""
    diag = getattr(error.orig, "diag", None)
    return getattr(diag, "constraint_name", None) == "tlo_sso_one_kind"


@dataclass(frozen=True)
class Certificate:
    """What administrators see of a stored signing certificate."""

    sha256: str
    subject: str
    not_after: datetime


@dataclass(frozen=True)
class SamlConfig:
    """A tenant's SAML provider as administrators see and set it."""

    idp_entity_id: str
    sso_url: str
    certificates: tuple[Certificate, ...]
    metadata_url: str | None
    metadata_refreshed_at: datetime | None
    refresh_error: str | None
    role_attribute: str
    rules: tuple[RoleRule, ...]
    enabled: bool
    updated_at: datetime | None


def _certificate(der: bytes) -> Certificate:
    certificate = x509.load_der_x509_certificate(der)
    return Certificate(hashlib.sha256(der).hexdigest(), certificate.subject.rfc4514_string(),
                       certificate.not_valid_after_utc)  # fmt: skip


def _view(row: SamlProviderRow) -> SamlConfig:
    return SamlConfig(
        idp_entity_id=row.idp_entity_id, sso_url=row.sso_url,
        certificates=tuple(_certificate(der) for der in row.certificates),
        metadata_url=row.metadata_url, metadata_refreshed_at=row.metadata_refreshed_at,
        refresh_error=row.refresh_error, role_attribute=row.role_attribute,
        rules=rules_from_json(row.role_rules), enabled=row.enabled, updated_at=row.updated_at,
    )  # fmt: skip


def provider_kind(engine: Engine, tenant_id: uuid.UUID) -> Literal["oidc", "saml"] | None:
    """``"oidc"`` or ``"saml"``: the kind of the tenant's enabled provider; ``None`` if none."""
    with tenant_session(engine, tenant_id, "auth:sso-start") as session:
        if session.scalar(select(OidcProviderRow.enabled).where(
                OidcProviderRow.tenant_id == tenant_id)):  # fmt: skip
            return "oidc"
        if session.scalar(select(SamlProviderRow.enabled).where(
                SamlProviderRow.tenant_id == tenant_id)):  # fmt: skip
            return "saml"
    return None


class SamlService:
    """SAML logins and provider configuration; see the module docstring."""

    def __init__(self, engine: Engine, client: OidcClient, *, base_url: str | None,
                 redirect_uri: str | None, ttl_s: int, rate_per_min: int = 30,
                 max_concurrent: int = 4, budget_s: float = 12.0,
                 slots: threading.BoundedSemaphore | None = None) -> None:  # fmt: skip
        """Use ``engine`` (the API login) and ``client`` (outbound requests for metadata).

        Args:
            engine: Engine of the API login.
            client: Reads metadata URLs, with the rules of provider requests (T32).
            base_url: ``TLO_SAML_BASE_URL``, the API's public address; without it (or without
                ``redirect_uri``) SAML is off (:class:`SsoUnavailableError`).
            redirect_uri: The web app's callback address (``TLO_OIDC_REDIRECT_URI``).
            ttl_s: Lifetime of a session (s), as for local logins.
            rate_per_min: Login starts per tenant and minute.
            max_concurrent: Answers and callbacks handled at once.
            budget_s: Time a metadata refresh may take (s).
            slots: The sign-in slots shared with OpenID Connect (``TLO_MAX_CONCURRENT_LOGINS``
                counts both kinds); a new one of ``max_concurrent`` when ``None``.
        """
        self.engine, self.client = engine, client
        self.base_url, self.redirect_uri = base_url, redirect_uri
        self.budget_s = budget_s
        self.accounts = SsoAccounts(engine, ttl_s)
        self._starts = StartWindow(rate_per_min)
        self._slots = slots or threading.BoundedSemaphore(max_concurrent)
        self._refresh_lock = threading.Lock()
        self._refreshing: dict[uuid.UUID, float] = {}

    # --- addresses --------------------------------------------------------------------------

    def _base(self) -> str:
        if self.base_url is None or self.redirect_uri is None:
            raise SsoUnavailableError("SAML sign-in is not configured on this server")
        return self.base_url

    def entity_id(self, tenant_id: uuid.UUID) -> str:
        """TLO's entity ID for the tenant: the address of its metadata."""
        return f"{self._base()}/v1/auth/saml/metadata/{tenant_id}"

    def acs_url(self, tenant_id: uuid.UUID) -> str:
        """Where the tenant's provider posts its answers."""
        return f"{self._base()}/v1/auth/saml/acs/{tenant_id}"

    def metadata(self, tenant_id: uuid.UUID) -> bytes:
        """TLO's service provider metadata for the tenant (no database access)."""
        return sp_metadata(entity_id=self.entity_id(tenant_id), acs_url=self.acs_url(tenant_id))

    def available(self) -> bool:
        """Whether SAML sign-in is configured on this server."""
        return self.base_url is not None and self.redirect_uri is not None

    # --- login ------------------------------------------------------------------------------

    def start(self, tenant_id: uuid.UUID, code_challenge: str) -> StartedLogin:
        """Store a login request and return the provider's sign-in URL.

        Raises:
            SsoUnavailableError: If SAML is not configured on the server.
            SsoNotSetUpError: If the tenant has no enabled SAML provider.
            TooManyAttemptsError: Above the tenant's starts per minute or open requests.
        """
        sp_entity, acs = self.entity_id(tenant_id), self.acs_url(tenant_id)
        if not self._starts.take(tenant_id):
            raise TooManyAttemptsError("too many login attempts, retry in a minute")
        with tenant_session(self.engine, tenant_id, "auth:sso-start") as session:
            provider = session.scalars(select(SamlProviderRow).where(
                SamlProviderRow.tenant_id == tenant_id)).first()  # fmt: skip
            if provider is None or not provider.enabled:
                raise SsoNotSetUpError("single sign-on is not set up for this company")
            sso_url, url, refreshed = (provider.sso_url, provider.metadata_url,
                                       provider.metadata_refreshed_at)  # fmt: skip
        now = datetime.now(UTC)
        if url is not None and (refreshed is None or now - refreshed > METADATA_MAX_AGE):
            sso_url = self._refresh(tenant_id, url) or sso_url
        relay = secrets.token_urlsafe(32)
        state = f"{tenant_id}.{relay}"
        request_id = "_" + secrets.token_hex(32)
        with tenant_session(self.engine, tenant_id, "auth:sso-start") as session:
            session.execute(delete(SamlLoginRow).where(
                SamlLoginRow.tenant_id == tenant_id, SamlLoginRow.expires_at <= now))  # fmt: skip
            open_count = session.scalar(select(func.count()).select_from(SamlLoginRow).where(
                SamlLoginRow.tenant_id == tenant_id))  # fmt: skip
            if (open_count or 0) >= MAX_OPEN_LOGINS:
                raise TooManyAttemptsError("too many open logins, retry in a few minutes")
            expires = now + LOGIN_TTL
            session.add(SamlLoginRow(
                id=uuid.uuid4(), tenant_id=tenant_id, state_hash=digest(state),
                request_id_hash=digest(request_id), code_challenge=code_challenge,
                expires_at=expires))  # fmt: skip
        request = authn_request(request_id=request_id, sp_entity_id=sp_entity, acs_url=acs,
                                destination=sso_url, now=now)  # fmt: skip
        return StartedLogin(redirect_url(sso_url, request, relay), state, expires)

    def _refresh(self, tenant_id: uuid.UUID, url: str) -> str | None:
        """Read the metadata again; the new sign-in URL, or ``None`` when nothing changed.

        One refresh per tenant at a time and one try every 10 minutes; a failure keeps the
        stored values and is shown to administrators (``refresh_error``), never to the person.
        """
        now_s = time.monotonic()
        with self._refresh_lock:
            last = self._refreshing.get(tenant_id)
            if last is not None and now_s - last < REFRESH_BACKOFF_S:
                return None
            self._refreshing[tenant_id] = now_s
            if len(self._refreshing) > 10_000:  # forget old tries: tenants are not unbounded
                for key in [k for k, t in self._refreshing.items() if now_s - t > 600]:
                    del self._refreshing[key]
        error: str | None = None
        fresh: IdpMetadata | None = None
        try:
            with self.client.deadline(self.budget_s):
                fresh = parse_idp_metadata(self.client.document(url, f"saml:{tenant_id}"),
                                           allow_http=self.client.allow_http)  # fmt: skip
        except ProviderError as failure:
            error = f"the metadata could not be read: {failure}"
        except MetadataError as failure:
            error = f"the metadata cannot be used: {failure}"
        with tenant_session(self.engine, tenant_id, "auth:saml-refresh") as session:
            row = session.scalars(select(SamlProviderRow).where(
                SamlProviderRow.tenant_id == tenant_id).with_for_update()).first()  # fmt: skip
            if row is None or row.metadata_url != url:
                return None
            if fresh is not None and fresh.entity_id != row.idp_entity_id:
                # Another provider at that address is an administrator's decision, not ours.
                fresh, error = None, "the metadata now names another entity ID; save it again"
            if fresh is None:
                _LOG.warning("saml metadata refresh failed", extra={"reason": "refresh_failed"})
                row.refresh_error = (error or "")[:200]
                return None
            row.sso_url, row.certificates = fresh.sso_url, list(fresh.certificates)
            row.metadata_refreshed_at, row.refresh_error = datetime.now(UTC), None
            return fresh.sso_url

    def _back(self, **query: str) -> str:
        uri = self.redirect_uri or ""
        return f"{uri}{'&' if urlsplit(uri).query else '?'}{urlencode(query)}"

    def answer(self, tenant_id: uuid.UUID, saml_response: str | None,
               relay_state: str | None) -> str:  # fmt: skip
        """Check the provider's answer; where to send the browser next (never raises for it).

        Returns:
            The web app's callback with ``code`` and ``state``, or with ``error``:
            ``denied`` (the provider answered with a failure status: not allowed, failed
            authentication or its own error; never shown as a cancel), ``busy`` (too
            many at once: try again), ``invalid`` (anything else; the reason goes to the log).

        Raises:
            SsoUnavailableError: If SAML is not configured on the server.
        """
        sp_entity, acs = self.entity_id(tenant_id), self.acs_url(tenant_id)
        if relay_state is None or not _RELAY.fullmatch(relay_state) or not saml_response:
            _LOG.info("sso refused", extra={"reason": "bad_post"})
            return self._back(error="invalid")
        state = f"{tenant_id}.{relay_state}"
        try:
            data = base64.b64decode("".join(saml_response.split()), validate=True)
        except (binascii.Error, ValueError):
            _LOG.info("sso refused", extra={"reason": "not_base64"})
            return self._back(error="invalid", state=state)
        # The cheap indexed lookup first: posts for no open login never take one of the sign-in
        # slots every tenant shares, so garbage cannot make real answers "busy" (T34).
        if not self._open(tenant_id, state):
            _LOG.info("sso refused", extra={"reason": "unknown_state"})
            return self._back(error="invalid", state=state)
        if not self._slots.acquire(blocking=False):
            return self._back(error="busy", state=state)
        try:
            code = self._answer(tenant_id, state, data, sp_entity, acs)
        except SamlDeniedError:
            _LOG.info("sso refused", extra={"reason": "denied_by_provider"})
            return self._back(error="denied", state=state)
        except SamlError as error:
            _LOG.info("sso refused", extra={"reason": error.code})
            return self._back(error="invalid", state=state)
        finally:
            self._slots.release()
        return self._back(code=code, state=state)

    def _open(self, tenant_id: uuid.UUID, state: str) -> bool:
        """Whether a login waits for an answer under ``state`` (no lock taken)."""
        with tenant_session(self.engine, tenant_id, ACTOR) as session:
            return session.scalar(select(SamlLoginRow.id).where(
                SamlLoginRow.tenant_id == tenant_id, SamlLoginRow.state_hash == digest(state),
                SamlLoginRow.code_hash.is_(None))) is not None  # fmt: skip

    def _answer(self, tenant_id: uuid.UUID, state: str, data: bytes, sp_entity: str,
                acs: str) -> str:  # fmt: skip
        """The one-time code of a checked answer (raises :class:`SamlError` otherwise).

        A refused answer ends the login: the request is deleted in a transaction that commits,
        and only then is the refusal raised (raising inside it would roll the delete back).
        """
        now = datetime.now(UTC)
        failure: SamlError | None = None
        code = ""
        with tenant_session(self.engine, tenant_id, ACTOR) as session:
            # Answered logins nobody redeemed keep an account key: never past their expiry.
            session.execute(delete(SamlLoginRow).where(
                SamlLoginRow.tenant_id == tenant_id, SamlLoginRow.expires_at <= now))  # fmt: skip
            request = session.scalars(select(SamlLoginRow).where(
                SamlLoginRow.tenant_id == tenant_id, SamlLoginRow.state_hash == digest(state),
                SamlLoginRow.code_hash.is_(None)).with_for_update()).first()  # fmt: skip
            if request is None:
                raise SamlError("unknown_state")  # nothing to end
            provider = session.scalars(select(SamlProviderRow).where(
                SamlProviderRow.tenant_id == tenant_id)).first()  # fmt: skip
            try:
                code = self._checked(session, request, provider, data, sp_entity, acs, now)
            except SamlError as error:
                session.delete(request)  # a refused answer ends the login: start again
                failure = error
        if failure is not None:
            raise failure
        return code

    def _checked(self, session: Session, request: SamlLoginRow,
                 provider: SamlProviderRow | None, data: bytes, sp_entity: str, acs: str,
                 now: datetime) -> str:  # fmt: skip
        """Check the answer, record its assertion ID and store the one-time code on ``request``."""
        if request.expires_at <= now:
            raise SamlError("expired")
        if provider is None or not provider.enabled:
            raise SamlError("not_set_up")
        idp = IdpMetadata(provider.idp_entity_id, provider.sso_url, tuple(provider.certificates))
        assertion = verify_response(data, idp=idp, sp_entity_id=sp_entity, acs_url=acs,
                                    request_id_hash=request.request_id_hash, now=now)  # fmt: skip
        tenant_id = request.tenant_id
        session.execute(delete(SamlAssertionIdRow).where(
            SamlAssertionIdRow.tenant_id == tenant_id,
            SamlAssertionIdRow.expires_at <= now))  # fmt: skip
        recorded = session.execute(insert(SamlAssertionIdRow).values(
            id=uuid.uuid4(), tenant_id=tenant_id, id_hash=digest(assertion.assertion_id),
            expires_at=assertion.valid_until).on_conflict_do_nothing(
            index_elements=["tenant_id", "id_hash"]).returning(
            SamlAssertionIdRow.id)).first()  # fmt: skip
        if recorded is None:
            raise SamlError("replayed")
        values = assertion.attributes.get(provider.role_attribute, [])
        grants = map_roles(values, rules_from_json(provider.role_rules))
        code = secrets.token_urlsafe(32)
        request.code_hash, request.code_expires_at = digest(code), now + CODE_TTL
        request.sso_key = saml_key(provider.idp_entity_id, assertion.name_id)
        request.idp_entity_hash = digest(provider.idp_entity_id)
        request.grants = grants_to_json(grants)
        return code

    def finish(self, state: str, code: str, verifier: str) -> LoginResult:
        """Complete a login with the code of a checked answer and open a session.

        Raises:
            AuthError: For every refusal (one message; the reason goes to the log).
            NoRoleError: If no rule maps the person to a role.
            LoginBusyError: When too many callbacks run at once.
            SsoUnavailableError: If SAML is not configured on the server.
        """
        self._base()
        tenant_part, _, random_part = state.partition(".")
        try:
            tenant_id = uuid.UUID(tenant_part)
        except ValueError:
            raise AuthError("invalid sign-in") from None
        if not _RELAY.fullmatch(random_part):
            raise AuthError("invalid sign-in")
        if not self._slots.acquire(blocking=False):
            raise LoginBusyError("too many logins at once, retry shortly")
        try:
            return self._finish(tenant_id, state, code, verifier)
        finally:
            self._slots.release()

    def _finish(self, tenant_id: uuid.UUID, state: str, code: str, verifier: str
                ) -> LoginResult:  # fmt: skip
        now = datetime.now(UTC)
        refuse = SsoAccounts.refuse
        with tenant_session(self.engine, tenant_id, ACTOR) as session:
            request = session.execute(delete(SamlLoginRow).where(
                SamlLoginRow.tenant_id == tenant_id,
                SamlLoginRow.state_hash == digest(state)).returning(
                SamlLoginRow.code_hash, SamlLoginRow.code_expires_at,
                SamlLoginRow.code_challenge, SamlLoginRow.sso_key, SamlLoginRow.grants,
                SamlLoginRow.idp_entity_hash)).first()  # fmt: skip
            provider = session.execute(select(SamlProviderRow.enabled,
                                              SamlProviderRow.idp_entity_id).where(
                SamlProviderRow.tenant_id == tenant_id)).first()  # fmt: skip
        # The request is gone now, whatever happens next: a state works once.
        if request is None:
            raise refuse("unknown_state")
        code_hash, code_expires, challenge, key, grants, entity_hash = request
        if code_hash is None or code_expires is None or key is None or grants is None:
            raise refuse("no_answer")
        if not secrets.compare_digest(digest(code), code_hash):
            raise refuse("code_mismatch")
        if code_expires <= now:
            raise refuse("expired")
        if not secrets.compare_digest(pkce_challenge(verifier), challenge):
            raise refuse("pkce_mismatch")
        # The provider must still be enabled and the same one that answered: an administrator
        # who replaced it in the meantime has withdrawn its answers (ADR-0055).
        if provider is None or not provider.enabled:
            raise refuse("not_set_up")
        if entity_hash is None or not secrets.compare_digest(
                digest(provider.idp_entity_id), entity_hash):  # fmt: skip
            raise refuse("provider_changed")
        return self.accounts.sign_in(tenant_id, key, grants_from_json(grants), now)

    # --- configuration ----------------------------------------------------------------------

    def get_config(self, principal: Principal) -> SamlConfig | None:
        """The tenant's SAML provider, or ``None``."""
        with tenant_session(self.engine, principal.tenant_id, principal.actor) as session:
            row = session.scalars(select(SamlProviderRow).where(
                SamlProviderRow.tenant_id == principal.tenant_id)).first()  # fmt: skip
            return None if row is None else _view(row)

    def _read_metadata(self, tenant_id: uuid.UUID, xml: bytes | None, url: str | None
                       ) -> IdpMetadata | None:  # fmt: skip
        if url is not None:
            try:
                self.client.check_address(url)
                with self.client.deadline(self.budget_s):
                    xml = self.client.document(url, f"saml:{tenant_id}")
            except ProviderError as error:
                raise ConfigError("metadata_url", str(error)) from None
        if xml is None:
            return None
        try:
            return parse_idp_metadata(xml, allow_http=self.client.allow_http)
        except MetadataError as error:
            raise ConfigError("metadata_url" if url else "metadata_xml", str(error)) from None

    def put_config(self, principal: Principal, *, metadata_xml: bytes | None,
                   metadata_url: str | None, role_attribute: str, rules: tuple[RoleRule, ...],
                   enabled: bool) -> SamlConfig:  # fmt: skip
        """Create or replace the tenant's SAML provider (audited).

        Args:
            principal: A tenant-wide administrator (the route checks it).
            metadata_xml: The provider's metadata, pasted.
            metadata_url: Where to read it (now, and again every 24 hours).
            role_attribute: The attribute whose values the rules match (exact name).
            rules: Which values grant which role.
            enabled: Whether people may sign in with it.

            Without ``metadata_xml`` and ``metadata_url`` the stored metadata is kept.

        Raises:
            ConfigError: If the metadata cannot be read or used, none is stored yet, or a
                rule names an unknown site.
            OtherKindError: If the tenant has an OpenID Connect provider.
        """
        tenant_id = principal.tenant_id
        fresh = self._read_metadata(tenant_id, metadata_xml, metadata_url)
        with tenant_session(self.engine, tenant_id, principal.actor) as session:
            sites = {r.site_id for r in rules if r.site_id is not None}
            if sites:
                known = set(session.scalars(select(SiteRow.id).where(
                    SiteRow.tenant_id == tenant_id, SiteRow.id.in_(sites))))  # fmt: skip
                if sites - known:
                    raise ConfigError("rules", "a rule names an unknown site")
            row = session.scalars(select(SamlProviderRow).where(
                SamlProviderRow.tenant_id == tenant_id).with_for_update()).first()  # fmt: skip
            if fresh is not None:  # new metadata withdraws the logins in progress
                session.execute(delete(SamlLoginRow).where(
                    SamlLoginRow.tenant_id == tenant_id))  # fmt: skip
            if row is None:
                if fresh is None:
                    raise ConfigError("metadata_xml", "give the provider's metadata")
                if session.scalar(select(OidcProviderRow.id).where(
                        OidcProviderRow.tenant_id == tenant_id)) is not None:  # fmt: skip
                    raise OtherKindError("the company signs in with OpenID Connect: remove "
                                         "that first")  # fmt: skip
                row = SamlProviderRow(id=uuid.uuid4(), tenant_id=tenant_id)
                session.add(row)
            if fresh is not None:
                row.idp_entity_id, row.sso_url = fresh.entity_id, fresh.sso_url
                row.certificates, row.metadata_url = list(fresh.certificates), metadata_url
                row.metadata_refreshed_at = datetime.now(UTC) if metadata_url else None
                row.refresh_error = None
            row.role_attribute, row.role_rules = role_attribute, rules_to_json(rules)
            row.enabled = enabled
            try:
                session.flush()
            except IntegrityError as error:  # tlo_sso_one_kind: an OIDC provider was saved now
                if _one_kind(error):
                    raise OtherKindError("the company signs in with OpenID Connect: remove "
                                         "that first") from None  # fmt: skip
                raise
            session.refresh(row)
            return _view(row)

    def delete_config(self, principal: Principal) -> bool:
        """Remove the tenant's SAML provider; ``False`` when there was none.

        Accounts created by single sign-on stay (with their roles) for the audit trail, but
        nobody can sign in to them any more; their sessions end as usual.
        """
        with tenant_session(self.engine, principal.tenant_id, principal.actor) as session:
            gone = session.execute(delete(SamlProviderRow).where(
                SamlProviderRow.tenant_id == principal.tenant_id).returning(
                SamlProviderRow.id)).first()  # fmt: skip
            session.execute(delete(SamlLoginRow).where(
                SamlLoginRow.tenant_id == principal.tenant_id))  # fmt: skip
            return gone is not None
