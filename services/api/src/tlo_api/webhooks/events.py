"""Webhook events written into the outbox (P2.20; IN-01; ADR-0053).

An event is written in the same database transaction as the change it reports (transactional
outbox): one delivery row per active subscription of the tenant that listens to it. If the
change rolls back, so does the event; if it commits, the event will be sent even when the
process stops right after. Events carry identifiers and states only, never names or lines of
loads (data minimisation, PD-01): the receiver reads what it needs with its API key.

Example:
    >>> envelope(EventType.PLAN_READY, "e1", "2026-12-26T10:00:00Z", {"plan_id": "p1"})["type"]
    'plan.ready'
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tlo_api.db.models import WebhookDeliveryRow, WebhookSubscriptionRow

__all__ = ["EventType", "emit", "envelope"]


class EventType(StrEnum):
    """The events a webhook can subscribe to."""

    #: A plan was computed, checked by the validator and stored (``status`` says the verdict).
    PLAN_READY = "plan.ready"
    #: A load was signed off by the driver and the dock supervisor (emitted from P2.47).
    LOADING_FINISHED = "loading.finished"


def envelope(event: EventType, event_id: str, created_at: str,
             data: dict[str, Any]) -> dict[str, Any]:  # fmt: skip
    """The JSON body sent to the receiver."""
    return {"id": event_id, "type": event.value, "created_at": created_at, "data": data}


def emit(session: Session, tenant_id: uuid.UUID, event: EventType,
         data: dict[str, Any]) -> int:  # fmt: skip
    """Write ``event`` for every active subscription of the tenant that listens to it.

    Args:
        session: The tenant session of the change (same transaction).
        tenant_id: The tenant.
        event: The event type.
        data: Identifiers and states only (JSON values).

    Returns:
        How many deliveries were written.
    """
    targets = session.scalars(select(WebhookSubscriptionRow.id).where(
        WebhookSubscriptionRow.tenant_id == tenant_id, WebhookSubscriptionRow.active.is_(True),
        WebhookSubscriptionRow.events.contains([event.value]))).all()  # fmt: skip
    if not targets:
        return 0
    event_id = uuid.uuid4()
    created = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    body = envelope(event, str(event_id), created, data)
    for subscription_id in targets:
        session.add(WebhookDeliveryRow(
            tenant_id=tenant_id, subscription_id=subscription_id, event_id=event_id,
            event_type=event.value, payload=body, next_attempt_at=func.now()))  # fmt: skip
    session.flush()
    return len(targets)
