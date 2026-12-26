"""Idempotency keys on POST requests that create or change records (P2.19; IN-01; ADR-0052).

A machine client that lost an answer (timeout, broken connection) cannot know whether its POST
created a plan or a vehicle. With an ``Idempotency-Key`` header it can send the same request
again: the API answers with the first result instead of acting twice
(draft-ietf-httpapi-idempotency-key-header).

How it works:

1. :class:`IdempotencyMiddleware` reads the body of any POST that carries the header and puts
   a :class:`Pending` (the SHA-256 of the key, the fingerprint of method, path, query, body
   type and body) in the request state. An invalid key gets 400 on any POST.
2. On a route declared ``idempotent`` (:class:`tlo_api.auth.deps.Requires`), once the caller's
   role and scope are checked, :meth:`IdempotencyStore.claim` runs. Keys belong to one
   tenant and one caller (``user:<id>`` or ``key:<id>``): nobody replays another's answer.

   - unknown or expired key: the claim is stored and the route runs;
   - same key, same request, answered: :class:`Replay`, the first answer is sent again with
     ``Idempotent-Replayed: true``;
   - same key, other request: 422 ``idempotency_key_reused``;
   - first request still running: 409 ``idempotency_key_in_use``;
   - first request ended without a known outcome: 409 ``idempotency_outcome_unknown``.
3. When the route has ended, the middleware settles the claim:

   - a successful (2xx) answer is stored for :data:`TTL`;
   - a refusal (4xx, or 503 when the plan queue is full) deletes the claim: the request had
     no effect, so the client may send it again;
   - anything else (5xx, a timeout, an exception, a broken answer) marks the outcome unknown.
     The route may have committed its change before failing, so running it again could act
     twice; the client must look with a GET instead (CLAUDE.md 2.1: the conservative choice).

Other routes ignore a valid header: account and key routes, whose answers hold secrets or
whose bodies hold credentials, and computations that store nothing (safe to repeat).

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
from sqlalchemy import Engine, delete, func, select, text, update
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
    "MAX_LIVE_PER_CALLER",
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

#: Largest answer body stored (bytes); a larger one is not replayed (409, read it with a GET).
MAX_STORED_BYTES: Final = 1_000_000

#: Live keys per caller; beyond, 429 until older ones expire (bounds the stored answers).
MAX_LIVE_PER_CALLER: Final = 10_000

#: Request-state names shared with :class:`tlo_api.auth.deps.Requires`.
PENDING: Final = "idempotency_pending"
CLAIM: Final = "idempotency_claim"

#: Answer headers kept with the body; others (request id, cache) belong to each answer.
_KEPT: Final = frozenset({"content-type", "location", "content-disposition"})

#: Status codes of a refusal that had no effect: the claim is deleted (see the module text).
_NO_EFFECT: Final = frozenset(range(400, 500)) | {503}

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
    """A stored claim: this request is the first with its key and runs now.

    ``token`` changes at every new claim of the record, so that a late request can never
    settle the claim of a later one.
    """

    tenant_id: uuid.UUID
    actor: str
    record_id: uuid.UUID
    token: uuid.UUID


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
                 max_stored_bytes: int = MAX_STORED_BYTES,
                 max_live: int = MAX_LIVE_PER_CALLER) -> None:  # fmt: skip
        """Use ``engine`` (the API login).

        Args:
            engine: The database engine.
            stale_after_s: Age after which a claim without an answer belongs to a process
                that stopped (above the request timeout): its outcome is unknown.
            clock: UTC now (tests inject it).
            max_stored_bytes: Largest answer body stored.
            max_live: Live keys per caller.
        """
        self.engine, self.stale_after = engine, timedelta(seconds=stale_after_s)
        self.clock = clock or (lambda: datetime.now(UTC))
        self.max_stored_bytes, self.max_live = max_stored_bytes, max_live

    def claim(self, principal: Principal, pending: Pending) -> Claim:
        """Claim ``pending`` for ``principal``, or answer from the stored record.

        Returns:
            The claim: the route runs, and the middleware settles it.

        Raises:
            Replay: The same request was answered already.
            ApiError: 422 when the key was used with another request; 409 while the first
                request runs, when its outcome is unknown or its answer too large to keep;
                429 when the caller holds too many live keys.
        """
        now, token = self.clock(), uuid.uuid4()
        caller, tenant = principal.actor, principal.tenant_id
        mine = (IdempotencyRow.caller == caller, IdempotencyRow.key_hash == pending.key_hash)
        with tenant_session(self.engine, tenant, caller) as session:
            live = session.scalar(select(func.count()).select_from(IdempotencyRow).where(
                IdempotencyRow.caller == caller, IdempotencyRow.expires_at > now))  # fmt: skip
            if (live or 0) >= self.max_live:
                raise ApiError(429, "too_many_requests",
                               "too many idempotency keys in 24 hours; send without one or "
                               "retry later", headers={"Retry-After": "3600"})  # fmt: skip
            inserted = session.execute(
                insert(IdempotencyRow)
                .values(id=uuid.uuid4(), tenant_id=tenant, caller=caller,
                        key_hash=pending.key_hash, fingerprint=pending.fingerprint,
                        claim_token=token, created_at=now, expires_at=now + TTL)
                .on_conflict_do_nothing(constraint="uq_idempotency_records_key")
                .returning(IdempotencyRow.id)
            ).scalar_one_or_none()  # fmt: skip
            if inserted is not None:
                return Claim(tenant, caller, inserted, token)
            row = session.scalars(select(IdempotencyRow).where(*mine).with_for_update()
                                  ).one_or_none()  # fmt: skip
            if row is None:  # the first request was refused and freed the key meanwhile
                raise ApiError(409, "idempotency_key_in_use",
                               "a request with this idempotency key just ended; retry",
                               headers={"Retry-After": "1"})  # fmt: skip
            if row.expires_at <= now:  # expired and not yet purged: a new first request
                row.fingerprint, row.claim_token, row.outcome_unknown = pending.fingerprint, \
                    token, False  # fmt: skip
                row.status_code, row.headers, row.body = None, None, None
                row.created_at, row.expires_at = now, now + TTL
                return Claim(tenant, caller, row.id, token)
            outcome = self._outcome(row, pending, now)
        raise outcome

    def _outcome(self, row: IdempotencyRow, pending: Pending, now: datetime) -> Exception:
        """What a request with the key of a live ``row`` gets."""
        stopped = row.status_code is None and row.created_at <= now - self.stale_after
        if row.fingerprint != pending.fingerprint:
            return ApiError(422, "idempotency_key_reused",
                            "this idempotency key was used with another request")  # fmt: skip
        if row.outcome_unknown or stopped:
            return ApiError(409, "idempotency_outcome_unknown",
                            "the first request with this key ended without an answer; check "
                            "with a GET whether it took effect, then use a new key")  # fmt: skip
        if row.status_code is None:
            return ApiError(409, "idempotency_key_in_use",
                            "a request with this idempotency key is still running",
                            headers={"Retry-After": "1"})  # fmt: skip
        if row.body is None:
            return ApiError(409, "idempotency_result_unavailable",
                            "the first answer is too large to replay; read the record with "
                            "a GET")  # fmt: skip
        return Replay(row.status_code, row.headers or [], row.body)

    def _settle(self, claim: Claim, **values: object) -> None:
        with tenant_session(self.engine, claim.tenant_id, claim.actor) as session:
            session.execute(update(IdempotencyRow).where(
                IdempotencyRow.id == claim.record_id, IdempotencyRow.claim_token == claim.token,
                IdempotencyRow.status_code.is_(None)).values(**values))  # fmt: skip

    def complete(self, claim: Claim, status: int, headers: Sequence[tuple[str, str]],
                 body: bytes | None) -> None:  # fmt: skip
        """Store the successful answer of a claimed request.

        ``body`` is ``None`` when it was above ``max_stored_bytes``: only the status is kept,
        and a replay gets 409.
        """
        kept = [[name, value] for name, value in headers if name in _KEPT]
        self._settle(claim, status_code=status, headers=kept, body=body)

    def unknown(self, claim: Claim) -> None:
        """Mark the outcome of a claimed request unknown: it is never run again for the key."""
        self._settle(claim, outcome_unknown=True)

    def release(self, claim: Claim) -> None:
        """Delete the claim of a request that was refused, so that it can be sent again."""
        with tenant_session(self.engine, claim.tenant_id, claim.actor) as session:
            session.execute(delete(IdempotencyRow).where(
                IdempotencyRow.id == claim.record_id, IdempotencyRow.claim_token == claim.token,
                IdempotencyRow.status_code.is_(None)))  # fmt: skip

    def purge(self) -> int:
        """Delete the expired records of every tenant; returns how many.

        Runs ``tlo_purge_idempotency()``, a ``SECURITY DEFINER`` function of migration 0005:
        the API role itself sees one tenant at a time.
        """
        with self.engine.begin() as connection:
            return int(connection.execute(text("SELECT tlo_purge_idempotency()")).scalar_one())


class IdempotencyMiddleware:
    """Pure ASGI middleware: read the key and the body, then settle the claim."""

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
        # The body limit of the request guard (outside) applies while reading.
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] != "http.request":
                return  # the client went away before sending the whole body
            body += message.get("body", b"")
            if not message.get("more_body", False):
                break
        content_type = next((v for k, v in headers if k == "content-type"), "")
        state[PENDING] = Pending(
            hashlib.sha256(keys[0].encode()).hexdigest(),
            fingerprint("POST", scope["path"], scope.get("query_string", b""), content_type,
                        bytes(body)))  # fmt: skip
        await self._serve(scope, bytes(body), receive, send, store)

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
                await send(message)
                done[0] = not message.get("more_body", False)
                return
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
                    elif done[0] and status[0] in _NO_EFFECT:
                        await anyio.to_thread.run_sync(store.release, claim)
                    else:
                        await anyio.to_thread.run_sync(store.unknown, claim)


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
