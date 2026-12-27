"""Rates with their uncertainty.

AI answers vary from run to run, so a rate from a handful of samples is
only a rough measurement. Every rate Indexa reports carries a 95% Wilson
score interval, which behaves sensibly for small samples and for rates
near 0% or 100% (unlike the plain "p ± 1.96·SE" interval).
"""

from __future__ import annotations

import math
from typing import Any

Z95 = 1.959963984540054


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float] | None:
    """95% Wilson score interval for k successes out of n, or None when n is 0."""
    if n <= 0:
        return None
    if not 0 <= k <= n:
        raise ValueError("k must be between 0 and n")
    p = k / n
    z2 = z * z
    denominator = 1 + z2 / n
    centre = (p + z2 / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


def rate(k: int, n: int) -> dict[str, Any]:
    """A rate as reported: count, total, share and its 95% interval."""
    interval = wilson(k, n)
    return {
        "k": k,
        "n": n,
        "rate": (k / n) if n else None,
        "low": interval[0] if interval else None,
        "high": interval[1] if interval else None,
    }


def describe(r: dict[str, Any]) -> str:
    """'40% (2/5, 95% CI 12–77%)', or 'no answers' when nothing was measured."""
    if not r["n"]:
        return "no answers"
    return f"{r['rate']:.0%} ({r['k']}/{r['n']}, 95% CI {r['low']:.0%}–{r['high']:.0%})"
