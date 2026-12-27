"""Single sign-on routes under ``/v1/auth/oidc`` (P2.23; IN-10, SE-02; ADR-0054).

- ``POST /v1/auth/oidc/start`` and ``POST /v1/auth/oidc/callback``: the two public steps of a
  login with the tenant's OpenID Connect provider (code flow with PKCE; the browser keeps the
  verifier). Deprecated since 2026-12-27 for ``/v1/auth/sso/start`` and ``/callback``, which
  serve both provider kinds (ADR-0055); they answer until 2027-12-27 with ``Deprecation``,
  ``Sunset`` and ``Link`` headers (RFC 9745, RFC 8594).
- ``GET``, ``PUT`` and ``DELETE /v1/auth/oidc/config``: the tenant's provider and its role
  rules, for administrators of every site; closed to API keys.
"""

from __future__ import annotations

import contextlib
import uuid
from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from tlo_api.auth.deps import Requires
from tlo_api.auth.errors import AuthError
from tlo_api.auth.oidc import VERIFIER_PATTERN, RoleRule
from tlo_api.auth.oidc_service import (
    ConfigError,
    NoRoleError,
    OidcService,
    OtherKindError,
    ProviderConfig,
    ProviderDownError,
    SsoNotSetUpError,
    SsoUnavailableError,
)
from tlo_api.auth.principal import Principal, Role
from tlo_api.auth.routes import LoginResponse
from tlo_api.auth.service import LoginBusyError, TooManyAttemptsError
from tlo_api.errors import ApiError, FieldError

__all__ = ["router"]

router = APIRouter(prefix="/v1/auth/oidc")


@contextlib.contextmanager
def _deprecation(response: Response, successor: str) -> Iterator[None]:
    """Mark a deprecated login step's answer, errors too: since, until, and its successor."""
    headers = {"Deprecation": "@1798329600",  # 2026-12-27T00:00:00Z (RFC 9745)
            "Sunset": "Mon, 27 Dec 2027 00:00:00 GMT",  # RFC 8594
               "Link": f'<{successor}>; rel="successor-version"'}  # fmt: skip
    response.headers.update(headers)
    try:
        yield
    except ApiError as error:
        error.headers = {**(error.headers or {}), **headers}
        raise


#: Provider settings belong to an administrator of every site (T21), never to an API key.
TENANT_ADMIN = Requires(Role.ADMIN, tenant_wide=True)

#: Printable ASCII without spaces: what URLs, client ids and claim names may hold here.
_PRINTABLE = r"^[\x21-\x7e]+$"


def oidc_service(request: Request) -> OidcService:
    """The application's single sign-on service.

    Raises:
        ApiError: 503 when no database is configured.
    """
    service: OidcService | None = getattr(request.app.state, "oidc", None)
    if service is None:
        raise ApiError(503, "service_unavailable", "authentication is not configured")
    return service


Service = Annotated[OidcService, Depends(oidc_service)]


class StartRequest(BaseModel):
    """The company and the S256 challenge of the verifier the browser keeps."""

    model_config = ConfigDict(extra="forbid")

    tenant: uuid.UUID
    code_challenge: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$")]


class StartResponse(BaseModel):
    """Where to send the browser, and the state to keep until it comes back."""

    authorization_url: str
    state: str
    expires_at: datetime


class CallbackRequest(BaseModel):
    """What the provider sent back to the web app, and the verifier it kept."""

    model_config = ConfigDict(extra="forbid")

    state: Annotated[str, Field(min_length=1, max_length=200, pattern=_PRINTABLE)]
    code: Annotated[str, Field(min_length=1, max_length=4096, pattern=_PRINTABLE)]
    code_verifier: Annotated[str, Field(pattern=VERIFIER_PATTERN)]
    iss: Annotated[str, Field(max_length=2048, pattern=_PRINTABLE)] | None = None


class RoleRuleBody(BaseModel):
    """A claim value that grants a role, with a site and a customer (ADR-0056).

    ``site_id`` null means every site, ``customer_id`` null every customer and the records
    without one.
    """

    model_config = ConfigDict(extra="forbid")

    value: Annotated[str, Field(min_length=1, max_length=200)]
    role: Role
    site_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None


class ProviderBody(BaseModel):
    """The tenant's OpenID Connect provider.

    ``client_secret``: leave it out to keep the stored one, ``null`` for a public client
    (PKCE without a secret), or a value to replace it. It is stored encrypted and never
    returned.
    """

    model_config = ConfigDict(extra="forbid")

    issuer: Annotated[str, Field(max_length=2048, pattern=r"^https?://[\x21-\x7e]+$")]
    client_id: Annotated[str, Field(min_length=1, max_length=255, pattern=_PRINTABLE)]
    client_secret: Annotated[SecretStr, Field(min_length=1, max_length=1024)] | None = None
    scopes: Annotated[
        list[Annotated[str, Field(pattern=r"^[A-Za-z0-9_:./-]{1,64}$")]], Field(max_length=10)
    ] = []
    role_claim: Annotated[str, Field(min_length=1, max_length=200, pattern=_PRINTABLE)] = "groups"
    rules: Annotated[list[RoleRuleBody], Field(min_length=1, max_length=100)]
    enabled: bool = True


class ProviderView(BaseModel):
    """The tenant's provider as stored, with the address to register at the provider."""

    issuer: str
    client_id: str
    has_client_secret: bool
    scopes: list[str]
    role_claim: str
    rules: list[RoleRuleBody]
    enabled: bool
    redirect_uri: str | None
    updated_at: datetime | None


