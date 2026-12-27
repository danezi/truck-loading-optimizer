"""Request guard: identifiers, body limit, concurrency cap, timeout, errors and logs (IN-01).

One pure ASGI middleware (:class:`RequestGuard`) wraps every HTTP request (ADR-0026):

- **Request identifier.** Taken from ``X-Request-ID`` when the whole value is a safe token
  (letters, digits, ``-`` and ``_``, at most 64), else generated; returned in the same header
  on every response, errors included.
- **No caching.** Answers hold a company's data: ``Cache-Control: no-store`` keeps them out of
  the caches of browsers and proxies on shared devices (T29), unless a route says otherwise.
- **Body size.** A declared ``Content-Length`` above ``max_body_bytes`` is refused with 413
  before the body is read; a body sent without it (chunked) is counted while it is read and
  refused as soon as it passes the limit.
- **Concurrency.** At most ``max_concurrent_requests`` requests are served at once; the next
  one gets 503 with ``Retry-After`` instead of queueing without bound (T17).
- **Timeout.** A request longer than ``request_timeout_s`` gets 504. Asynchronous work is
  cancelled; a synchronous endpoint's thread runs to its end first (threads cannot be
  cancelled), which the concurrency cap bounds. Long computations become background jobs
  with their own time budget (P1.30).
- **Unexpected errors.** Answered with a generic 500 and logged with the exception type and
  traceback frames only: the exception message, which can hold client input, is never logged.
- **Logs.** One JSON object per line on standard error. Request logs carry the method, the path
  without its query string, the status, the duration and the request identifier: no body, no
  query, no client address, no header values (privacy by design, GDPR minimisation).
"""

from __future__ import annotations

import json
import logging
import re
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Final

import anyio
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from tlo_api.errors import ErrorBody, ErrorResponse, log_unexpected
from tlo_api.settings import Settings

__all__ = ["BodyTooLargeError", "JsonFormatter", "RequestGuard", "configure_logging"]

_REQUESTS: Final = logging.getLogger("tlo_api.requests")
_SAFE_ID: Final = re.compile(r"[A-Za-z0-9_-]{1,64}")
#: Sends an error response: status, code, message and extra headers.
_Reply = Callable[..., Awaitable[None]]
_FIELDS: Final = ("request_id", "method", "path", "status", "duration_ms", "error_type", "trace",
                  "user", "actor", "reason")  # fmt: skip


class BodyTooLargeError(StarletteHTTPException):
    """The request body passed the limit while it was read.

    An HTTP error, so that FastAPI hands it to the error handlers unchanged.
    """

    def __init__(self, limit: int) -> None:
        """Name the limit in the message."""
        super().__init__(413, f"the body exceeds {limit} bytes")


class JsonFormatter(logging.Formatter):
    """One JSON object per log record, with the request fields when present."""

    def format(self, record: logging.LogRecord) -> str:
        """Render the record as a JSON line."""
        data: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in _FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                data[field] = value
        return json.dumps(data, ensure_ascii=False)


def configure_logging(level: str) -> None:
    """Send the API's logs as JSON lines to standard error at the given level."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger("tlo_api")
    root.handlers[:] = [handler]
    root.setLevel(level)
    root.propagate = False


class RequestGuard:
    """The pure ASGI middleware described in the module docstring."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        """Wrap ``app`` with the limits of ``settings``."""
        self.app, self.settings = app, settings
        self.active = 0  # one event loop: no lock needed

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve one request within the limits; log it once."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                   for k, v in scope.get("headers", [])}  # fmt: skip
        given = headers.get("x-request-id", "")
        request_id = given if _SAFE_ID.fullmatch(given) else uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        started = time.perf_counter()
        status = [500]
        sent = [False]

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                status[0], sent[0] = message["status"], True
                given_headers = list(message.get("headers", []))
                if not any(name.lower() == b"cache-control" for name, _ in given_headers):
                    given_headers.append((b"cache-control", b"no-store"))
                message["headers"] = [*given_headers, (b"x-request-id", request_id.encode())]
            await send(message)

        async def fail(code: int, kind: str, text: str, extra: tuple[tuple[bytes, bytes], ...] = ()
                       ) -> None:  # fmt: skip
            if sent[0]:
                return
            body = ErrorResponse(error=ErrorBody(code=kind, message=text, request_id=request_id))
            payload = json.dumps(body.model_dump()).encode()
            await send_with_id({"type": "http.response.start", "status": code, "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(payload)).encode()), *extra]})  # fmt: skip
            await send_with_id({"type": "http.response.body", "body": payload})

        try:
            await self._serve(scope, receive, send_with_id, headers, fail)
        except TimeoutError:
            limit = f"{self.settings.request_timeout_s:g} s"
            await fail(504, "timeout", f"the request took longer than {limit}")
        except BodyTooLargeError as error:
            await fail(413, "payload_too_large", str(error.detail))
        except Exception as error:  # noqa: BLE001 - answered and logged, never swallowed silently
            log_unexpected(error, request_id)
            await fail(500, "internal_error", "an unexpected error occurred")
        finally:
            path = scope.get("path", "")
            line = {
                "request_id": request_id, "method": scope.get("method"), "path": path,
                "status": status[0],
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            }  # fmt: skip
            # Only API keys put an actor here (ADR-0051): the use of a machine key is recorded,
            # while requests of people stay without one (no record of a person's work).
            actor = scope["state"].get("actor")
            if isinstance(actor, str):
                line["actor"] = actor
            _REQUESTS.info("request", extra=line)

    async def _serve(self, scope: Scope, receive: Receive, send: Send, headers: dict[str, str],
                     reply: _Reply) -> None:  # fmt: skip
        settings = self.settings
        length = headers.get("content-length")
        if length is not None and not length.isdecimal():
            await reply(400, "bad_request", "invalid Content-Length")
            return
        if length is not None and int(length) > settings.max_body_bytes:
            await reply(
                413, "payload_too_large", f"the body exceeds {settings.max_body_bytes} bytes"
            )
            return
        if self.active >= settings.max_concurrent_requests:
            await reply(503, "service_unavailable", "too many requests at once, retry shortly",
                        ((b"retry-after", b"1"),))  # fmt: skip
            return
        received = 0

        async def counted() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > settings.max_body_bytes:
                    raise BodyTooLargeError(settings.max_body_bytes)
            return message

        self.active += 1
        try:
            with anyio.fail_after(settings.request_timeout_s):
                await self.app(scope, counted, send)
        finally:
            self.active -= 1
