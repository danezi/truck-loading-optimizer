"""The webhook delivery worker: signed, retried, then delivered or dead (P2.20; ADR-0053).

Every few seconds the API asks ``tlo_due_webhooks(n)`` (a ``SECURITY DEFINER`` function of
migration 0006) which deliveries are due, across tenants. Each one is then handled inside its
own tenant session, in three short steps:

1. **Lease.** ``SELECT ... FOR UPDATE SKIP LOCKED`` on the row; count the attempt and push
   ``next_attempt_at`` one lease ahead. Another process, or this one after a crash, takes the
   row again only after the lease: delivery is at least once, and receivers deduplicate by
   the event identifier (``TLO-Event-Id``).
2. **Send**, outside any transaction, within one deadline for the whole attempt
   (``TLO_WEBHOOK_TIMEOUT_S``, well below the lease): resolve and pin the address
   (:mod:`.targets`), sign the body (:mod:`.signing`), POST without following redirects; the
   answer is read up to 64 KiB and dropped. A watchdog closes the socket at the deadline, so
   a receiver that answers one byte at a time cannot hold the worker.
3. **Record** the result: a 2xx answer is ``delivered``; anything else is retried after
   :data:`BACKOFF` (1 min, 5 min, 30 min, 2 h, 6 h, 12 h) and after :data:`MAX_ATTEMPTS`
   attempts the delivery is ``dead`` (it stays in the log and can be sent again by hand).

A delivery of a disabled subscription is dead at once; one leased :data:`MAX_ATTEMPTS` times
without a recorded result (the worker stopped during the send) is dead too. Each delivery is
handled on its own: a failure is logged by type and the turn goes on. Errors are recorded as
short codes (``timeout``, ``address_refused`` ...), never as exception text.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import logging
import socket
import ssl
import threading
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Final

from sqlalchemy import Engine, func, select, text

from tlo_api.db.models import WebhookDeliveryRow, WebhookSubscriptionRow
from tlo_api.db.session import tenant_session
from tlo_api.webhooks.signing import HEADER, derive_secret, signature
from tlo_api.webhooks.targets import (
    Resolver,
    Target,
    TargetError,
    parse_target,
    pinned_address,
    system_resolver,
)

__all__ = [
    "ACTOR",
    "BACKOFF",
    "LEASE",
    "MAX_ATTEMPTS",
    "Deliverer",
    "LookupBusyError",
    "Outcome",
    "post_pinned",
    "resolve_within",
]

#: Waits before the 2nd, 3rd ... attempt.
BACKOFF: Final = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30),
                  timedelta(hours=2), timedelta(hours=6), timedelta(hours=12))  # fmt: skip

#: Attempts before a delivery is dead (about 21 hours in all).
MAX_ATTEMPTS: Final = len(BACKOFF) + 1

#: How long a leased delivery is held before another worker may take it.
LEASE: Final = timedelta(minutes=2)

#: The audit actor of the worker's tenant sessions.
ACTOR: Final = "system:webhooks"

#: Most bytes of a receiver's answer read (then dropped).
_MAX_ANSWER: Final = 65_536

#: Threads for name lookups, which have no timeout of their own: a lookup that outlives its
#: attempt keeps its thread until the system resolver gives up. A tenant has at most one
#: lookup running (its slow name server cannot take the others' threads), and a full pool
#: refuses further lookups at once (:class:`LookupBusyError`) instead of queuing them.
_LOOKUP_THREADS: Final = 4
_LOOKUPS: Final = ThreadPoolExecutor(max_workers=_LOOKUP_THREADS,
                                     thread_name_prefix="tlo-webhook-dns")  # fmt: skip
_LOOKUP_LOCK: Final = threading.Lock()
_LOOKUPS_RUNNING: dict[str, int] = {}

#: Wait before trying again a delivery whose lookup found no free thread (not an attempt).
_BUSY_RETRY: Final = timedelta(seconds=30)

logger = logging.getLogger("tlo_api.webhooks")

#: Internal outcome code: the lookup found no free thread (never stored).
_LOOKUP_BUSY: Final = "lookup_busy"


@dataclass(frozen=True)
class Outcome:
    """The result of one attempt: the HTTP status, or an error code."""

    status: int | None = None
    error: str | None = None

    @property
    def delivered(self) -> bool:
        """True for a 2xx answer."""
        return self.status is not None and 200 <= self.status < 300


#: Sends a POST to ``target`` at the pinned ``address``; returns the HTTP status.
Transport = Callable[[Target, str, Mapping[str, str], bytes, float], int]


class LookupBusyError(Exception):
    """No name lookup thread is free for this tenant now: try later, not a failed attempt."""


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """An HTTP connection to a fixed address, whatever the host name resolves to now.

    ``live`` is the socket the watchdog shuts down; ``expired`` is set by the watchdog, and
    checked once the socket exists, so a deadline that passes while connecting is not missed.
    """

    def __init__(self, target: Target, address: str, timeout: float,
                 expired: threading.Event) -> None:  # fmt: skip
        super().__init__(target.host, target.port, timeout=timeout)
        self.address, self.expired = address, expired
        self.live: socket.socket | None = None

    def _open(self) -> socket.socket:
        raw = socket.create_connection((self.address, self.port), self.timeout)
        self.live = raw
        if self.expired.is_set():
            raise TimeoutError("the receiver took too long")
        return raw

    def connect(self) -> None:
        self.sock = self._open()

    def cut(self) -> None:
        """Shut the socket down (from the watchdog): any blocked read or write returns."""
        live = self.live
        if live is not None:
            # The plain socket call, also for a TLS socket: SSLSocket.shutdown would also
            # drop its TLS state under the thread that is reading it.
            with contextlib.suppress(OSError):  # already closed: nothing left to interrupt
                socket.socket.shutdown(live, socket.SHUT_RDWR)


class _PinnedHTTPSConnection(_PinnedHTTPConnection):
    """The HTTPS variant: TLS with the host name for SNI and the certificate check."""

    def connect(self) -> None:
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2  # TLS 1.2+ everywhere (T07, SE-01)
        # wrap_socket detaches the plain socket: the TLS socket is the one to shut down, and
        # it must be known before the handshake, which a slow server can stretch too.
        tls = context.wrap_socket(self._open(), server_hostname=self.host,
                                  do_handshake_on_connect=False)  # fmt: skip
        self.live = tls
        if self.expired.is_set():
            raise TimeoutError("the receiver took too long")
        tls.do_handshake()
        self.sock = tls


def post_pinned(target: Target, address: str, headers: Mapping[str, str], body: bytes,
                timeout_s: float) -> int:  # fmt: skip
    """POST ``body`` to ``target`` through ``address``; the status of the answer.

    The whole request, from connecting to reading the answer, ends after ``timeout_s``
    seconds: a watchdog then shuts the socket down and :class:`TimeoutError` is raised.
    Redirects are not followed (``http.client`` never does) and no proxy is used. Raises
    :class:`OSError` (network, TLS, timeout) or :class:`http.client.HTTPException` (a broken
    answer).
    """
    kind = _PinnedHTTPSConnection if target.scheme == "https" else _PinnedHTTPConnection
    expired = threading.Event()
    connection = kind(target, address, timeout_s, expired)

    def stop() -> None:
        expired.set()
        connection.cut()

    watchdog = threading.Timer(timeout_s, stop)
    watchdog.daemon = True
    watchdog.start()
    try:
        connection.request("POST", target.path, body=body, headers=dict(headers))
        answer = connection.getresponse()
        answer.read(_MAX_ANSWER)
        status = answer.status
    except (OSError, http.client.HTTPException):
        if expired.is_set():
            raise TimeoutError("the receiver took too long") from None
        raise
    finally:
        watchdog.cancel()
        connection.close()
    if expired.is_set():
        raise TimeoutError("the receiver took too long")
    return status


def resolve_within(resolver: Resolver, host: str, port: int, timeout_s: float,
                   owner: str = "") -> Sequence[str]:  # fmt: skip
    """Run ``resolver`` with a deadline on the lookup threads.

    Args:
        resolver: The resolver.
        host: The name to resolve.
        port: Its port.
        timeout_s: The deadline (s).
        owner: Who asks (the tenant): one running lookup per owner.

    Raises:
        TimeoutError: When the deadline is not met.
        LookupBusyError: When the owner already has a lookup running, or every thread is busy.
    """
    with _LOOKUP_LOCK:
        if _LOOKUPS_RUNNING.get(owner) or sum(_LOOKUPS_RUNNING.values()) >= _LOOKUP_THREADS:
            raise LookupBusyError(owner)
        _LOOKUPS_RUNNING[owner] = 1

    def done(_: object) -> None:
        with _LOOKUP_LOCK:
            _LOOKUPS_RUNNING.pop(owner, None)

    future = _LOOKUPS.submit(resolver, host, port)
    future.add_done_callback(done)
    try:
        return future.result(timeout=timeout_s)
    except FutureTimeout:
        raise TimeoutError("the name lookup took too long") from None


class Deliverer:
    """Sends due webhook deliveries; see the module docstring."""

    def __init__(self, engine: Engine, signing_key: bytes, *, timeout_s: float,
                 allow_http: bool = False, resolver: Resolver = system_resolver,
                 transport: Transport = post_pinned,
                 clock: Callable[[], float] = time.time) -> None:  # fmt: skip
        """Use ``engine`` (the API login) and the server's ``signing_key``.

        ``resolver``, ``transport`` and ``clock`` (Unix seconds, for the signature) are
        injected by tests.
        """
        self.engine, self.signing_key, self.timeout_s = engine, signing_key, timeout_s
        self.allow_http, self.resolver, self.transport = allow_http, resolver, transport
        self.clock = clock

    def run_once(self, limit: int = 20) -> int:
        """Handle up to ``limit`` due deliveries; returns how many were attempted."""
        with self.engine.begin() as connection:
            due = connection.execute(text("SELECT tenant_id, delivery_id FROM "
                                          "tlo_due_webhooks(:n)"), {"n": limit}).all()  # fmt: skip
        attempted = 0
        for tenant_id, delivery_id in due:
            try:
                job = self._lease(tenant_id, delivery_id)
                if job is None:
                    continue
                attempted += 1
                self._record(tenant_id, delivery_id, job["attempt"], self._send(job))
            except Exception as error:  # noqa: BLE001 - logged; the other deliveries go on
                # The row keeps its lease: it is taken again later and is dead after
                # MAX_ATTEMPTS leases (see _lease).
                logger.error("webhook delivery failed",
                             extra={"error_type": type(error).__name__})  # fmt: skip
        return attempted

    def purge(self) -> int:
        """Delete finished deliveries older than 30 days, across tenants; returns how many."""
        with self.engine.begin() as connection:
            return int(connection.execute(text("SELECT tlo_purge_webhook_deliveries()"))
                       .scalar_one())  # fmt: skip

    def _lease(self, tenant_id: uuid.UUID, delivery_id: uuid.UUID) -> dict[str, Any] | None:
        with tenant_session(self.engine, tenant_id, ACTOR) as session:
            row = session.scalars(
                select(WebhookDeliveryRow).where(
                    WebhookDeliveryRow.id == delivery_id, WebhookDeliveryRow.status == "pending",
                    WebhookDeliveryRow.next_attempt_at <= func.now())
                .with_for_update(skip_locked=True)).first()  # fmt: skip
            if row is None:
                return None  # another worker has it, or it is no longer due
            subscription = session.get(WebhookSubscriptionRow, row.subscription_id)
            if subscription is None or not subscription.active:
                row.status, row.last_error = "dead", "subscription_disabled"
                return None
            if row.attempts >= MAX_ATTEMPTS:  # leased that often without a recorded result
                row.status, row.last_error = "dead", "attempts_exhausted"
                return None
            row.attempts += 1
            row.next_attempt_at = func.now() + LEASE
            return {"attempt": row.attempts, "url": subscription.url, "tenant": str(tenant_id),
                    "subscription_id": str(subscription.id),
                    "version": subscription.secret_version, "event_id": str(row.event_id),
                    "event_type": row.event_type, "payload": row.payload}  # fmt: skip

    def _send(self, job: dict[str, Any]) -> Outcome:
        deadline = time.monotonic() + self.timeout_s
        try:
            target = parse_target(job["url"], allow_http=self.allow_http)
            addresses = resolve_within(self.resolver, target.host, target.port,
                                       self.timeout_s, owner=job["tenant"])  # fmt: skip
            address = pinned_address(target, lambda h, p: addresses)
        except LookupBusyError:
            return Outcome(error=_LOOKUP_BUSY)
        except TimeoutError:
            return Outcome(error="timeout")
        except TargetError:
            # One code for "does not resolve" and "not public": the log must not tell a
            # tenant which names resolve to private addresses on the server's network.
            return Outcome(error="address_refused")
        body = json.dumps(job["payload"], sort_keys=True, separators=(",", ":")).encode()
        secret = derive_secret(self.signing_key, job["subscription_id"], job["version"])
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "TLO-Webhooks/1",
            "TLO-Event-Id": job["event_id"],
            "TLO-Event-Type": job["event_type"],
            HEADER: signature(secret, int(self.clock()), body),
        }
        remaining = max(deadline - time.monotonic(), 0.5)
        try:
            return Outcome(status=self.transport(target, address, headers, body, remaining))
        except TimeoutError:
            return Outcome(error="timeout")
        except ssl.SSLError:
            return Outcome(error="tls_failed")
        except (OSError, http.client.HTTPException):
            return Outcome(error="connection_failed")
        except ValueError:  # e.g. a header or path http.client cannot encode
            return Outcome(error="request_invalid")
        except Exception as error:  # noqa: BLE001 - recorded as a code, logged by type
            logger.error("webhook transport failed", extra={"error_type": type(error).__name__})
            return Outcome(error="send_failed")

    def _record(self, tenant_id: uuid.UUID, delivery_id: uuid.UUID, attempt: int,
                outcome: Outcome) -> None:  # fmt: skip
        with tenant_session(self.engine, tenant_id, ACTOR) as session:
            row = session.get(WebhookDeliveryRow, delivery_id, with_for_update=True)
            if row is None or row.status != "pending" or row.attempts != attempt:
                return  # resent or taken again meanwhile: that attempt records itself
            if outcome.error == _LOOKUP_BUSY:  # not the receiver's fault: no attempt counted
                row.attempts -= 1
                row.next_attempt_at = func.now() + _BUSY_RETRY
                return
            row.last_status, row.last_error = outcome.status, outcome.error
            if outcome.delivered:
                row.status, row.delivered_at = "delivered", func.now()
            elif attempt >= MAX_ATTEMPTS:
                row.status = "dead"
            else:
                row.next_attempt_at = func.now() + BACKOFF[attempt - 1]
        if not outcome.delivered:
            logger.info("webhook attempt failed", extra={"error_type": outcome.error or
                                                         f"http_{outcome.status}"})  # fmt: skip
