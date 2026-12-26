"""A small client for the TLO public API v1, with the Python standard library only.

It shows the rules every integration needs (docs/integration):

- an API key sent as ``Authorization: Bearer tlo_key_...``;
- a fresh ``Idempotency-Key`` for each POST that creates or changes a record, reused when the
  same request is retried, so that a retry never creates a second record;
- 429 and 503 answers retried after ``Retry-After``;
- lists read page by page by following ``Link: <...>; rel="next"``;
- errors read from the body ``{"error": {"code", "message", "request_id"}}``.

Run it with ``TLO_API_URL`` (e.g. ``https://tlo.example.com``) and ``TLO_API_KEY`` (scopes
``fleet:read`` and ``fleet:write``): it creates three vehicles (:data:`VEHICLE`), lists
them two per page and prints a JSON summary. The project runs it against the API in CI.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Iterator
from typing import Any

#: Retries of a transient failure (429, 503, a running twin, the network) before giving up.
MAX_RETRIES = 3
#: A 7.5 t box truck (cm, kg); your integration sends its own fleet data.
VEHICLE: dict[str, Any] = {
    "name": "7.5 t box truck",
    "kind": "rigid_truck",
    "body_type": "box",
    "interior": {"length_cm": 610, "width_cm": 245, "height_cm": 240},
    "openings": [{"wall": "rear", "width_cm": 245, "height_cm": 240}],
    "weights": {"gross_vehicle_weight_kg": 7490, "tare_kg": 4800, "payload_kg": 2690},
    "supports": [
        {
            "label": "front",
            "kind": "axle_group",
            "x_cm": -120,
            "max_load_kg": 3300,
            "tare_load_kg": 2900,
            "steering": True,
        },
        {
            "label": "rear",
            "kind": "axle_group",
            "x_cm": 360,
            "max_load_kg": 5500,
            "tare_load_kg": 1900,
            "driven": True,
        },
    ],
    "equipment": {"body_certification": "EN12642_XL"},
}

_NEXT = re.compile(r'<([^>]+)>\s*;\s*rel="next"')


class ApiError(Exception):
    """An error answer of the API: its HTTP status, error code and request identifier."""

    def __init__(self, status: int, code: str, message: str, request_id: str | None) -> None:
        """Keep the parts of the error body; quote ``request_id`` when asking for support."""
        super().__init__(f"{status} {code}: {message}")
        self.status, self.code, self.request_id = status, code, request_id


class Answer:
    """A successful answer: status, headers and the decoded JSON body (or None)."""

    def __init__(self, status: int, headers: dict[str, str], data: Any) -> None:
        """Keep the parts of the answer; header names are lower case."""
        self.status, self.headers, self.data = status, headers, data


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: it would carry the API key to another address."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        """Refuse; the 3xx answer then raises as an :class:`ApiError`."""
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


class Client:
    """Calls the API with one API key."""

    def __init__(self, base_url: str, api_key: str, timeout_s: float = 30) -> None:
        """Use ``base_url`` (scheme and host, no path) and ``api_key``.

        Use ``https://`` in production; ``http://`` is accepted for a local test server.
        """
        if not base_url.startswith(("https://", "http://")):
            raise ValueError("TLO_API_URL must start with https:// or http://")
        self.base_url, self.api_key, self.timeout_s = base_url.rstrip("/"), api_key, timeout_s

    def request(self, method: str, path: str, body: Any = None,
                idempotency_key: str | None = None) -> Answer:  # fmt: skip
        """Send one request; retry transient failures with the same idempotency key.

        Retried after ``Retry-After`` (or 1 s): 429, 503, ``409 idempotency_key_in_use`` (the
        first try of this request still runs) and network errors or timeouts.

        Raises:
            ApiError: For any other error answer, or when the retries are used up.
            OSError: When the network still fails after the retries.
        """
        url = self._same_origin(path)
        headers = {"Authorization": f"Bearer {self.api_key}", "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        for attempt in range(MAX_RETRIES + 1):
            last = attempt == MAX_RETRIES
            prepared = urllib.request.Request(url, data=data, method=method, headers=headers)  # noqa: S310 - URL checked
            try:
                with _OPENER.open(prepared, timeout=self.timeout_s) as answer:
                    raw = answer.read()
                    return Answer(answer.status, {k.lower(): v for k, v in answer.headers.items()},
                                  json.loads(raw) if raw else None)  # fmt: skip
            except urllib.error.HTTPError as error:
                failure = _api_error(error)
                transient = error.code in (429, 503) or failure.code == "idempotency_key_in_use"
                if not transient or last:
                    raise failure from None
                _wait(error.headers.get("Retry-After"))
            except (urllib.error.URLError, TimeoutError):
                if last:
                    raise
                _wait(None)  # the same request, with the same Idempotency-Key
        raise AssertionError("unreachable")

    def create(self, path: str, body: Any) -> Answer:
        """POST a new record with a fresh idempotency key (retries reuse it)."""
        return self.request("POST", path, body, idempotency_key=str(uuid.uuid4()))

    def pages(self, path: str) -> Iterator[Any]:
        """Every record of a paged list, following ``rel="next"`` links page by page."""
        next_path: str | None = path
        while next_path is not None:
            answer = self.request("GET", next_path)
            yield from answer.data
            found = _NEXT.search(answer.headers.get("link", ""))
            next_path = found.group(1) if found else None

    def _same_origin(self, path: str) -> str:
        """The URL of ``path``; refused if it leaves the API's scheme and host."""
        url = urllib.parse.urljoin(self.base_url + "/", path)
        if urllib.parse.urlsplit(url)[:2] != urllib.parse.urlsplit(self.base_url)[:2]:
            raise ValueError(f"refusing to send the API key to another origin: {url}")
        return url


