"""From stored answers to measurements (V0-024, V0-025, V0-026).

Everything here is recomputed from the stored samples, so a report can be
rebuilt after the brand profile changes (say, a new alias) without asking
the AI engines again.

Definitions, per answered sample:

* mentioned: the brand's name, an alias or its domain appears in the answer.
* cited: a source the answer cites is on the brand's site (or a subdomain).
* in sources: a result the engine looked at is on the brand's site.
* position: 1 if the brand is the first of the tracked brands (yours and
  competitors) the answer names, 2 if one competitor comes first, and so on.

Headline rates use only prompts that don't name the brand: when a prompt
asks "What is Acme?", a mention says nothing about visibility.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any

from indexa.visibility import DISCLAIMER

MANUAL_DISCLAIMER = (
    "Answers were pasted by hand from the apps, so they reflect that account's history, settings, location and "
    "personalisation at the time. Links count as citations only where the copied answer kept them. AI answers vary "
    "between chats: rates describe this sample only, with 95% intervals showing how uncertain they are."
)
from indexa.visibility.brand import BrandProfile, Entity, Matcher, normalise, same_site
from indexa.visibility.packs import language_name
from indexa.visibility.stats import rate

ANSWERED = ("answered", "truncated")
MAX_EXCERPTS = 24
_SENTENCE = re.compile(r"(?<=[.!?।])\s+|\n+")


def _first_positions(text_n: str, entities: list[Entity]) -> list[int | None]:
    return [Matcher(e.names).first(text_n) for e in entities]


def analyse(sample: dict[str, Any], profile: BrandProfile) -> dict[str, Any]:
    """Mentions, citations and position of the brand and competitors in one answer."""
    text = sample.get("text") or ""
    text_n = normalise(text)
    entities = [profile.brand, *profile.competitors]
    positions = _first_positions(text_n, entities)
    brand_pos = positions[0]
    mentioned_positions = sorted(p for p in positions if p is not None)
    position = mentioned_positions.index(brand_pos) + 1 if brand_pos is not None else None

    def on_site(links: list[dict[str, str]], entity: Entity) -> bool:
        return bool(entity.domain) and any(same_site(link.get("domain", ""), entity.domain) for link in links)

    citations = sample.get("citations") or []
    sources = sample.get("sources") or []
    return {
        "mentioned": brand_pos is not None,
        "mentions": Matcher(profile.brand.names).count(text_n),
        "position": position,
        "cited": on_site(citations, profile.brand),
        "in_sources": on_site(sources, profile.brand),
        "competitors": {
            c.name: {"mentioned": positions[i + 1] is not None, "cited": on_site(citations, c)}
            for i, c in enumerate(profile.competitors)
        },
    }


def excerpts(text: str, entity: Entity, limit: int = 2) -> list[str]:
    """Sentences of an answer that name the entity, for reading how it's described."""
    matcher = Matcher(entity.names)
    out = []
    for sentence in _SENTENCE.split(text):
        sentence = sentence.strip()
        if sentence and matcher.first(normalise(sentence)) is not None:
            out.append(sentence if len(sentence) <= 400 else sentence[:397] + "...")
            if len(out) >= limit:
                break
    return out


def _group_rates(rows: list[tuple[dict, dict]], profile: BrandProfile) -> dict[str, Any]:
    n = len(rows)
    positions = [a["position"] for _, a in rows if a["position"]]
    return {
        "answers": n,
        "mentioned": rate(sum(a["mentioned"] for _, a in rows), n),
        "cited": rate(sum(a["cited"] for _, a in rows), n),
        "in_sources": rate(sum(a["in_sources"] for _, a in rows), n),
        "first_named": rate(sum(1 for p in positions if p == 1), n),
        "average_position": (sum(positions) / len(positions)) if positions else None,
        "competitors": {
            c.name: {
                "mentioned": rate(sum(a["competitors"][c.name]["mentioned"] for _, a in rows), n),
                "cited": rate(sum(a["competitors"][c.name]["cited"] for _, a in rows), n),
            }
            for c in profile.competitors
        },
    }


