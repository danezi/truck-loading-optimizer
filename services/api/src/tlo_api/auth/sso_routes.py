"""The two public steps of every single sign-on, under ``/v1/auth/sso`` (P2.24; ADR-0055).

- ``POST /v1/auth/sso/start``: the company and the PKCE challenge; the answer says which kind
  of provider the company uses (``oidc`` or ``saml``) and where to send the browser.
- ``POST /v1/auth/sso/callback``: what came back to the web app (``code`` and ``state``) and
  the PKCE verifier; opens a session as a local login does.

The web app does not need to know the kind: a company has one provider, of one kind. The
older ``/v1/auth/oidc/start`` and ``/callback`` stay for 12 months (deprecated).
"""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import Engine

from tlo_api.auth.errors import AuthError
from tlo_api.auth.oidc_routes import (
    CallbackRequest,
    StartRequest,
    StartResponse,
    oidc_service,
)
from tlo_api.auth.oidc_service import (
    NoRoleError,
    OidcService,
    ProviderDownError,
    SsoNotSetUpError,
    SsoUnavailableError,
    StartedLogin,
)
from tlo_api.auth.routes import LoginResponse
from tlo_api.auth.saml_routes import saml_service
from tlo_api.auth.saml_service import SamlService, provider_kind
from tlo_api.auth.service import LoginBusyError, LoginResult, TooManyAttemptsError
from tlo_api.errors import ApiError

__all__ = ["router"]

router = APIRouter(prefix="/v1/auth/sso")


def _engine(request: Request) -> Engine:
    engine: Engine | None = getattr(request.app.state, "engine", None)
    if engine is None:
        raise ApiError(503, "service_unavailable", "authentication is not configured")
    return engine


Oidc = Annotated[OidcService, Depends(oidc_service)]
Saml = Annotated[SamlService, Depends(saml_service)]
Db = Annotated[Engine, Depends(_engine)]


def _unavailable(error: Exception) -> ApiError:
    return ApiError(503, "service_unavailable", str(error), headers={"Retry-After": "30"})


class SsoStartResponse(StartResponse):
    """Where to send the browser, the state to keep, and the kind of provider."""

    kind: Literal["oidc", "saml"]


@router.post("/start", tags=["auth"],
             summary="Start a sign-in with the company's identity provider")  # fmt: skip
async def start(body: StartRequest, engine: Db, oidc: Oidc, saml: Saml) -> SsoStartResponse:
    """Store a login request and return the provider's sign-in address (ADR-0054, ADR-0055).

    The browser keeps the PKCE verifier and the returned ``state`` until it comes back, then
    calls ``/v1/auth/sso/callback``. 404 when the company has no enabled provider.
    """
    kind = await run_in_threadpool(provider_kind, engine, body.tenant)
    try:
        if kind == "oidc":
            started: StartedLogin = await run_in_threadpool(oidc.start, body.tenant,
                                                            body.code_challenge)  # fmt: skip
        elif kind == "saml":
            started = await run_in_threadpool(saml.start, body.tenant, body.code_challenge)
        else:
            raise SsoNotSetUpError("single sign-on is not set up for this company")
    except SsoNotSetUpError as error:
        raise ApiError(404, "not_found", str(error)) from None
    except (SsoUnavailableError, ProviderDownError) as error:
        raise _unavailable(error) from None
    except TooManyAttemptsError as error:
        raise ApiError(429, "too_many_requests", str(error),
                       headers={"Retry-After": "60"}) from None  # fmt: skip
    return SsoStartResponse(kind=kind, authorization_url=started.authorization_url,
                            state=started.state, expires_at=started.expires_at)  # fmt: skip


def _finish(engine: Engine, oidc: OidcService, saml: SamlService, body: CallbackRequest
            ) -> LoginResult:  # fmt: skip
    tenant_part = body.state.partition(".")[0]
    try:
        tenant = uuid.UUID(tenant_part)
    except ValueError:
        raise AuthError("invalid sign-in") from None
    kind = provider_kind(engine, tenant)
    if kind == "oidc":
        return oidc.finish(body.state, body.code, body.code_verifier, body.iss)
    if kind == "saml":
        return saml.finish(body.state, body.code, body.code_verifier)
    raise AuthError("invalid sign-in")  # the provider was removed or switched off meanwhile


@router.post("/callback", tags=["auth"],
             summary="Finish a sign-in with the company's identity provider")  # fmt: skip
async def callback(body: CallbackRequest, engine: Db, oidc: Oidc, saml: Saml) -> LoginResponse:
    """Check what came back and open a session (the same as a local login).

    Every failed check gives the same 401; a person the role rules do not cover gets 403
    ``no_role`` and no session. 503 when the provider cannot be reached now or too many
    sign-ins run at once: the login request is used up, so the browser starts again.
    """
    try:
        result = await run_in_threadpool(_finish, engine, oidc, saml, body)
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
