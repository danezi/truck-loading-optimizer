"""Cursor pagination of the list routes (P2.19; IN-01; ADR-0052).

Every list of the public API is ordered by a name (or reference) and then by identifier, and
is paged with an opaque cursor: the answer to a full page carries
``Link: </v1/vehicles?limit=100&cursor=...>; rel="next"`` (RFC 8288), and the client sends
that cursor back to get the next page. Unlike an offset, a cursor neither skips nor repeats a
record when records are added or removed between two pages (keyset pagination).

The cursor holds the sort key of the last record (``[name, id]``) in base64url JSON. It is
opaque to clients and not secret: a crafted cursor only moves the start inside the caller's
own records. The ``offset`` parameter of v1 stays but is deprecated: an answer to a request
that uses it carries ``Deprecation`` (RFC 9745).

Example:
    >>> import uuid
    >>> key = ("Van 1", uuid.UUID(int=1))
    >>> decode(encode(*key)) == key
    True
"""

from __future__ import annotations

import base64
import binascii
import json
import uuid
from collections.abc import Callable, Sequence
from typing import Annotated, Final

from fastapi import Query, Request, Response

from tlo_api.errors import ApiError, FieldError

__all__ = ["DEPRECATED_SINCE", "MAX_CURSOR", "Cursor", "Limit", "Offset", "SortKey", "decode",
           "encode", "page", "start"]  # fmt: skip

#: A sort key: the name (or reference) of a record, then its identifier.
SortKey = tuple[str, uuid.UUID]

#: When ``offset`` was deprecated: 2026-12-26 00:00 UTC (RFC 9745 ``@`` + Unix time).
DEPRECATED_SINCE: Final = "@1798243200"

#: Longest cursor: a 120-character name at 4 UTF-8 bytes each, plus the identifier and the
#: JSON frame (about 526 bytes), in base64 (4 characters per 3 bytes): about 702; 1,024 leaves room.
MAX_CURSOR: Final = 1024

Limit = Annotated[int, Query(ge=1, le=500, description="Most records in the page.")]
Offset = Annotated[int | None, Query(
    ge=0, le=1_000_000, deprecated=True,
    description="Records skipped first. Deprecated: use `cursor`.")]  # fmt: skip
Cursor = Annotated[str | None, Query(
    max_length=MAX_CURSOR,
    description="Where the page starts: the cursor of the `Link: rel=\"next\"` header of the "
                "previous page.")]  # fmt: skip


def encode(name: str, record_id: uuid.UUID) -> str:
    """The cursor after the record with sort key ``(name, record_id)``."""
    raw = json.dumps([name, str(record_id)], ensure_ascii=False, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode(cursor: str) -> SortKey:
    """The sort key a cursor holds.

    Raises:
        ApiError: 422 for anything that is not a cursor of this API.
    """
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        name, record_id = json.loads(raw.decode())
        if isinstance(name, str) and isinstance(record_id, str):
            return name, uuid.UUID(record_id)
    except (ValueError, TypeError, binascii.Error, UnicodeDecodeError):
        pass
    raise ApiError(422, "validation_error", "the request is invalid",
                   [FieldError(path="query.cursor", message="not a cursor of this API",
                               type="value_error")])  # fmt: skip


def start(cursor: str | None, offset: int | None) -> tuple[SortKey | None, int]:
    """The keyset start and the (deprecated) offset of a list request.

    Raises:
        ApiError: 422 when both are given, or for an invalid cursor.
    """
    if cursor is not None and offset is not None:
        raise ApiError(422, "validation_error", "the request is invalid",
                       [FieldError(path="query.offset", message="use cursor or offset, not both",
                                   type="value_error")])  # fmt: skip
    return (decode(cursor) if cursor is not None else None), (offset or 0)


def page[T](request: Request, response: Response, rows: Sequence[T], limit: int,
            key: Callable[[T], SortKey], *, offset: int | None) -> list[T]:  # fmt: skip
    """The first ``limit`` of ``rows`` (fetched with ``limit + 1``), with the paging headers.

    Sets ``Link: <...>; rel="next"`` when more records follow, and ``Deprecation`` when the
    request used ``offset``.

    Args:
        request: The list request (its path and query make the next link).
        response: The answer whose headers are set.
        rows: Up to ``limit + 1`` records in sort order.
        limit: The page size asked for.
        key: The sort key of a record.
        offset: The offset the request gave, ``None`` without one.
    """
    if offset is not None:
        response.headers["Deprecation"] = DEPRECATED_SINCE
    shown = list(rows[:limit])
    if len(rows) > limit and shown:
        following = request.url.remove_query_params(("cursor", "offset")).include_query_params(
            cursor=encode(*key(shown[-1]))
        )
        target = f"{following.path}?{following.query}"
        response.headers["Link"] = f'<{target}>; rel="next"'
    return shown
