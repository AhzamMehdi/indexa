"""In-memory sliding-window rate limiter, keyed by client and bucket.

Good enough for a single-process deployment. A multi-worker deployment
needs a shared store (Redis, as planned in the PRD) instead.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, limits: dict[str, tuple[int, float]], clock=time.monotonic):
        """``limits`` maps bucket name -> (max requests, window in seconds)."""
        self.limits = limits
        self._clock = clock
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def check(self, bucket: str, client: str) -> float | None:
        """Record a hit. Return None if allowed, else seconds until the next slot frees up."""
        limit, window = self.limits[bucket]
        now = self._clock()
        hits = self._hits[(bucket, client)]
        while hits and now - hits[0] >= window:
            hits.popleft()
        if len(hits) >= limit:
            return window - (now - hits[0])
        hits.append(now)
        return None
