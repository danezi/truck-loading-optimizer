"""Idempotency keys on POST requests (P2.19; IN-01; ADR-0052).

A machine client that lost an answer (timeout, broken connection) cannot know whether its POST
created a plan or a vehicle. With an ``Idempotency-Key`` header it can send the same request
again: the API answers with the first result instead of acting twice
(draft-ietf-httpapi-idempotency-key-header).

How it works:

1. :class:`IdempotencyMiddleware` reads the body of a POST that carries the header, and puts
   a :class:`Pending` (the SHA-256 of the key, the fingerprint of method, path, query, body
   type and body) in the request state. An invalid key gets 400 at once.
2. Once the route has authenticated and authorised the caller, :class:`tlo_api.auth.deps.Requires`
   calls :meth:`IdempotencyStore.claim`. Keys belong to one tenant and one caller
   (``user:<id>`` or ``key:<id>``): nobody can replay the answer of someone else.

   - unknown key: the claim is stored and the route runs;
   - same key, same request, answered: :class:`Replay`, the first answer is sent again with
     ``Idempotent-Replayed: true``;
   - same key, other request: 422 ``idempotency_key_reused``;
   - same key, first request still running: 409 ``idempotency_key_in_use``.
3. When the route has answered, the middleware stores a successful (2xx) answer for
   :data:`TTL`, or deletes the claim after any failure so that the client can retry.

Only successful answers are kept: an error answer is not a result, and a retry of a request
the API refused will be refused again anyway. Routes open without an account (the login)
ignore the header.

Example:
    >>> fingerprint("POST", "/v1/plans", b"", "application/json", b"{}")[:12]
    '82069103e9f7'
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

import anyio
import anyio.to_thread
from sqlalchemy import Engine, delete, select
from sqlalchemy.dialects.postgresql import insert
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from tlo_api.auth.principal import Principal
from tlo_api.db.models import IdempotencyRow
from tlo_api.db.session import tenant_session
from tlo_api.errors import ApiError, ErrorBody, ErrorResponse

__all__ = [
    "CLAIM",
    "HEADER",
    "KEY_PATTERN",
    "MAX_STORED_BYTES",
    "PENDING",
    "REPLAYED",
    "TTL",
    "Claim",
    "IdempotencyMiddleware",
    "IdempotencyStore",
    "Pending",
    "Replay",
    "fingerprint",
]

#: The request header (lower case, as in ASGI scopes).
HEADER: Final = "idempotency-key"

#: The response header that marks a replayed answer.
REPLAYED: Final = "idempotent-replayed"

#: A key: 1 to 255 visible ASCII characters (a UUID is the usual choice).
KEY_PATTERN: Final = re.compile(r"[\x21-\x7e]{1,255}")

#: How long an answer is kept for replays.
TTL: Final = timedelta(hours=24)

#: Largest answer body stored; a larger one is not replayed (409, read it with a GET).
MAX_STORED_BYTES: Final = 5_000_000

#: Request-state names shared with :class:`tlo_api.auth.deps.Requires`.
PENDING: Final = "idempotency_pending"
CLAIM: Final = "idempotency_claim"

#: Answer headers kept with the body; others (request id, cache) belong to each answer.
_KEPT: Final = frozenset({"content-type", "location", "content-disposition"})

logger = logging.getLogger("tlo_api.idempotency")


def fingerprint(method: str, path: str, query: bytes, content_type: str, body: bytes) -> str:
    """The SHA-256 of what makes two requests the same request (hex).

    Args:
        method: HTTP method.
        path: Request path, with its identifiers (``/v1/plans/<id>/recompute``).
        query: Raw query string.
        content_type: ``Content-Type`` header, empty when absent.
        body: Raw request body.
    """
    digest = hashlib.sha256()
    for part in (method.encode(), path.encode(), query, content_type.encode()):
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    digest.update(body)
    return digest.hexdigest()


@dataclass(frozen=True)
class Pending:
    """An idempotency key read from a request, before the caller is known."""

    key_hash: str
    fingerprint: str


@dataclass(frozen=True)
class Claim:
    """A stored claim: this request is the first with its key and runs now."""

    tenant_id: uuid.UUID
    actor: str
    record_id: uuid.UUID


class Replay(Exception):  # noqa: N818 - a control-flow signal, not an error
    """The first answer to a request already made: the route must not run again."""

    def __init__(self, status: int, headers: Sequence[Sequence[str]], body: bytes) -> None:
        """Carry the stored ``status``, ``headers`` and ``body``."""
        super().__init__(status)
        self.status, self.headers, self.body = status, headers, body


class IdempotencyStore:
    """Claims and stored answers, in the ``idempotency_records`` table (tenant RLS)."""

    def __init__(self, engine: Engine, *, stale_after_s: float,
                 clock: Callable[[], datetime] | None = None,
                 max_stored_bytes: int = MAX_STORED_BYTES) -> None:  # fmt: skip
        """Use ``engine`` (the API login).

        Args:
            engine: The database engine.
            stale_after_s: Age after which a claim without an answer is taken to be abandoned
                (its process stopped); above the request timeout, so a running request is
                never taken over.
            clock: UTC now (tests inject it).
            max_stored_bytes: Largest answer body stored.
        """
        self.engine, self.stale_after = engine, timedelta(seconds=stale_after_s)
        self.clock = clock or (lambda: datetime.now(UTC))
        self.max_stored_bytes = max_stored_bytes

    def claim(self, principal: Principal, pending: Pending) -> Claim:
        """Claim ``pending`` for ``principal``, or answer from the stored record.

        Expired records of the tenant are deleted on the way.

        Returns:
            The claim: the route runs, and the answer must be completed or released.

        Raises:
            Replay: The same request was answered already.
            ApiError: 422 when the key was used with another request, 409 while the first
                request runs or when its answer was too large to keep.
        """
        now = self.clock()
        caller, tenant = principal.actor, principal.tenant_id
        where = (IdempotencyRow.caller == caller, IdempotencyRow.key_hash == pending.key_hash)
        with tenant_session(self.engine, tenant, caller) as session:
            session.execute(delete(IdempotencyRow).where(IdempotencyRow.expires_at <= now))
            inserted = session.execute(
                insert(IdempotencyRow)
                .values(id=uuid.uuid4(), tenant_id=tenant, caller=caller,
                        key_hash=pending.key_hash, fingerprint=pending.fingerprint,
                        created_at=now, expires_at=now + TTL)
                .on_conflict_do_nothing(constraint="uq_idempotency_records_key")
                .returning(IdempotencyRow.id)
            ).scalar_one_or_none()  # fmt: skip
            if inserted is not None:
                return Claim(tenant, caller, inserted)
            row = session.scalars(select(IdempotencyRow).where(*where).with_for_update()).one()
            if row.fingerprint != pending.fingerprint:
                raise ApiError(422, "idempotency_key_reused",
                               "this idempotency key was used with another request")  # fmt: skip
            if row.status_code is None:
                if row.created_at > now - self.stale_after:
                    raise ApiError(409, "idempotency_key_in_use",
                                   "a request with this idempotency key is still running",
                                   headers={"Retry-After": "1"})  # fmt: skip
                # The process of the first request stopped: this request takes its place.
                row.created_at, row.expires_at = now, now + TTL
                return Claim(tenant, caller, row.id)
            if row.body is None:
                raise ApiError(409, "idempotency_result_unavailable",
                               "the first answer is too large to replay; read the record "
                               "with a GET")  # fmt: skip
            replay = Replay(row.status_code, row.headers or [], row.body)
        raise replay

    def complete(self, claim: Claim, status: int, headers: Sequence[tuple[str, str]],
                 body: bytes | None) -> None:  # fmt: skip
        """Store the successful answer of a claimed request.

        ``body`` is ``None`` when it was above ``max_stored_bytes``: only the status is kept,
        and a replay gets 409.
        """
        kept = [[name, value] for name, value in headers if name in _KEPT]
        with tenant_session(self.engine, claim.tenant_id, claim.actor) as session:
            row = session.get(IdempotencyRow, claim.record_id)
            if row is None or row.status_code is not None:
                return  # expired and purged, or answered by a later take-over
            row.status_code, row.headers = status, kept
            row.body = body

    def release(self, claim: Claim) -> None:
        """Delete the claim of a request that failed, so that it can be sent again."""
        with tenant_session(self.engine, claim.tenant_id, claim.actor) as session:
            session.execute(delete(IdempotencyRow).where(
                IdempotencyRow.id == claim.record_id,
                IdempotencyRow.status_code.is_(None)))  # fmt: skip


class IdempotencyMiddleware:
    """Pure ASGI middleware: read the key and the body, then keep or drop the answer."""

    def __init__(self, app: ASGIApp, store: IdempotencyStore | None) -> None:
        """Wrap ``app``; without a ``store`` (no database) the header is ignored."""
        self.app, self.store = app, store

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve one request; see the module docstring."""
        store = self.store
        if scope["type"] != "http" or scope["method"] != "POST" or store is None:
            await self.app(scope, receive, send)
            return
        headers = [(k.decode("latin-1").lower(), v.decode("latin-1"))
                   for k, v in scope.get("headers", [])]  # fmt: skip
        keys = [v for k, v in headers if k == HEADER]
        if not keys:
            await self.app(scope, receive, send)
            return
        state = scope.setdefault("state", {})
        if len(keys) > 1 or not KEY_PATTERN.fullmatch(keys[0]):
            await _bad_request(send, state.get("request_id"))
            return
        chunks: list[bytes] = []
        while True:
            message = await receive()
            if message["type"] != "http.request":
                return  # the client went away before sending the whole body
            chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                break
        body = b"".join(chunks)
        content_type = next((v for k, v in headers if k == "content-type"), "")
        state[PENDING] = Pending(
            hashlib.sha256(keys[0].encode()).hexdigest(),
            fingerprint("POST", scope["path"], scope.get("query_string", b""), content_type,
                        body))  # fmt: skip
        await self._serve(scope, body, receive, send, store)

    async def _serve(self, scope: Scope, body: bytes, receive: Receive, send: Send,
                     store: IdempotencyStore) -> None:  # fmt: skip
        given = [False]

        async def replay_body() -> Message:
            if not given[0]:
                given[0] = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        status, size, done = [0], [0], [False]
        answer_headers: list[tuple[str, str]] = []
        parts: list[bytes] = []

        async def capture(message: Message) -> None:
            if message["type"] == "http.response.start":
                status[0] = message["status"]
                answer_headers.extend((k.decode("latin-1").lower(), v.decode("latin-1"))
                                      for k, v in message.get("headers", []))  # fmt: skip
            elif message["type"] == "http.response.body":
                chunk = message.get("body", b"")
                size[0] += len(chunk)
                if size[0] <= store.max_stored_bytes:
                    parts.append(chunk)
                done[0] = not message.get("more_body", False)
            await send(message)

        try:
            await self.app(scope, replay_body, capture)
        finally:
            claim = scope["state"].get(CLAIM)
            if isinstance(claim, Claim):
                # Shielded: a timeout cancels the route, but the claim must still be settled.
                with anyio.CancelScope(shield=True):
                    if done[0] and 200 <= status[0] < 300:
                        kept = b"".join(parts) if size[0] <= store.max_stored_bytes else None
                        await anyio.to_thread.run_sync(
                            store.complete, claim, status[0], answer_headers, kept
                        )
                    else:
                        await anyio.to_thread.run_sync(store.release, claim)


async def _bad_request(send: Send, request_id: object) -> None:
    error = ErrorBody(code="bad_request",
                      message="Idempotency-Key must be one value of 1 to 255 visible ASCII "
                              "characters",
                      request_id=request_id if isinstance(request_id, str) else None)  # fmt: skip
    payload = json.dumps(ErrorResponse(error=error).model_dump()).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 400,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(payload)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": payload})
