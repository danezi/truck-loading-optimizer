"""API key management under ``/v1/api-keys`` (IN-01, SE-02, SE-05; ADR-0051).

Only a tenant-wide administrator account manages keys: never a key (these routes declare no
scope) and never a site administrator (a key reaches every site of the tenant).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from tlo_api.auth.api_keys import (
    DEFAULT_DAYS,
    MAX_DAYS,
    MAX_OVERLAP_HOURS,
    ApiKey,
    ApiKeyService,
    KeyLimitError,
    KeyNotActiveError,
    NewKey,
    UnknownKeyError,
)
from tlo_api.auth.deps import Requires, auth_service
from tlo_api.auth.principal import Principal, Role, Scope
from tlo_api.auth.service import AuthService
from tlo_api.errors import ApiError

__all__ = ["router"]

#: A system label, e.g. "SAP ERP production"; audited, so it must not name a person.
KeyName = Annotated[str, Field(pattern=r"^[A-Za-z0-9 ._-]{1,60}$")]


class NewKeyRequest(BaseModel):
    """A key to create: its label, its scopes and its lifetime in days."""

    model_config = ConfigDict(extra="forbid")

    name: KeyName
    scopes: Annotated[list[Scope], Field(min_length=1, max_length=10)]
    expires_in_days: Annotated[int, Field(ge=1, le=MAX_DAYS)] = DEFAULT_DAYS


class RotateRequest(BaseModel):
    """How long the old key stays valid after the rotation (0 revokes it at once)."""

    model_config = ConfigDict(extra="forbid")

    overlap_hours: Annotated[int, Field(ge=0, le=MAX_OVERLAP_HOURS)] = 24


class KeyOut(BaseModel):
    """A key as an administrator sees it: never the key or its hash."""

    id: uuid.UUID
    name: str
    scopes: list[Scope]
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    last_used_at: datetime | None
    rotated_from: uuid.UUID | None


class KeyCreated(KeyOut):
    """A new key: send ``token`` as ``Authorization: Bearer <token>``. Shown only once."""

    token: str


router = APIRouter(prefix="/v1", tags=["api keys"])
TenantAdmin = Annotated[Principal, Depends(Requires(Role.ADMIN, tenant_wide=True))]


def _keys(service: Annotated[AuthService, Depends(auth_service)]) -> ApiKeyService:
    return service.keys


Keys = Annotated[ApiKeyService, Depends(_keys)]


def _out(key: ApiKey) -> KeyOut:
    return KeyOut(id=key.id, name=key.name, scopes=list(key.scopes), created_at=key.created_at,
                  expires_at=key.expires_at, revoked_at=key.revoked_at,
                  last_used_at=key.last_used_at, rotated_from=key.rotated_from)  # fmt: skip


def _created(new: NewKey) -> KeyCreated:
    return KeyCreated(**_out(new.key).model_dump(), token=new.token)


def _conflict(error: Exception) -> ApiError:
    return ApiError(409, "conflict", str(error))


@router.post("/api-keys", summary="Create an API key (administrators)", status_code=201)
def create_key(body: NewKeyRequest, principal: TenantAdmin, keys: Keys) -> KeyCreated:
    """Create a key for a machine client (audited). The answer is the only time the key is shown."""
    if len(set(body.scopes)) != len(body.scopes):
        raise ApiError(422, "validation_error", "each scope may be given once")
    try:
        return _created(keys.create(principal, body.name, body.scopes, body.expires_in_days))
    except KeyLimitError as error:
        raise _conflict(error) from None


@router.get("/api-keys", summary="List the API keys (administrators)")
def list_keys(principal: TenantAdmin, keys: Keys,
              limit: Annotated[int, Query(ge=1, le=500)] = 100,
              offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0) -> list[KeyOut]:  # fmt: skip
    """The tenant's keys with their scopes, expiry, revocation and last use."""
    return [_out(k) for k in keys.list(principal, limit=limit, offset=offset)]


@router.post("/api-keys/{key_id}/rotate", summary="Rotate an API key (administrators)",
             status_code=201)  # fmt: skip
def rotate_key(key_id: uuid.UUID, principal: TenantAdmin, keys: Keys,
               body: RotateRequest | None = None) -> KeyCreated:  # fmt: skip
    """Create a replacement key; the old one stays valid for the overlap (audited)."""
    overlap = (body or RotateRequest()).overlap_hours
    try:
        return _created(keys.rotate(principal, key_id, overlap))
    except UnknownKeyError:
        raise ApiError(404, "not_found", "no such API key") from None
    except (KeyNotActiveError, KeyLimitError) as error:
        raise _conflict(error) from None


@router.post("/api-keys/{key_id}/revoke", summary="Revoke an API key (administrators)",
             status_code=204)  # fmt: skip
def revoke_key(key_id: uuid.UUID, principal: TenantAdmin, keys: Keys) -> Response:
    """Revoke a key at once (audited); revoking it again changes nothing."""
    try:
        keys.revoke(principal, key_id)
    except UnknownKeyError:
        raise ApiError(404, "not_found", "no such API key") from None
    return Response(status_code=204)