def build_report(run: dict[str, Any], samples: list[dict[str, Any]], profile: BrandProfile) -> dict[str, Any]:
    engines = {e["id"]: e for e in run.get("engines", [])}
    analysed = [(s, analyse(s, profile)) for s in samples if s.get("outcome") in ANSWERED]
    unbranded = [(s, a) for s, a in analysed if not s.get("branded")]
    branded = [(s, a) for s, a in analysed if s.get("branded")]

    outcomes: dict[str, Counter] = defaultdict(Counter)
    for s in samples:
        outcomes[s["engine"]][s.get("outcome", "error")] += 1

    by_engine = []
    for engine_id, engine in engines.items():
        rows = [(s, a) for s, a in unbranded if s["engine"] == engine_id]
        by_engine.append(
            {
                "engine": engine_id,
                "label": engine.get("label", engine_id),
                "web_search": engine.get("web_search", True),
                **_group_rates(rows, profile),
                "outcomes": dict(outcomes.get(engine_id, {})),
                "cost_usd": sum(s.get("cost_usd") or 0.0 for s in samples if s["engine"] == engine_id),
            }
        )

    languages = sorted({s["language"] for s, _ in analysed})
    by_language = [
        {"language": lang, "name": language_name(lang), **_group_rates([(s, a) for s, a in unbranded if s["language"] == lang], profile)}
        for lang in languages
    ]

    prompt_rows: dict[tuple[str, str, str], list] = defaultdict(list)
    prompt_text: dict[tuple[str, str], str] = {}
    for s, a in analysed:
        prompt_rows[(s["intent"], s["language"], s["engine"])].append(a)
        prompt_text[(s["intent"], s["language"])] = s["prompt"]
    by_prompt = [
        {
            "intent": intent,
            "language": lang,
            "engine": engine_id,
            "prompt": prompt_text[(intent, lang)],
            "branded": any(s.get("branded") for s, _ in analysed if s["intent"] == intent and s["language"] == lang),
            "mentioned": rate(sum(a["mentioned"] for a in rows), len(rows)),
            "cited": rate(sum(a["cited"] for a in rows), len(rows)),
        }
        for (intent, lang, engine_id), rows in sorted(prompt_rows.items())
    ]

    cited_domains: Counter = Counter()
    for s, _ in analysed:
        for domain in {c.get("domain", "") for c in s.get("citations") or []}:
            if domain:
                cited_domains[domain] += 1
    tracked = {profile.brand.domain: profile.brand.name} | {c.domain: c.name for c in profile.competitors if c.domain}

    def owner(domain: str) -> str | None:
        return next((name for d, name in tracked.items() if d and same_site(domain, d)), None)

    top_domains = [
        {"domain": d, "answers": k, "share": k / len(analysed) if analysed else 0.0, "tracked": owner(d)}
        for d, k in cited_domains.most_common(20)
    ]

    representation = []
    for s, a in analysed:
        if a["mentioned"]:
            for sentence in excerpts(s.get("text") or "", profile.brand):
                representation.append(
                    {"engine": s["engine"], "language": s["language"], "intent": s["intent"], "branded": bool(s.get("branded")), "text": sentence}
                )
        if len(representation) >= MAX_EXCERPTS:
            break

    reported = [s for s in samples if s.get("cost_reported")]
    return {
        "schema_version": 1,
        "run": {
            **{k: run.get(k) for k in ("id", "created_at", "finished_at", "status", "stop_reason", "samples_per_prompt", "location", "budget_usd", "variables", "planned")},
            "mode": run.get("mode", "api"),
            "engines": [e["id"] for e in run.get("engines", [])],
            "apps": [e["model"] for e in run.get("engines", []) if e.get("provider") == "app"],
        },
        "brand": profile.to_dict(),
        "pack": run.get("pack"),
        "totals": {
            "samples": len(samples),
            "answered": len(analysed),
            "unbranded_answers": len(unbranded),
            "branded_answers": len(branded),
            "outcomes": dict(sum(outcomes.values(), Counter())),
        },
        "overall": _group_rates(unbranded, profile),
        "branded": _group_rates(branded, profile) if branded else None,
        "by_engine": by_engine,
        "by_language": by_language,
        "by_prompt": by_prompt,
        "top_cited_domains": top_domains,
        "representation": representation,
        "official_descriptions": list(profile.official_descriptions),
        "cost": {
            "estimated_usd": (run.get("estimate") or {}).get("total_usd"),
            "spent_usd": sum(s.get("cost_usd") or 0.0 for s in samples),
            "provider_reported_answers": len(reported),
            "note": "Costs reported by the provider are used where available (OpenRouter); the rest are calculated from token "
            "and search counts at the rates in pricing.json.",
        },
        "errors": [
            {"engine": s["engine"], "intent": s["intent"], "language": s["language"], "error": s.get("error", "")}
            for s in samples
            if s.get("outcome") == "error"
        ][:20],
        "disclaimer": MANUAL_DISCLAIMER if run.get("mode") == "manual" else DISCLAIMER,
    }
