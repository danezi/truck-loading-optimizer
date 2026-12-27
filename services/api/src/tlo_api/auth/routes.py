"""Authentication and account routes under ``/v1`` (SE-02, PD-01; ADR-0028)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr

from tlo_api.auth.deps import ALL_ROLES, Requires, auth_service, bearer_token
from tlo_api.auth.passwords import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from tlo_api.auth.principal import Grant, Principal, Role
from tlo_api.auth.service import (
    AuthError,
    AuthService,
    LoginBusyError,
    LoginTakenError,
    TooManyAttemptsError,
    UnknownCustomerError,
    UnknownSiteError,
)
from tlo_api.errors import ApiError, FieldError

__all__ = ["router"]

Login = Annotated[str, Field(pattern=r"^[A-Za-z0-9._@-]{3,120}$")]


def _not_sso(login: str) -> str:
    """Refuse the ``sso.`` prefix: single sign-on accounts are named ``sso.<key>`` (ADR-0054).

    A local account with such a name would block the first sign-in of the person it matches.
    """
    if login.lower().startswith("sso."):
        raise ValueError("logins starting with 'sso.' are reserved for single sign-on accounts")
    return login


NewLogin = Annotated[Login, AfterValidator(_not_sso)]
Password = Annotated[SecretStr, Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)]


class LoginRequest(BaseModel):
    """Credentials of a local account."""

    model_config = ConfigDict(extra="forbid")

    tenant: uuid.UUID
    login: Login
    password: Password


class LoginResponse(BaseModel):
    """A new session: send ``token`` as ``Authorization: Bearer <token>``."""

    token: str
    expires_at: datetime
    user_id: uuid.UUID


class RoleGrant(BaseModel):
    """A role with a site and a customer (ADR-0056).

    ``site_id`` null means every site, ``customer_id`` null every customer and the records
    without one.
    """

    model_config = ConfigDict(extra="forbid")

    role: Role
    site_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None


class Me(BaseModel):
    """The signed-in account: identifiers and roles, no personal data."""

    user_id: uuid.UUID
    tenant_id: uuid.UUID
    roles: list[RoleGrant]


class NewUser(BaseModel):
    """An account to create in the administrator's tenant."""

    model_config = ConfigDict(extra="forbid")

    login: NewLogin
    password: Annotated[SecretStr, Field(min_length=MIN_PASSWORD_LENGTH,
                                         max_length=MAX_PASSWORD_LENGTH)]  # fmt: skip
    roles: Annotated[list[RoleGrant], Field(min_length=1, max_length=50)]


class Created(BaseModel):
    """The identifier of a created record."""

    id: uuid.UUID


router = APIRouter(prefix="/v1")
#: Account management needs an administrator of every site of the tenant.
TENANT_ADMIN = Requires(Role.ADMIN, tenant_wide=True)
Service = Annotated[AuthService, Depends(auth_service)]


@router.post("/auth/login", tags=["auth"], summary="Sign in with a local account")
def login(body: LoginRequest, service: Service) -> LoginResponse:
    """Open a session. Every refusal gives the same 401, whatever the reason."""
    try:
        result = service.login(body.tenant, body.login, body.password.get_secret_value())
    except AuthError:
        raise ApiError(401, "unauthorized", "invalid credentials") from None
    except TooManyAttemptsError as error:
        raise ApiError(
            429, "too_many_requests", str(error), headers={"Retry-After": "60"}
        ) from None
    except LoginBusyError as error:
        raise ApiError(
            503, "service_unavailable", str(error), headers={"Retry-After": "1"}
        ) from None
    return LoginResponse(token=result.token, expires_at=result.expires_at,
                         user_id=result.user_id)  # fmt: skip


@router.post("/auth/logout", tags=["auth"], summary="End the current session", status_code=204)
def logout(principal: Annotated[Principal, Depends(Requires(*ALL_ROLES))],
           token: Annotated[str, Depends(bearer_token)], service: Service) -> Response:  # fmt: skip
    """Delete the session of the bearer token."""
    service.logout(principal, token)
    return Response(status_code=204)


@router.get("/auth/me", tags=["auth"], summary="Show the signed-in account and its roles")
def me(principal: Annotated[Principal, Depends(Requires(*ALL_ROLES))]) -> Me:
    """Identifiers and roles of the signed-in account."""
    grants = sorted(principal.grants, key=lambda g: (g.role.value, str(g.site_id),
                                                     str(g.customer_id)))  # fmt: skip
    return Me(user_id=principal.subject_id, tenant_id=principal.tenant_id,
              roles=[RoleGrant(role=g.role, site_id=g.site_id, customer_id=g.customer_id)
                     for g in grants])  # fmt: skip


@router.post("/users", tags=["accounts"], summary="Create an account (administrators)",
             status_code=201)  # fmt: skip
def create_user(body: NewUser, principal: Annotated[Principal, Depends(TENANT_ADMIN)],
                service: Service) -> Created:  # fmt: skip
    """Create an account with its roles in the administrator's tenant (audited).

    Only an administrator of every site may create accounts, so that a site administrator
    cannot grant itself or anyone wider rights (threat T21).
    """
    grants = [Grant(g.role, g.site_id, g.customer_id) for g in body.roles]
    try:
        user_id = service.add_user(principal, body.login, body.password.get_secret_value(), grants)
    except LoginTakenError as error:
        raise ApiError(
            409,
            "conflict",
            str(error),
            [FieldError(path="login", message=str(error), type="conflict")],
        ) from None
    except UnknownSiteError as error:
        detail = FieldError(path="roles", message=str(error), type="unknown_site")
        raise ApiError(422, "validation_error", "the request is invalid", [detail]) from None
    except UnknownCustomerError as error:
        detail = FieldError(path="roles", message=str(error), type="unknown_customer")
        raise ApiError(422, "validation_error", "the request is invalid", [detail]) from None
    except ValueError as error:
        detail = FieldError(path="password", message=str(error), type="value_error")
        raise ApiError(422, "validation_error", "the request is invalid", [detail]) from None
    return Created(id=user_id)
