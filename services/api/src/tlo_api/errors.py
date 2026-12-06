"""Typed error responses with field details (IN-01, CLAUDE.md section 2.5).

Every error leaves the API in one shape, documented in the OpenAPI schema:

.. code-block:: json

    {"error": {"code": "validation_error", "message": "...", "request_id": "...",
               "details": [{"path": "lines.0.quantity", "message": "...", "type": "..."}]}}

- ``validation_error`` (422): the request body, path or query does not match the model; one
  detail per problem with its field path (``body`` is left out of the path).
- ``not_found`` (404), ``method_not_allowed`` (405), ``payload_too_large`` (413),
  ``timeout`` (504) and the other HTTP errors with their code.
- ``internal_error`` (500): an unexpected failure. The message never shows internals; the
  exception type and traceback frames are logged with the request identifier, never the
  exception message (it may hold client input).
"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Mapping, Sequence
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

__all__ = ["ApiError", "ErrorBody", "ErrorResponse", "FieldError", "install_error_handlers"]

_LOG = logging.getLogger("tlo_api.errors")


class FieldError(BaseModel):
    """One problem of a request, with the path of the field concerned."""

    path: str
    message: str
    type: str


class ErrorBody(BaseModel):
    """What went wrong: a stable code, a readable message, the request id and details."""

    code: str
    message: str
    request_id: str | None = None
    details: list[FieldError] = []


class ErrorResponse(BaseModel):
    """The body of every error response."""

    error: ErrorBody


class ApiError(Exception):
    """An error the API returns on purpose, with its HTTP status and stable code."""

    def __init__(self, status: int, code: str, message: str,
                 details: Sequence[FieldError] = (),
                 headers: Mapping[str, str] | None = None) -> None:  # fmt: skip
        """Describe the error returned to the client (``headers`` e.g. WWW-Authenticate)."""
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details
        self.headers = headers


def _code(status: int) -> str:
    """``not_found`` for 404 and so on: the HTTP phrase in snake case."""
    try:
        return HTTPStatus(status).phrase.lower().replace(" ", "_").replace("-", "_")
    except ValueError:
        return "http_error"


def _path(location: Sequence[Any]) -> str:
    parts = list(location)
    if parts and parts[0] == "body":
        parts = parts[1:]
    return ".".join(str(p) for p in parts) or "body"


def log_unexpected(error: BaseException, request_id: str | None) -> None:
    """Log an unexpected error without its message (it may hold client input)."""
    _LOG.error("unhandled error", extra={
        "request_id": request_id, "error_type": type(error).__name__,
        "trace": "".join(traceback.format_tb(error.__traceback__)),
    })  # fmt: skip


def error_response(request: Request, status: int, code: str, message: str,
                   details: Sequence[FieldError] = (),
                   headers: Mapping[str, str] | None = None) -> JSONResponse:  # fmt: skip
    """The JSON response of an error, with the request identifier when known."""
    body = ErrorResponse(error=ErrorBody(code=code, message=message,
                                         request_id=getattr(request.state, "request_id", None),
                                         details=list(details)))  # fmt: skip
    return JSONResponse(status_code=status, content=body.model_dump(), headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    """Make every error of the application leave in the documented shape."""

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        details = [FieldError(path=_path(e.get("loc", ())), message=str(e.get("msg", "")),
                              type=str(e.get("type", "")))
                   for e in error.errors()]  # fmt: skip
        return error_response(request, 422, "validation_error", "the request is invalid", details)

    @app.exception_handler(ApiError)
    async def known(request: Request, error: ApiError) -> JSONResponse:
        return error_response(request, error.status, error.code, error.message, error.details,
                              headers=error.headers)  # fmt: skip

    @app.exception_handler(StarletteHTTPException)
    async def http(request: Request, error: StarletteHTTPException) -> JSONResponse:
        # Headers such as Allow (405) or WWW-Authenticate (401) are part of the answer.
        code = "payload_too_large" if error.status_code == 413 else _code(error.status_code)
        return error_response(request, error.status_code, code, str(error.detail),
                              headers=getattr(error, "headers", None))  # fmt: skip

    @app.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception) -> JSONResponse:
        # A backstop: the request guard answers unexpected errors first (observability).
        log_unexpected(error, getattr(request.state, "request_id", None))
        return error_response(request, 500, "internal_error", "an unexpected error occurred")
