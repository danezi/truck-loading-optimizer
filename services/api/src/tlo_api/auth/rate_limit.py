"""Request rate limit per API key (P2.19; IN-01, SE-02; ADR-0052).

A token bucket per key: it holds at most ``rate_per_min`` requests and refills at
``rate_per_min / 60`` per second, so a client may burst up to one minute's worth and then
keeps the steady rate. A request beyond it gets 429 with ``Retry-After``.

The buckets live in the memory of one API process: with several processes, each one counts on
its own, so the effective limit is the setting times the number of processes. ADR-0052 records
this limit of the design; a shared store comes with horizontal scaling.

Example:
    >>> limiter = KeyRateLimiter(2, clock=lambda: 0.0)
    >>> limiter.take("k"), limiter.take("k"), limiter.take("k") > 0
    (0.0, 0.0, True)
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from typing import Final

__all__ = ["MAX_TRACKED", "KeyRateLimiter"]

#: Buckets kept before the full ones (keys idle for a minute or more) are forgotten.
MAX_TRACKED: Final = 10_000


class KeyRateLimiter:
    """Token buckets per API key; thread-safe (sync routes run in a thread pool)."""

    def __init__(self, rate_per_min: int, *, clock: Callable[[], float] | None = None) -> None:
        """Allow ``rate_per_min`` requests per key and minute; ``clock`` in seconds (tests)."""
        if rate_per_min < 1:
            raise ValueError("rate_per_min must be at least 1")
        self.capacity = float(rate_per_min)
        self.refill_per_s = rate_per_min / 60.0
        self.clock = clock or time.monotonic
        self._buckets: dict[str, tuple[float, float]] = {}  # key -> (tokens, time)
        self._lock = threading.Lock()
        self._swept = float("-inf")

    def take(self, key: str) -> float:
        """Count one request of ``key``.

        Returns:
            0 when the request may go on; else the seconds to wait before the next one is
            allowed (the request is not counted).
        """
        with self._lock:
            now = self.clock()
            tokens, then = self._buckets.get(key, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - then) * self.refill_per_s)
            if tokens < 1.0:
                self._buckets[key] = (tokens, now)
                return (1.0 - tokens) / self.refill_per_s
            self._buckets[key] = (tokens - 1.0, now)
            # Bounded in practice (at most 50 keys per tenant); the sweep is O(n), so it runs at
            # most once a second even if every bucket stays busy.
            if len(self._buckets) > MAX_TRACKED and now - self._swept >= 1.0:
                self._swept = now
                self._forget_full(now)
            return 0.0

    def _forget_full(self, now: float) -> None:
        # A bucket that has refilled completely carries no information: dropping it changes
        # nothing for its key and bounds the memory.
        full = [k for k, (tokens, then) in self._buckets.items()
                if tokens + (now - then) * self.refill_per_s >= self.capacity]  # fmt: skip
        for key in full:
            del self._buckets[key]

    @staticmethod
    def retry_after(wait_s: float) -> str:
        """The ``Retry-After`` value for a wait: whole seconds, at least 1."""
        return str(max(1, math.ceil(wait_s)))