def _wait(retry_after: str | None) -> None:
    """Sleep ``Retry-After`` seconds (an HTTP date or anything else: 1 s), at most 60."""
    try:
        wait_s = float(retry_after or 1)
    except ValueError:
        wait_s = 1.0
    time.sleep(max(0.0, min(wait_s, 60.0)) if wait_s == wait_s else 1.0)  # NaN: 1 s


def _api_error(error: urllib.error.HTTPError) -> ApiError:
    try:
        body = json.loads(error.read())["error"]
        return ApiError(error.code, str(body["code"]), str(body["message"]),
                        body.get("request_id"))  # fmt: skip
    except (ValueError, KeyError, TypeError, AttributeError):
        return ApiError(error.code, "unknown", str(error.reason), None)


def main() -> None:
    """Create, retry, list and read an unknown vehicle; print what happened as JSON."""
    client = Client(os.environ["TLO_API_URL"], os.environ["TLO_API_KEY"])
    vehicle = VEHICLE
    run = uuid.uuid4().hex[:8]

    # A retry with the same key returns the first answer: no second vehicle is created.
    key = str(uuid.uuid4())
    body = {"vehicle": {**vehicle, "name": f"Sample {run} A"}}
    first = client.request("POST", "/v1/vehicles", body, idempotency_key=key)
    retry = client.request("POST", "/v1/vehicles", body, idempotency_key=key)
    for letter in "BC":
        client.create("/v1/vehicles", {"vehicle": {**vehicle, "name": f"Sample {run} {letter}"}})

    names = [v["vehicle"]["name"] for v in client.pages("/v1/vehicles?limit=2")]
    try:
        client.request("GET", f"/v1/vehicles/{uuid.uuid4()}")
        missing = None
    except ApiError as error:
        missing = error.code
    print(json.dumps({
        "created": first.data["id"], "retried": retry.data["id"],
        "replayed": retry.headers.get("idempotent-replayed"),
        "listed": sorted(n for n in names if n.startswith(f"Sample {run}")),
        "missing": missing,
    }))  # fmt: skip


if __name__ == "__main__":
    main()
