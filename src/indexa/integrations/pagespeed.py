"""PageSpeed Insights API: Lighthouse lab data plus Chrome UX Report field data.

Lab data (one simulated load) and field data (real Chrome users over 28 days,
from CrUX) answer different questions and are always reported separately.
This is opt-in because it sends the audited URL to Google.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx

ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"

FIELD_METRICS = {
    "LARGEST_CONTENTFUL_PAINT_MS": ("lcp", "ms", 1),
    "INTERACTION_TO_NEXT_PAINT": ("inp", "ms", 1),
    "CUMULATIVE_LAYOUT_SHIFT_SCORE": ("cls", "score", 100),  # CrUX reports CLS x 100
    "FIRST_CONTENTFUL_PAINT_MS": ("fcp", "ms", 1),
    "EXPERIMENTAL_TIME_TO_FIRST_BYTE": ("ttfb", "ms", 1),
}
CORE_WEB_VITALS = ("lcp", "inp", "cls")
CATEGORY = {"FAST": "good", "AVERAGE": "needs_improvement", "SLOW": "poor"}
LAB_AUDITS = {
    "largest-contentful-paint": "lcp_ms",
    "cumulative-layout-shift": "cls",
    "total-blocking-time": "tbt_ms",
    "first-contentful-paint": "fcp_ms",
    "speed-index": "speed_index_ms",
}


def _field(experience: dict[str, Any] | None) -> dict[str, Any] | None:
    if not experience or not experience.get("metrics"):
        return None
    metrics = {}
    for key, (name, unit, divisor) in FIELD_METRICS.items():
        raw = experience["metrics"].get(key)
        if not raw or "percentile" not in raw:
            continue
        metrics[name] = {
            "p75": raw["percentile"] / divisor,
            "unit": unit,
            "category": CATEGORY.get(raw.get("category", ""), "unknown"),
        }
    if not metrics:
        return None
    return {"overall_category": CATEGORY.get(experience.get("overall_category", ""), None), "metrics": metrics}


def summarise(payload: dict[str, Any], url: str, strategy: str) -> dict[str, Any]:
    """Reduce a PageSpeed Insights response to the measurements the report keeps."""
    lighthouse = payload.get("lighthouseResult") or {}
    audits = lighthouse.get("audits") or {}
    score = ((lighthouse.get("categories") or {}).get("performance") or {}).get("score")
    lab = {"performance_score": round(score * 100) if isinstance(score, (int, float)) else None}
    for audit_id, name in LAB_AUDITS.items():
        value = (audits.get(audit_id) or {}).get("numericValue")
        lab[name] = round(value, 3) if isinstance(value, (int, float)) else None

    page_field = _field(payload.get("loadingExperience"))
    origin_field = _field(payload.get("originLoadingExperience"))
    field_source = None
    field_data = None
    if page_field and not (payload.get("loadingExperience") or {}).get("origin_fallback"):
        field_source, field_data = "url", page_field
    elif origin_field:
        field_source, field_data = "origin", origin_field

    return {
        "url": url,
        "strategy": strategy,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "lighthouse_version": lighthouse.get("lighthouseVersion"),
        "lab": lab,
        "field": {"source": field_source, **field_data} if field_data else None,
        "error": None,
    }


async def run_pagespeed(
    url: str,
    strategy: str,
    api_key: str | None = None,
    *,
    timeout: float = 90.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    params = {"url": url, "strategy": strategy, "category": "performance"}
    if api_key:
        params["key"] = api_key
    try:
        async with httpx.AsyncClient(timeout=timeout, transport=transport, trust_env=False) as client:
            response = await client.get(ENDPOINT, params=params)
        if response.status_code != 200:
            try:
                message = response.json().get("error", {}).get("message", "")
            except ValueError:
                message = ""
            error = f"PageSpeed Insights returned HTTP {response.status_code}" + (f": {message}" if message else "")
            if response.status_code == 429:
                error += " (quota exceeded; set PAGESPEED_API_KEY for a higher quota)"
            return _failure(url, strategy, error, api_key)
        return summarise(response.json(), url, strategy)
    except httpx.TimeoutException:
        return _failure(url, strategy, "PageSpeed Insights timed out", api_key)
    except (httpx.HTTPError, ValueError) as exc:
        return _failure(url, strategy, f"PageSpeed Insights request failed: {exc.__class__.__name__}", api_key)


def _failure(url: str, strategy: str, error: str, api_key: str | None) -> dict[str, Any]:
    if api_key:
        error = error.replace(api_key, "***")
    return {
        "url": url,
        "strategy": strategy,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "lighthouse_version": None,
        "lab": None,
        "field": None,
        "error": error,
    }
