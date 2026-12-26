"""Verify a TLO webhook request in Python, with the standard library only.

Use it in your receiver before trusting a request (docs/integration/webhooks.md):

1. Read the raw body as bytes, before any JSON parsing.
2. Call :func:`verify` with the webhook's secret (``whsec_...``), the ``TLO-Signature``
   header and that body.
3. Refuse the request (answer 400) when it returns False; otherwise answer 2xx quickly and
   use ``TLO-Event-Id`` to ignore an event you already handled.

Run as a script, it reads ``{"secret", "header", "body", "now"}`` as JSON from standard input
and prints ``{"valid": true|false}``. The project runs it against real deliveries in CI.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import sys
import time

#: Largest accepted distance between the signature time and this clock (s).
TOLERANCE_S = 300


def verify(secret: str, header: str, body: bytes, now: float | None = None,
           tolerance_s: int = TOLERANCE_S) -> bool:  # fmt: skip
    """True if ``header`` signs ``body`` with ``secret`` and is recent enough.

    Args:
        secret: The webhook's secret, ``whsec_...``.
        header: The ``TLO-Signature`` header: ``t=<unix seconds>,v1=<hex>``.
        body: The raw request body.
        now: The current Unix time (default: this clock).
        tolerance_s: Largest accepted age or advance of ``t`` (s), against replays.
    """
    stamp: int | None = None
    signatures: list[str] = []
    for part in header.split(","):
        name, _, value = part.strip().partition("=")
        if name == "t" and stamp is None and re.fullmatch(r"[0-9]{1,12}", value):
            stamp = int(value)
        elif name == "v1" and re.fullmatch(r"[0-9a-f]{64}", value):
            signatures.append(value)
    if stamp is None or not signatures:
        return False
    if abs((time.time() if now is None else now) - stamp) > tolerance_s:
        return False
    expected = hmac.new(secret.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, s) for s in signatures)


def main() -> None:
    """Read a request as JSON from standard input and print whether it verifies."""
    request = json.load(sys.stdin)
    valid = verify(request["secret"], request["header"], request["body"].encode(),
                   now=request.get("now"))  # fmt: skip
    print(json.dumps({"valid": valid}))


if __name__ == "__main__":
    main()
