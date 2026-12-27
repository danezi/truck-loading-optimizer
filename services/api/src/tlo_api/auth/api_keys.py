"""API keys of machine clients: create, list, rotate, revoke, authenticate (IN-01, SE-05; ADR-0051).

- **Format.** ``tlo_key_<tenant id, 32 hex>_<key id, 32 hex>_<secret, 43 base64url>``. The
  prefix tells keys from sessions (a session starts with a UUID, and ``t`` is no hex digit) and
  lets secret scanners find a leaked key. The tenant part opens the tenant session, so
  row-level security applies to the lookup; the key id is not secret and names the record.
- **Storage.** Only the SHA-256 of the whole key is stored (``token_hash``). A slow hash is not
  needed: 256 random bits cannot be guessed. The audit trigger drops the hash column.
- **Checks.** The record is read by ``(tenant, id)``, both public; the hashes are compared in
  constant time. Unknown tenant or id, wrong secret, revoked and expired all give the same
  :class:`AuthError`.
- **Life.** Every key expires (90 days by default, 365 at most). Rotation creates a new key
  and lets the old one live for an overlap (0 revokes it at once). Keys are never deleted.
- **Use.** ``last_used_at`` is written at most once an hour, in a table that is not audited.
  Refusals of a key are logged with its id only, never the key.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import Engine, func, or_, select, text, update
from sqlalchemy.orm import Session

from tlo_api.auth.errors import AuthError
from tlo_api.auth.principal import KEY_ROLES, Principal, PrincipalKind, Scope
from tlo_api.db.models import ApiKeyRow, ApiKeyUsageRow
from tlo_api.db.session import tenant_session

__all__ = ["DEFAULT_DAYS", "KEY_PREFIX", "MAX_ACTIVE", "MAX_DAYS", "MAX_OVERLAP_HOURS",
           "ApiKey", "ApiKeyService", "KeyLimitError", "KeyNotActiveError", "NewKey",
           "UnknownKeyError", "is_api_key", "parse_key"]  # fmt: skip

_LOG: Final = logging.getLogger("tlo_api.auth")

#: Every key starts with this; secret scanners look for it (``.gitleaks.toml``).
KEY_PREFIX: Final = "tlo_key_"
_KEY: Final = re.compile(r"tlo_key_([0-9a-f]{32})_([0-9a-f]{32})_([A-Za-z0-9_-]{43})")

#: Lifetime of a key in days when none is asked for, and the longest allowed.
DEFAULT_DAYS: Final = 90
MAX_DAYS: Final = 365
#: How long the old key stays valid after a rotation, at most (a week).
MAX_OVERLAP_HOURS: Final = 168
#: Active keys per tenant: enough for every system, few enough to review (threat T17).
MAX_ACTIVE: Final = 50
#: ``last_used_at`` is written at most this often per key.
_USAGE_INTERVAL: Final = timedelta(hours=1)


class KeyLimitError(Exception):
    """Raised when a tenant already has :data:`MAX_ACTIVE` active keys."""


class KeyNotActiveError(Exception):
    """Raised when a revoked or expired key is to be rotated."""


class UnknownKeyError(LookupError):
    """Raised when no key with this id exists in the tenant."""


@dataclass(frozen=True)
class ApiKey:
    """What an administrator sees of a key: never the key or its hash."""

    id: uuid.UUID
    name: str
    scopes: tuple[Scope, ...]
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    last_used_at: datetime | None
    rotated_from: uuid.UUID | None


@dataclass(frozen=True)
class NewKey:
    """A created key: ``token`` is shown once and never stored."""

    key: ApiKey
    token: str


def is_api_key(token: str) -> bool:
    """True if ``token`` is meant as an API key (it may still be invalid)."""
    return token.startswith(KEY_PREFIX)


def parse_key(token: str) -> tuple[uuid.UUID, uuid.UUID]:
    """The tenant and key ids of a well-formed key.

    Raises:
        AuthError: If ``token`` is not a well-formed key.
    """
    match = _KEY.fullmatch(token)
    if match is None:
        raise AuthError("invalid token")
    return uuid.UUID(hex=match[1]), uuid.UUID(hex=match[2])


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _view(row: ApiKeyRow, last_used: datetime | None) -> ApiKey:
    return ApiKey(id=row.id, name=row.name, scopes=tuple(Scope(s) for s in row.scopes),
                  created_at=row.created_at, expires_at=row.expires_at,
                  revoked_at=row.revoked_at, last_used_at=last_used,
                  rotated_from=row.rotated_from)  # fmt: skip


class ApiKeyService:
    """API keys against the database; ``clock`` gives the current time (tests inject it)."""

    def __init__(self, engine: Engine, clock: Callable[[], datetime] | None = None) -> None:
        """Use ``engine`` (the API login) and ``clock`` (UTC now by default)."""
        self.engine = engine
        self.clock = clock or (lambda: datetime.now(UTC))

    def _insert(self, session: Session, tenant_id: uuid.UUID, name: str,
                scopes: Iterable[Scope], expires_at: datetime,
                rotated_from: uuid.UUID | None) -> NewKey:  # fmt: skip
        now = self.clock()
        # One key change per tenant at a time, so that parallel requests cannot pass the limit
        # together (count, then insert; threat T17).
        session.execute(text("SELECT pg_advisory_xact_lock(hashtext('tlo_api_keys:' || :t))"),
                        {"t": str(tenant_id)})  # fmt: skip
        counted = select(func.count()).select_from(ApiKeyRow).where(
            ApiKeyRow.tenant_id == tenant_id, ApiKeyRow.revoked_at.is_(None),
            ApiKeyRow.expires_at > now)  # fmt: skip
        if rotated_from is not None:  # the key being replaced does not count against the limit
            counted = counted.where(ApiKeyRow.id != rotated_from)
        if (session.scalar(counted) or 0) >= MAX_ACTIVE:
            raise KeyLimitError(f"a tenant may have at most {MAX_ACTIVE} active keys")
        key_id = uuid.uuid4()
        token = f"{KEY_PREFIX}{tenant_id.hex}_{key_id.hex}_{secrets.token_urlsafe(32)}"
        ordered = sorted({Scope(s) for s in scopes})
        # ``created_at`` comes from the same clock as every other time of the key, so that the
        # database checks (expiry after creation, at most 366 days) compare like with like.
        row = ApiKeyRow(id=key_id, tenant_id=tenant_id, name=name,
                        scopes=[s.value for s in ordered], token_hash=_digest(token),
                        created_at=now, expires_at=expires_at,
                        rotated_from=rotated_from)  # fmt: skip
        session.add(row)
        session.flush()
        session.add(ApiKeyUsageRow(id=uuid.uuid4(), tenant_id=tenant_id, key_id=key_id))
        session.flush()
        session.refresh(row)
        return NewKey(_view(row, None), token)

    def create(self, principal: Principal, name: str, scopes: Iterable[Scope],
               days: int = DEFAULT_DAYS) -> NewKey:  # fmt: skip
        """Create a key in the administrator's tenant (audited); the token is shown once.

        Args:
            principal: A tenant-wide administrator (the route checks it).
            name: A system label such as "SAP ERP production", never a person's name.
            scopes: What the key may do (at least one).
            days: Lifetime, 1 to :data:`MAX_DAYS`.

        Raises:
            ValueError: If ``days`` or ``scopes`` are out of range.
            KeyLimitError: If the tenant has :data:`MAX_ACTIVE` active keys.
        """
        wanted = set(scopes)
        if not 1 <= days <= MAX_DAYS or not wanted:
            raise ValueError("a key needs 1 to 365 days and at least one scope")
        with tenant_session(self.engine, principal.tenant_id, principal.actor) as session:
            return self._insert(session, principal.tenant_id, name, wanted,
                                self.clock() + timedelta(days=days), None)  # fmt: skip

    def list(self, principal: Principal, *, limit: int, offset: int) -> list[ApiKey]:
        """The tenant's keys, newest first, with their last use (never the token or hash)."""
        with tenant_session(self.engine, principal.tenant_id, principal.actor) as session:
            rows = session.execute(
                select(ApiKeyRow, ApiKeyUsageRow.last_used_at)
                .outerjoin(ApiKeyUsageRow, (ApiKeyUsageRow.tenant_id == ApiKeyRow.tenant_id)
                           & (ApiKeyUsageRow.key_id == ApiKeyRow.id))
                .where(ApiKeyRow.tenant_id == principal.tenant_id)
                .order_by(ApiKeyRow.created_at.desc(), ApiKeyRow.id)
                .limit(limit).offset(offset)).all()  # fmt: skip
            return [_view(row, used) for row, used in rows]

    def _get(self, session: Session, tenant_id: uuid.UUID, key_id: uuid.UUID) -> ApiKeyRow:
        query = select(ApiKeyRow).where(ApiKeyRow.tenant_id == tenant_id, ApiKeyRow.id == key_id)
        row = session.scalars(query.with_for_update()).first()
        if row is None:
            raise UnknownKeyError("no such key")
        return row

    def rotate(self, principal: Principal, key_id: uuid.UUID, overlap_hours: int = 24) -> NewKey:
        """Replace a key: a new one with the same name, scopes and lifetime (audited).

        The old key stays valid for ``overlap_hours`` (never longer than it had left), so that
        the client can switch without downtime; ``0`` revokes it at once. A key is replaced
        once: rotating a key that already has a successor is refused.

        Raises:
            ValueError: If ``overlap_hours`` is out of range.
            UnknownKeyError: If the tenant has no such key.
            KeyNotActiveError: If the key is revoked, expired or already rotated.
            KeyLimitError: If the tenant has :data:`MAX_ACTIVE` other active keys.
        """
        if not 0 <= overlap_hours <= MAX_OVERLAP_HOURS:
            raise ValueError("the overlap is 0 to 168 hours")
        now = self.clock()
        with tenant_session(self.engine, principal.tenant_id, principal.actor) as session:
            old = self._get(session, principal.tenant_id, key_id)
            if old.revoked_at is not None or old.expires_at <= now:
                raise KeyNotActiveError("only an active key can be rotated")
            successor = select(ApiKeyRow.id).where(ApiKeyRow.tenant_id == principal.tenant_id,
                                                   ApiKeyRow.rotated_from == old.id)  # fmt: skip
            if session.scalars(successor).first() is not None:
                raise KeyNotActiveError("this key was rotated already; rotate its successor")
            lifetime = old.expires_at - old.created_at
            if overlap_hours == 0:
                old.revoked_at = now
            else:
                old.expires_at = min(old.expires_at, now + timedelta(hours=overlap_hours))
            session.flush()
            return self._insert(session, principal.tenant_id, old.name,
                                (Scope(s) for s in old.scopes),
                                now + min(lifetime, timedelta(days=MAX_DAYS)), old.id)  # fmt: skip

    def revoke(self, principal: Principal, key_id: uuid.UUID) -> None:
        """Revoke a key at once (audited); revoking it again changes nothing.

        Raises:
            UnknownKeyError: If the tenant has no such key.
        """
        with tenant_session(self.engine, principal.tenant_id, principal.actor) as session:
            row = self._get(session, principal.tenant_id, key_id)
            if row.revoked_at is None:
                row.revoked_at = self.clock()

    def authenticate(self, token: str) -> Principal:
        """The principal of a valid, active key.

        Raises:
            AuthError: For a malformed, unknown, wrong, revoked or expired key, all alike.
        """
        tenant_id, key_id = parse_key(token)
        now = self.clock()
        with tenant_session(self.engine, tenant_id, f"key:{key_id}") as session:
            row = session.get(ApiKeyRow, key_id)
            valid = (row is not None and row.tenant_id == tenant_id
                     and hmac.compare_digest(row.token_hash, _digest(token))
                     and row.revoked_at is None and row.expires_at > now)  # fmt: skip
            if not valid or row is None:
                _LOG.info("api key refused", extra={"actor": f"key:{key_id}"})
                raise AuthError("invalid token")
            session.execute(update(ApiKeyUsageRow).where(
                ApiKeyUsageRow.tenant_id == tenant_id, ApiKeyUsageRow.key_id == key_id,
                or_(ApiKeyUsageRow.last_used_at.is_(None),
                    ApiKeyUsageRow.last_used_at < now - _USAGE_INTERVAL),
            ).values(last_used_at=now))  # fmt: skip
            return Principal(subject_id=key_id, tenant_id=tenant_id, grants=KEY_ROLES,
                             kind=PrincipalKind.KEY,
                             scopes=frozenset(Scope(s) for s in row.scopes))  # fmt: skip
