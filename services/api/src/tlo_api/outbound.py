"""Outbound HTTP to addresses a tenant chose: pinned, bounded, no redirects (ADR-0053, ADR-0054).

Webhook deliveries (P2.20) and the OpenID Connect client (P2.23) both send requests to an
address that a tenant administrator configured. Both use this module, so that both get the
same protection against server-side request forgery (threat T32):

- the name is resolved **once**, with a deadline, on a small pool of lookup threads
  (:class:`LookupPool`); the caller checks the addresses (``tlo_api.webhooks.targets``)
  and the connection then goes to that address (pinned), with the original name for TLS (SNI
  and certificate check) and the ``Host`` header, so DNS rebinding cannot redirect it;
- the whole request, from connecting to reading the answer, ends at one deadline: a watchdog
  shuts the socket down, so a server that answers one byte at a time cannot hold a thread;
- redirects are never followed (``http.client`` never does), no proxy is used, TLS 1.2 or
  newer, and the answer is read up to a cap.
"""

from __future__ import annotations

import contextlib
import http.client
import socket
import ssl
import threading
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from typing import Final

from tlo_api.webhooks.targets import Resolver, Target

__all__ = [
    "WEBHOOK_LOOKUPS",
    "Answer",
    "LookupBusyError",
    "LookupPool",
    "exchange",
    "resolve_within",
]


class LookupPool:
    """Threads for name lookups, which have no timeout of their own.

    A lookup that outlives its attempt keeps its thread until the system resolver gives up.
    An owner (a tenant) has at most ``per_owner`` lookups running, so its slow name server
    cannot take the others' threads, and a full pool refuses further lookups at once
    (:class:`LookupBusyError`) instead of queuing them. Webhooks and single sign-on use
    separate pools (T33), so a slow receiver's name server cannot block sign-ins.
    """

    def __init__(self, name: str, *, threads: int, per_owner: int) -> None:
        """Start a pool of ``threads`` threads named after ``name``."""
        self.threads, self.per_owner = threads, per_owner
        self.running: dict[str, int] = {}
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=threads, thread_name_prefix=name)

    def resolve(self, resolver: Resolver, host: str, port: int, timeout_s: float,
                owner: str = "") -> Sequence[str]:  # fmt: skip
        """Run ``resolver`` with a deadline on this pool.

        Args:
            resolver: The resolver.
            host: The name to resolve.
            port: Its port.
            timeout_s: The deadline (s).
            owner: Who asks (e.g. the tenant).

        Raises:
            TimeoutError: When the deadline is not met.
            LookupBusyError: When the owner has ``per_owner`` lookups running, or every
                thread is busy.
        """
        with self._lock:
            if (self.running.get(owner, 0) >= self.per_owner
                    or sum(self.running.values()) >= self.threads):  # fmt: skip
                raise LookupBusyError(owner)
            self.running[owner] = self.running.get(owner, 0) + 1

        def done(_: object) -> None:
            with self._lock:
                left = self.running.get(owner, 1) - 1
                if left > 0:
                    self.running[owner] = left
                else:
                    self.running.pop(owner, None)

        future = self._executor.submit(resolver, host, port)
        future.add_done_callback(done)
        try:
            return future.result(timeout=timeout_s)
        except FutureTimeout:
            raise TimeoutError("the name lookup took too long") from None


#: The webhook deliveries' pool: one running lookup per tenant.
WEBHOOK_LOOKUPS: Final = LookupPool("tlo-dns", threads=4, per_owner=1)
_LOOKUPS_RUNNING: Final = WEBHOOK_LOOKUPS.running


class LookupBusyError(Exception):
    """No name lookup thread is free for this owner now: try later, not a failure of the host."""


@dataclass(frozen=True)
class Answer:
    """An HTTP answer: its status, its ``Content-Type`` and up to ``max_bytes`` of its body."""

    status: int
    content_type: str
    body: bytes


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
            raise TimeoutError("the server took too long")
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
            raise TimeoutError("the server took too long")
        tls.do_handshake()
        self.sock = tls


def exchange(target: Target, address: str, method: str, headers: Mapping[str, str],
             body: bytes | None, timeout_s: float, max_bytes: int) -> Answer:  # fmt: skip
    """Send one request to ``target`` through ``address`` and read the answer.

    Args:
        target: The checked address (scheme, host, port, path).
        address: The IP address to connect to (pinned).
        method: ``GET`` or ``POST``.
        headers: Request headers.
        body: Request body, or ``None``.
        timeout_s: Deadline of the whole request (s).
        max_bytes: Most bytes of the answer read; the rest is dropped.

    Returns:
        The answer.

    Raises:
        TimeoutError: When the deadline passes (the socket is then shut down).
        OSError: For network and TLS errors.
        http.client.HTTPException: For a broken answer.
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
        connection.request(method, target.path, body=body, headers=dict(headers))
        answer = connection.getresponse()
        data = answer.read(max_bytes)
        result = Answer(answer.status, answer.getheader("Content-Type") or "", data)
    except (OSError, http.client.HTTPException):
        if expired.is_set():
            raise TimeoutError("the server took too long") from None
        raise
    finally:
        watchdog.cancel()
        connection.close()
    if expired.is_set():
        raise TimeoutError("the server took too long")
    return result


def resolve_within(resolver: Resolver, host: str, port: int, timeout_s: float,
                   owner: str = "") -> Sequence[str]:  # fmt: skip
    """Run ``resolver`` with a deadline on the webhook pool (:data:`WEBHOOK_LOOKUPS`).

    Raises:
        TimeoutError: When the deadline is not met.
        LookupBusyError: When the owner already has a lookup running, or every thread is busy.
    """
    return WEBHOOK_LOOKUPS.resolve(resolver, host, port, timeout_s, owner)
