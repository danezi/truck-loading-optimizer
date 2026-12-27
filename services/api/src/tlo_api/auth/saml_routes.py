"""SAML 2.0 routes under ``/v1/auth/saml`` (P2.24; IN-10, SE-02; ADR-0055).

- ``GET /v1/auth/saml/metadata/{tenant}``: TLO's service provider metadata for the tenant,
  to register at the identity provider. Public; its address is TLO's entity ID.
- ``POST /v1/auth/saml/acs/{tenant}``: where the provider's browser form posts the answer
  (HTTP-POST binding). Public. It always answers 303 to the web app's callback, with a
  one-time code or an error, never with the assertion.
- ``GET``, ``PUT`` and ``DELETE /v1/auth/saml/config``: the tenant's SAML provider and its
  role rules, for administrators of every site; closed to API keys.

A login starts and ends at ``/v1/auth/sso/start`` and ``/v1/auth/sso/callback``
(:mod:`tlo_api.auth.sso_routes`).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Final
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from tlo_api.auth.deps import Requires
from tlo_api.auth.oidc import RoleRule
from tlo_api.auth.oidc_routes import RoleRuleBody
from tlo_api.auth.oidc_service import ConfigError, OtherKindError, SsoUnavailableError
from tlo_api.auth.principal import Principal, Role
from tlo_api.auth.saml_service import SamlConfig, SamlService
from tlo_api.errors import ApiError, FieldError

__all__ = ["MAX_POST", "router"]

router = APIRouter(prefix="/v1/auth/saml")
#: Provider settings belong to an administrator of every site (T21), never to an API key.
TENANT_ADMIN = Requires(Role.ADMIN, tenant_wide=True)
#: Largest answer form accepted (bytes): a base64 answer of 256 KiB XML is about 350 KiB.
MAX_POST: Final = 512 * 1024
#: The browser goes on to the web app: nothing about the answer may stay in a cache or leak
#: through the Referer header (the address holds the one-time code).
_NO_TRACE: Final = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}

_PRINTABLE = r"^[\x21-\x7e]+$"


def saml_service(request: Request) -> SamlService:
    """The application's SAML service.

    Raises:
        ApiError: 503 when no database is configured.
    """
    service: SamlService | None = getattr(request.app.state, "saml", None)
    if service is None:
        raise ApiError(503, "service_unavailable", "authentication is not configured")
    return service


Service = Annotated[SamlService, Depends(saml_service)]


def _unavailable(error: Exception) -> ApiError:
    return ApiError(503, "service_unavailable", str(error), headers={"Retry-After": "30"})


@router.get(
    "/metadata/{tenant}",
    tags=["auth"],
    summary="TLO's SAML metadata for a company (to register at its identity provider)",
    response_class=Response,
    responses={200: {"content": {"application/samlmetadata+xml": {}}}},
)
def metadata(tenant: uuid.UUID, service: Service) -> Response:
    """TLO's service provider metadata: entity ID, answer address, persistent NameID.

    Served for any company ID without reading the database: it holds nothing about the
    company, only addresses built from its ID.
    """
    try:
        xml = service.metadata(tenant)
    except SsoUnavailableError as error:
        raise _unavailable(error) from None
    return Response(xml, media_type="application/samlmetadata+xml")


async def _form(request: Request) -> dict[str, list[str]]:
    """The urlencoded form of the request, at most :data:`MAX_POST` bytes.

    Raises:
        ApiError: 415 for another body type, 413 when too large.
    """
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind != "application/x-www-form-urlencoded":
        raise ApiError(415, "unsupported_media_type", "the answer must be a urlencoded form")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_POST:
            raise ApiError(413, "payload_too_large", f"the answer exceeds {MAX_POST} bytes")
    try:
        return parse_qs(body.decode("ascii"), max_num_fields=10, strict_parsing=False)
    except (UnicodeDecodeError, ValueError):
        raise ApiError(400, "bad_request", "the answer is not a urlencoded form") from None


@router.post(
    "/acs/{tenant}",
    tags=["auth"],
    summary="Receive the identity provider's SAML answer (browser form post)",
    status_code=303,
    response_class=RedirectResponse,
    responses={303: {"description": "To the web app's callback, with a code or an error"}},
)
async def acs(tenant: uuid.UUID, request: Request, service: Service) -> RedirectResponse:
    """Check the provider's answer and send the browser on to the web app.

    The web app gets a one-time code (2 minutes) that only the browser that started the login
    can redeem (PKCE), at ``/v1/auth/sso/callback``. A refused answer sends
    ``error=denied`` (the provider refused), ``busy`` or ``invalid``.
    """
    form = await _form(request)
    response = form.get("SAMLResponse", [])
    relay = form.get("RelayState", [])
    try:
        url = await run_in_threadpool(
            service.answer,
            tenant,
            response[0] if len(response) == 1 else None,
            relay[0] if len(relay) == 1 else None,
        )
    except SsoUnavailableError as error:
        raise _unavailable(error) from None
    return RedirectResponse(url, status_code=303, headers=_NO_TRACE)


class SamlProviderBody(BaseModel):
    """The tenant's SAML provider.

    Give the provider's metadata either pasted (``metadata_xml``) or as an address
    (``metadata_url``, read now and again every 24 hours). Leave both out to keep the stored
    metadata and change only the rules.
    """

    model_config = ConfigDict(extra="forbid")

    metadata_xml: Annotated[str, Field(min_length=1, max_length=1_048_576)] | None = None
    metadata_url: Annotated[str, Field(max_length=2048, pattern=r"^https?://[\x21-\x7e]+$")] | (
        None
    ) = None
    role_attribute: Annotated[str, Field(min_length=1, max_length=200, pattern=_PRINTABLE)]
    rules: Annotated[list[RoleRuleBody], Field(min_length=1, max_length=100)]
    enabled: bool = True

    @model_validator(mode="after")
    def _one_source(self) -> SamlProviderBody:
        if self.metadata_xml is not None and self.metadata_url is not None:
            raise ValueError("give metadata_xml or metadata_url, not both")
        return self


class CertificateView(BaseModel):
    """A stored signing certificate: its SHA-256 fingerprint, subject and end date.

    The end date is shown so administrators can plan a rotation; it is not checked at sign-in
    (the certificate is pinned, ADR-0055).
    """

    sha256: str
    subject: str
    not_after: datetime


class SamlProviderView(BaseModel):
    """The tenant's SAML provider as stored, with the addresses to register at the provider."""

    idp_entity_id: str
    sso_url: str
    certificates: list[CertificateView]
    metadata_url: str | None
    metadata_refreshed_at: datetime | None
    refresh_error: str | None
    role_attribute: str
    rules: list[RoleRuleBody]
    enabled: bool
    sp_entity_id: str
    acs_url: str
    updated_at: datetime | None