def _view(config: ProviderConfig, redirect_uri: str | None) -> ProviderView:
    rules = [RoleRuleBody(value=r.value, role=r.role, site_id=r.site_id,
                          customer_id=r.customer_id) for r in config.rules]  # fmt: skip
    return ProviderView(issuer=config.issuer, client_id=config.client_id,
                        has_client_secret=config.has_client_secret, scopes=list(config.scopes),
                        role_claim=config.role_claim, rules=rules, enabled=config.enabled,
                        redirect_uri=redirect_uri, updated_at=config.updated_at)  # fmt: skip


def _unavailable(error: Exception) -> ApiError:
    return ApiError(503, "service_unavailable", str(error), headers={"Retry-After": "30"})


@router.post("/start", tags=["auth"], deprecated=True,
             summary="Start an OpenID Connect sign-in (deprecated)")  # fmt: skip
def start(body: StartRequest, service: Service, response: Response) -> StartResponse:
    """Store a login request and return the provider's authorization URL (ADR-0054).

    Deprecated: use ``/v1/auth/sso/start``, which serves SAML providers too (ADR-0055). This
    route answers until 2027-12-27.
    """
    with _deprecation(response, "/v1/auth/sso/start"):
        return _start(body, service)


def _start(body: StartRequest, service: OidcService) -> StartResponse:
    try:
        started = service.start(body.tenant, body.code_challenge)
    except SsoNotSetUpError as error:
        raise ApiError(404, "not_found", str(error)) from None
    except (SsoUnavailableError, ProviderDownError) as error:
        raise _unavailable(error) from None
    except TooManyAttemptsError as error:
        raise ApiError(429, "too_many_requests", str(error),
                       headers={"Retry-After": "60"}) from None  # fmt: skip
    return StartResponse(authorization_url=started.authorization_url, state=started.state,
                         expires_at=started.expires_at)  # fmt: skip


@router.post("/callback", tags=["auth"], deprecated=True,
             summary="Finish an OpenID Connect sign-in (deprecated)")  # fmt: skip
def callback(body: CallbackRequest, service: Service, response: Response) -> LoginResponse:
    """Check the provider's answer and open a session (the same as a local login).

    Deprecated: use ``/v1/auth/sso/callback`` (ADR-0055); this route answers until 2027-12-27.

    Every failed check gives the same 401; a person the role rules do not cover gets 403
    ``no_role`` and no session. A provider that cannot be reached now gives 503: the login
    request is used up, so the browser starts a new sign-in.
    """
    with _deprecation(response, "/v1/auth/sso/callback"):
        return _callback(body, service)


def _callback(body: CallbackRequest, service: OidcService) -> LoginResponse:
    try:
        result = service.finish(body.state, body.code, body.code_verifier, body.iss)
    except AuthError:
        raise ApiError(401, "unauthorized", "the sign-in could not be completed") from None
    except NoRoleError as error:
        raise ApiError(403, "no_role", str(error)) from None
    except (SsoUnavailableError, ProviderDownError) as error:
        raise _unavailable(error) from None
    except LoginBusyError as error:
        raise ApiError(503, "service_unavailable", str(error),
                       headers={"Retry-After": "1"}) from None  # fmt: skip
    return LoginResponse(token=result.token, expires_at=result.expires_at,
                         user_id=result.user_id)  # fmt: skip


Admin = Annotated[Principal, Depends(TENANT_ADMIN)]


@router.get(
    "/config", tags=["auth"], summary="Show the company's identity provider (administrators)"
)
def get_config(principal: Admin, service: Service) -> ProviderView:
    """The tenant's provider and role rules; the client secret is never returned."""
    config = service.get_config(principal)
    if config is None:
        raise ApiError(404, "not_found", "no identity provider is set up")
    return _view(config, service.redirect_uri)


@router.put(
    "/config", tags=["auth"], summary="Set the company's identity provider (administrators)"
)
def put_config(body: ProviderBody, principal: Admin, service: Service) -> ProviderView:
    """Create or replace the tenant's provider (audited, without the secret).

    The provider's discovery document is read once: a wrong issuer is refused with 422.
    """
    keep = "client_secret" not in body.model_fields_set
    secret = body.client_secret.get_secret_value() if body.client_secret is not None else None
    config = ProviderConfig(
        issuer=body.issuer, client_id=body.client_id, scopes=tuple(body.scopes),
        role_claim=body.role_claim, enabled=body.enabled,
        rules=tuple(RoleRule(r.value, r.role, r.site_id, r.customer_id)
                    for r in body.rules))  # fmt: skip
    try:
        saved = service.put_config(principal, config, client_secret=secret, keep_secret=keep)
    except ConfigError as error:
        detail = FieldError(path=error.field, message=str(error), type="value_error")
        raise ApiError(422, "validation_error", "the request is invalid", [detail]) from None
    except OtherKindError as error:
        raise ApiError(409, "conflict", str(error)) from None
    return _view(saved, service.redirect_uri)


@router.delete("/config", tags=["auth"], status_code=204,
               summary="Remove the company's identity provider (administrators)")  # fmt: skip
def delete_config(principal: Admin, service: Service) -> Response:
    """Remove the provider: nobody can sign in with it any more (local accounts still can)."""
    if not service.delete_config(principal):
        raise ApiError(404, "not_found", "no identity provider is set up")
    return Response(status_code=204)
