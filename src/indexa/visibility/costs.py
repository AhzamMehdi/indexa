"""What AI visibility runs cost: estimates before a run, a price for every answer.

Rates come from ``pricing.json`` (OpenRouter's are read live when it can be
reached). When Indexa has no rate for a model it uses the provider's most
expensive known rate, so an estimate errs high rather than low.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from typing import Any

import httpx

HISTORY_MINIMUM = 5  # past answers needed before their averages replace the assumptions
OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
_LIVE_TTL = 3600.0
_live_cache: dict[str, Any] = {"at": 0.0, "rates": {}}


@lru_cache(maxsize=1)
def pricing() -> dict[str, Any]:
    return json.loads((resources.files("indexa.visibility") / "pricing.json").read_text(encoding="utf-8"))


def provider_info(provider: str) -> dict[str, Any]:
    try:
        return pricing()["providers"][provider]
    except KeyError:
        raise KeyError(f"AI visibility doesn't support {provider!r}") from None


@dataclass(frozen=True)
class Rates:
    input: float  # USD per million tokens
    output: float
    search: float  # USD per search request
    known: bool  # False when borrowed from the provider's most expensive model
    source: str
    long: dict[str, float] | None = None

    def cost(self, input_tokens: int, output_tokens: int, searches: int) -> float:
        input_rate, output_rate = self.input, self.output
        if self.long and input_tokens > self.long["above"]:
            input_rate, output_rate = self.long["input"], self.long["output"]
        return input_tokens * input_rate / 1e6 + output_tokens * output_rate / 1e6 + searches * self.search


def rates(provider: str, model: str) -> Rates:
    info = provider_info(provider)
    if info.get("free"):
        return Rates(0.0, 0.0, 0.0, True, info["source"])
    live = _live_cache["rates"].get(model) if provider == "openrouter" else None
    if live:
        return live
    entry = info["models"].get(model)
    if entry:
        return Rates(entry["input"], entry["output"], entry.get("search", info["search"]), True, info["source"], entry.get("long"))
    # Unknown model: be conservative.
    models = list(info["models"].values())
    worst_in = max((m["input"] for m in models), default=0.0)
    worst_out = max((m["output"] for m in models), default=0.0)
    worst_search = max([info["search"], *(m.get("search", 0.0) for m in models)])
    return Rates(worst_in, worst_out, worst_search, False, info["source"])


async def refresh_openrouter_rates(*, transport: httpx.AsyncBaseTransport | None = None) -> bool:
    """Read OpenRouter's public model list for current prices. No key is needed or sent."""
    if time.monotonic() - _live_cache["at"] < _LIVE_TTL and _live_cache["rates"]:
        return True
    try:
        async with httpx.AsyncClient(timeout=10.0, transport=transport) as client:
            response = await client.get(OPENROUTER_MODELS_URL)
        data = response.json().get("data", []) if response.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        return False
    fresh: dict[str, Rates] = {}
    for model in data if isinstance(data, list) else []:
        try:
            price = model["pricing"]
            prompt, completion = float(price["prompt"]), float(price["completion"])
            search = float(price.get("web_search") or 0.0)
        except (KeyError, TypeError, ValueError):
            continue
        if prompt < 0 or completion < 0:  # -1 marks routers whose price depends on the model chosen
            continue
        fresh[model["id"]] = Rates(prompt * 1e6, completion * 1e6, search, True, OPENROUTER_MODELS_URL)
    if fresh:
        _live_cache.update(at=time.monotonic(), rates=fresh)
    return bool(fresh)


def answer_cost(provider: str, model: str, usage: dict[str, Any]) -> tuple[float, bool]:
    """(cost in USD, whether it's the provider's own figure) for one answer."""
    reported = usage.get("reported_cost_usd")
    if isinstance(reported, (int, float)):
        return float(reported), True
    r = rates(provider, model)
    return r.cost(usage.get("input_tokens", 0), usage.get("output_tokens", 0), usage.get("searches", 0)), False


def estimate(
    engines: list[tuple[str, str]],
    answers_per_engine: int,
    history: dict[tuple[str, str], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Estimated cost of asking each (provider, model) engine ``answers_per_engine`` times."""
    rows = []
    for provider, model in engines:
        info = provider_info(provider)
        r = rates(provider, model)
        past = (history or {}).get((provider, model), [])
        if len(past) >= HISTORY_MINIMUM:
            n = len(past)
            per_answer = sum(answer_cost(provider, model, u)[0] for u in past) / n
            basis = f"average of your last {n} answers from this model"
            usage = {
                "input_tokens": round(sum(u.get("input_tokens", 0) for u in past) / n),
                "output_tokens": round(sum(u.get("output_tokens", 0) for u in past) / n),
                "searches": round(sum(u.get("searches", 0) for u in past) / n, 1),
            }
        else:
            usage = dict(info["assumed"])
            per_answer = r.cost(usage["input_tokens"], usage["output_tokens"], usage["searches"])
            basis = "free" if info.get("free") else "rough assumption about one web-search answer"
        rows.append(
            {
                "provider": provider,
                "model": model,
                "answers": answers_per_engine,
                "per_answer_usd": per_answer,
                "total_usd": per_answer * answers_per_engine,
                "usage_per_answer": usage,
                "rates": {"input": r.input, "output": r.output, "search": r.search},
                "rates_known": r.known,
                "basis": basis,
                "source": r.source,
            }
        )
    warnings = [
        f"No price data for {row['model']}: estimated with {provider_info(row['provider'])['label']}'s most expensive known rates."
        for row in rows
        if not row["rates_known"]
    ]
    return {
        "currency": "USD",
        "engines": rows,
        "total_usd": sum(row["total_usd"] for row in rows),
        "warnings": warnings,
        "prices_checked": pricing()["checked"],
    }