def _view(config: SamlConfig, service: SamlService, tenant: uuid.UUID) -> SamlProviderView:
    return SamlProviderView(
        idp_entity_id=config.idp_entity_id, sso_url=config.sso_url,
        certificates=[CertificateView(sha256=c.sha256, subject=c.subject, not_after=c.not_after)
                      for c in config.certificates],
        metadata_url=config.metadata_url, metadata_refreshed_at=config.metadata_refreshed_at,
        refresh_error=config.refresh_error, role_attribute=config.role_attribute,
        rules=[RoleRuleBody(value=r.value, role=r.role, site_id=r.site_id,
                            customer_id=r.customer_id) for r in config.rules],
        enabled=config.enabled, sp_entity_id=service.entity_id(tenant),
        acs_url=service.acs_url(tenant), updated_at=config.updated_at,
    )  # fmt: skip


Admin = Annotated[Principal, Depends(TENANT_ADMIN)]


def _available(service: SamlService) -> None:
    if not service.available():
        raise _unavailable(SsoUnavailableError("SAML sign-in is not configured on this server"))


@router.get("/config", tags=["auth"], summary="Show the company's SAML provider (administrators)")
def get_config(principal: Admin, service: Service) -> SamlProviderView:
    """The tenant's SAML provider, its certificates and role rules."""
    _available(service)
    config = service.get_config(principal)
    if config is None:
        raise ApiError(404, "not_found", "no SAML provider is set up")
    return _view(config, service, principal.tenant_id)


@router.put("/config", tags=["auth"], summary="Set the company's SAML provider (administrators)")
def put_config(body: SamlProviderBody, principal: Admin, service: Service) -> SamlProviderView:
    """Create or replace the tenant's SAML provider (audited).

    The metadata is checked at once: one provider (no federation), the HTTP-Redirect sign-in
    address and at least one strong signing certificate (TLO's requests are not signed).
    Refused with 422 otherwise, and with 409 when the company signs in with OpenID Connect.
    """
    _available(service)
    try:
        saved = service.put_config(
            principal,
            metadata_xml=None if body.metadata_xml is None else body.metadata_xml.encode(),
            metadata_url=body.metadata_url,
            role_attribute=body.role_attribute,
            rules=tuple(RoleRule(r.value, r.role, r.site_id, r.customer_id) for r in body.rules),
            enabled=body.enabled,
        )
    except ConfigError as error:
        detail = FieldError(path=error.field, message=str(error), type="value_error")
        raise ApiError(422, "validation_error", "the request is invalid", [detail]) from None
    except OtherKindError as error:
        raise ApiError(409, "conflict", str(error)) from None
    return _view(saved, service, principal.tenant_id)


@router.delete("/config", tags=["auth"], status_code=204,
               summary="Remove the company's SAML provider (administrators)")  # fmt: skip
def delete_config(principal: Admin, service: Service) -> Response:
    """Remove the provider: nobody can sign in with it any more (local accounts still can)."""
    if not service.delete_config(principal):
        raise ApiError(404, "not_found", "no SAML provider is set up")
    return Response(status_code=204)
