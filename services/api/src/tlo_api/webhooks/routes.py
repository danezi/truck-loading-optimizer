"""Webhook subscriptions under ``/v1/webhooks`` (P2.20; IN-01, SE-02, SE-05; ADR-0053).

Only a tenant-wide administrator manages webhooks, like API keys: a webhook sends events of
every site of the tenant to an outside system, so it is a tenant-wide decision, and these
routes declare no API key scope. The secret is shown when a subscription is created and when
it is rotated, never otherwise (it is not stored: :mod:`tlo_api.webhooks.signing`). Without
``TLO_WEBHOOK_SIGNING_KEY`` the routes answer 503.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, func, select, text, update
from sqlalchemy.orm import Session

from tlo_api.auth.deps import Requires
from tlo_api.auth.principal import Principal, Role
from tlo_api.db.models import WebhookDeliveryRow, WebhookSubscriptionRow
from tlo_api.db.session import tenant_session
from tlo_api.errors import ApiError
from tlo_api.webhooks.events import EventType
from tlo_api.webhooks.signing import derive_secret
from tlo_api.webhooks.targets import TargetError, canonical_url, parse_target

__all__ = ["MAX_PENDING", "MAX_SUBSCRIPTIONS", "MAX_TOTAL", "router"]

#: Active subscriptions per tenant.
MAX_SUBSCRIPTIONS: Final = 20
#: Subscriptions per tenant, disabled ones included (they are kept for their log and audit).
MAX_TOTAL: Final = 200
#: Pending deliveries of one subscription above which a resend is refused.
MAX_PENDING: Final = 1000

#: A system label, e.g. "TMS production"; audited, so it must not name a person.
Label = Annotated[str, Field(pattern=r"^[A-Za-z0-9 ._-]{1,60}$")]


class NewSubscription(BaseModel):
    """A webhook to create: its label, its HTTPS address and its events."""

    model_config = ConfigDict(extra="forbid")

    label: Label
    url: Annotated[str, Field(min_length=8, max_length=2048)]
    events: Annotated[list[EventType], Field(min_length=1, max_length=2)]


class SubscriptionOut(BaseModel):
    """A webhook as an administrator sees it: never its secret.

    The query string of ``url`` is shown as ``?...``: receivers sometimes carry a token there.
    """

    id: uuid.UUID
    label: str
    url: str
    events: list[EventType]
    active: bool
    secret_version: int
    created_at: datetime


class SubscriptionCreated(SubscriptionOut):
    """A new webhook. ``secret`` verifies the ``TLO-Signature`` header; shown only now."""

    secret: str


class SecretOut(BaseModel):
    """The new secret of a webhook after a rotation; the old one stops working at once."""

    id: uuid.UUID
    secret_version: int
    secret: str


class DeliveryOut(BaseModel):
    """One event sent, or being sent, to a webhook."""

    id: uuid.UUID
    event_id: uuid.UUID
    event_type: EventType
    status: str
    attempts: int
    last_status: int | None
    last_error: str | None
    created_at: datetime
    next_attempt_at: datetime
    delivered_at: datetime | None


class Resent(BaseModel):
    """The new delivery of a resent event."""

    id: uuid.UUID


router = APIRouter(prefix="/v1", tags=["webhooks"])
TenantAdmin = Annotated[Principal, Depends(Requires(Role.ADMIN, tenant_wide=True))]


def _signing_key(request: Request) -> bytes:
    key: bytes | None = getattr(request.app.state, "webhook_key", None)
    if key is None or request.app.state.engine is None:
        raise ApiError(503, "service_unavailable", "webhooks are not configured")
    return key


SigningKey = Annotated[bytes, Depends(_signing_key)]


@contextmanager
def _session(request: Request, principal: Principal) -> Iterator[Session]:
    engine: Engine = request.app.state.engine
    with tenant_session(engine, principal.tenant_id, principal.actor) as session:
        yield session


def _shown(url: str) -> str:
    base, sep, _ = url.partition("?")
    return base + "?..." if sep else base


def _out(row: WebhookSubscriptionRow) -> SubscriptionOut:
    return SubscriptionOut(id=row.id, label=row.label, url=_shown(row.url),
                           events=[EventType(e) for e in row.events], active=row.active,
                           secret_version=row.secret_version,
                           created_at=row.created_at)  # fmt: skip


def _subscription(session: Session, principal: Principal,
                  subscription_id: uuid.UUID) -> WebhookSubscriptionRow:  # fmt: skip
    row = session.scalars(select(WebhookSubscriptionRow).where(
        WebhookSubscriptionRow.tenant_id == principal.tenant_id,
        WebhookSubscriptionRow.id == subscription_id).with_for_update()).first()  # fmt: skip
    if row is None:
        raise ApiError(404, "not_found", "no such webhook")
    return row


@router.post("/webhooks", summary="Create a webhook (administrators)", status_code=201)
def create_webhook(body: NewSubscription, request: Request, principal: TenantAdmin,
                   key: SigningKey) -> SubscriptionCreated:  # fmt: skip
    """Subscribe an HTTPS address to events (audited); the answer shows the secret once."""
    if len(set(body.events)) != len(body.events):
        raise ApiError(422, "validation_error", "each event may be given once")
    try:
        url = canonical_url(parse_target(body.url, allow_http=request.app.state.webhook_allow_http))
    except TargetError as error:
        raise ApiError(422, "validation_error", str(error)) from None
    with _session(request, principal) as session:
        # Serialised per tenant, so that the limit holds under parallel requests.
        session.execute(text("SELECT pg_advisory_xact_lock(hashtext('tlo_webhooks:' || :t))"),
                        {"t": str(principal.tenant_id)})  # fmt: skip
        total, active = session.execute(select(
            func.count(), func.count().filter(WebhookSubscriptionRow.active.is_(True))).where(
            WebhookSubscriptionRow.tenant_id == principal.tenant_id)).one()  # fmt: skip
        if active >= MAX_SUBSCRIPTIONS:
            raise ApiError(409, "conflict", f"at most {MAX_SUBSCRIPTIONS} active webhooks")
        if total >= MAX_TOTAL:
            raise ApiError(409, "conflict", f"at most {MAX_TOTAL} webhooks, disabled ones included")
        events = [e.value for e in body.events]
        row = WebhookSubscriptionRow(tenant_id=principal.tenant_id, label=body.label,
                                     url=url, events=events)  # fmt: skip
        session.add(row)
        session.flush()
        session.refresh(row)
        out = _out(row)
    secret = derive_secret(key, str(out.id), out.secret_version)
    return SubscriptionCreated(**out.model_dump(), secret=secret)


@router.get("/webhooks", summary="List the webhooks (administrators)")
def list_webhooks(request: Request, principal: TenantAdmin,
                  _: SigningKey) -> list[SubscriptionOut]:  # fmt: skip
    """The tenant's webhooks, active ones first, then newest first (never a secret).

    At most 200 are kept per tenant, so the list is not paged.
    """
    with _session(request, principal) as session:
        rows = session.scalars(select(WebhookSubscriptionRow).where(
            WebhookSubscriptionRow.tenant_id == principal.tenant_id)
            .order_by(WebhookSubscriptionRow.active.desc(),
                      WebhookSubscriptionRow.created_at.desc(), WebhookSubscriptionRow.id)
            .limit(MAX_TOTAL)).all()  # fmt: skip
        return [_out(r) for r in rows]


@router.post("/webhooks/{subscription_id}/rotate-secret", status_code=200,
             summary="Give a webhook a new secret (administrators)")  # fmt: skip
def rotate_secret(subscription_id: uuid.UUID, request: Request, principal: TenantAdmin,
                  key: SigningKey) -> SecretOut:  # fmt: skip
    """A new secret (audited): deliveries are signed with it from now on, the old one stops.

    Deliveries that fail meanwhile are retried for about 21 hours, time enough to update the
    receiver.
    """
    with _session(request, principal) as session:
        row = _subscription(session, principal, subscription_id)
        if not row.active:
            raise ApiError(409, "conflict", "the webhook is disabled")
        row.secret_version += 1
        version = row.secret_version
    return SecretOut(id=subscription_id, secret_version=version,
                     secret=derive_secret(key, str(subscription_id), version))  # fmt: skip


@router.post("/webhooks/{subscription_id}/disable", status_code=204,
             summary="Disable a webhook (administrators)")  # fmt: skip
def disable_webhook(subscription_id: uuid.UUID, request: Request, principal: TenantAdmin,
                    _: SigningKey) -> Response:  # fmt: skip
    """Stop a webhook for good (audited): no new events, pending ones are marked dead.

    An attempt already being sent at this moment may still arrive.
    """
    with _session(request, principal) as session:
        _subscription(session, principal, subscription_id).active = False
        session.execute(update(WebhookDeliveryRow).where(
            WebhookDeliveryRow.tenant_id == principal.tenant_id,
            WebhookDeliveryRow.subscription_id == subscription_id,
            WebhookDeliveryRow.status == "pending").values(
            status="dead", last_error="subscription_disabled"))  # fmt: skip
    return Response(status_code=204)


@router.get("/webhooks/{subscription_id}/deliveries",
            summary="Read the delivery log of a webhook (administrators)")  # fmt: skip
def deliveries(subscription_id: uuid.UUID, request: Request, principal: TenantAdmin,
               _: SigningKey,
               limit: Annotated[int, Query(ge=1, le=100)] = 50) -> list[DeliveryOut]:  # fmt: skip
    """The latest deliveries of a webhook, newest first (kept 30 days once finished).

    A diagnostic log, not paged: it shows the latest ``limit`` deliveries only.
    """
    with _session(request, principal) as session:
        _subscription(session, principal, subscription_id)
        rows = session.scalars(select(WebhookDeliveryRow).where(
            WebhookDeliveryRow.tenant_id == principal.tenant_id,
            WebhookDeliveryRow.subscription_id == subscription_id)
            .order_by(WebhookDeliveryRow.created_at.desc(), WebhookDeliveryRow.id)
            .limit(limit)).all()  # fmt: skip
        return [DeliveryOut(id=r.id, event_id=r.event_id, event_type=EventType(r.event_type),
                            status=r.status, attempts=r.attempts, last_status=r.last_status,
                            last_error=r.last_error, created_at=r.created_at,
                            next_attempt_at=r.next_attempt_at, delivered_at=r.delivered_at)
                for r in rows]  # fmt: skip


@router.post("/webhooks/deliveries/{delivery_id}/resend", status_code=202,
             summary="Send an event again (administrators)")  # fmt: skip
def resend(delivery_id: uuid.UUID, request: Request, principal: TenantAdmin,
           _: SigningKey) -> Resent:  # fmt: skip
    """Queue the event of a delivered or dead delivery again, with the same event identifier.

    The receiver may already have it: it recognises the repeat by ``TLO-Event-Id``. A pending
    delivery is still being tried and cannot be resent; nor can any while the webhook has
    :data:`MAX_PENDING` pending deliveries.
    """
    with _session(request, principal) as session:
        old = session.scalars(select(WebhookDeliveryRow).where(
            WebhookDeliveryRow.tenant_id == principal.tenant_id,
            WebhookDeliveryRow.id == delivery_id)).first()  # fmt: skip
        if old is None:
            raise ApiError(404, "not_found", "no such delivery")
        if not _subscription(session, principal, old.subscription_id).active:
            raise ApiError(409, "conflict", "the webhook is disabled")
        if old.status == "pending":
            raise ApiError(409, "conflict", "the delivery is still being tried")
        pending = session.scalar(select(func.count()).select_from(WebhookDeliveryRow).where(
            WebhookDeliveryRow.tenant_id == principal.tenant_id,
            WebhookDeliveryRow.subscription_id == old.subscription_id,
            WebhookDeliveryRow.status == "pending"))  # fmt: skip
        if (pending or 0) >= MAX_PENDING:
            raise ApiError(409, "conflict", f"the webhook has {MAX_PENDING} pending deliveries")
        new = WebhookDeliveryRow(tenant_id=principal.tenant_id,
                                 subscription_id=old.subscription_id, event_id=old.event_id,
                                 event_type=old.event_type, payload=old.payload,
                                 next_attempt_at=func.now())  # fmt: skip
        session.add(new)
        session.flush()
        return Resent(id=new.id)
