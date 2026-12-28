"""Change over time: comparing AI visibility runs.

Two runs are compared only on what they have in common: answers to the
same question (same text and language) from the same engine. Changing the
pack, a variable or the engines between runs therefore shrinks what can be
compared instead of mixing different questions into one number.

A change is the difference between two rates with a 95% interval
(Newcombe's hybrid score method, built from the two Wilson intervals). It
is called "up" or "down" only when the interval excludes zero; otherwise
the samples are too small to tell, which is common with a few samples per
question.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from indexa.visibility import store
from indexa.visibility.analysis import ANSWERED, analyse
from indexa.visibility.brand import BrandProfile, normalise, parse_profile
from indexa.visibility.packs import language_name
from indexa.visibility.stats import rate, wilson

METRICS = ("mentioned", "cited", "in_sources", "first_named")


def difference(k_before: int, n_before: int, k_after: int, n_after: int) -> dict[str, Any] | None:
    """after minus before, with a 95% interval; None when either side has no answers."""
    before, after = wilson(k_before, n_before), wilson(k_after, n_after)
    if before is None or after is None:
        return None
    p_before, p_after = k_before / n_before, k_after / n_after
    change = p_after - p_before
    low = change - math.sqrt((p_after - after[0]) ** 2 + (before[1] - p_before) ** 2)
    high = change + math.sqrt((after[1] - p_after) ** 2 + (p_before - before[0]) ** 2)
    verdict = "up" if low > 0 else "down" if high < 0 else "unclear"
    return {"change": change, "low": max(-1.0, low), "high": min(1.0, high), "verdict": verdict}


def _key(sample: dict[str, Any]) -> tuple[str, str, str]:
    return sample["engine"], sample["language"], " ".join(sample["prompt"].split())


def _flags(found: dict[str, Any]) -> dict[str, bool]:
    return {
        "mentioned": found["mentioned"],
        "cited": found["cited"],
        "in_sources": found["in_sources"],
        "first_named": found["position"] == 1,
    }


def _measure(rows: list[dict[str, Any]], names: list[str]) -> dict[str, Any]:
    n = len(rows)
    out = {m: rate(sum(r["flags"][m] for r in rows), n) for m in METRICS}
    out["competitors"] = {name: rate(sum(r["competitors"][name]["mentioned"] for r in rows), n) for name in names}
    return out


def _change(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for metric in METRICS:
        b, a = before[metric], after[metric]
        out[metric] = {"before": b, "after": a, "change": difference(b["k"], b["n"], a["k"], a["n"])}
    out["competitors"] = {
        name: {"before": b, "after": after["competitors"][name], "change": difference(b["k"], b["n"], after["competitors"][name]["k"], after["competitors"][name]["n"])}
        for name, b in before["competitors"].items()
    }
    return out


def compare(
    before_run: dict[str, Any],
    before_samples: list[dict[str, Any]],
    after_run: dict[str, Any],
    after_samples: list[dict[str, Any]],
    profile: BrandProfile | None = None,
) -> dict[str, Any]:
    """How visibility changed between two runs, on the questions they share."""
    profile = profile or parse_profile(after_run["brand"])  # one profile for both, so matching is identical
    names = [c.name for c in profile.competitors]

    def rows(samples: list[dict[str, Any]]) -> dict[tuple, list[dict[str, Any]]]:
        grouped: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
        for s in samples:
            if s.get("outcome") in ANSWERED and not s.get("branded"):
                found = analyse(s, profile)
                grouped[_key(s)].append({"sample": s, "flags": _flags(found), "competitors": found["competitors"]})
        return grouped

    before, after = rows(before_samples), rows(after_samples)
    shared = sorted(set(before) & set(after))
    before_rows = [r for k in shared for r in before[k]]
    after_rows = [r for k in shared for r in after[k]]
    labels = {e["id"]: e.get("label", e["id"]) for e in [*before_run.get("engines", []), *after_run.get("engines", [])]}

    def grouped_by(index: int) -> list[str]:
        return sorted({k[index] for k in shared})

    by_engine = []
    for engine in grouped_by(0):
        b = [r for k in shared if k[0] == engine for r in before[k]]
        a = [r for k in shared if k[0] == engine for r in after[k]]
        by_engine.append({"engine": engine, "label": labels.get(engine, engine), **_change(_measure(b, names), _measure(a, names))})

    by_language = []
    for language in grouped_by(1):
        b = [r for k in shared if k[1] == language for r in before[k]]
        a = [r for k in shared if k[1] == language for r in after[k]]
        by_language.append({"language": language, "name": language_name(language), **_change(_measure(b, names), _measure(a, names))})

    by_prompt = []
    for key in shared:
        b, a = _measure(before[key], names), _measure(after[key], names)
        by_prompt.append(
            {
                "engine": key[0],
                "language": key[1],
                "prompt": key[2],
                "mentioned": {"before": b["mentioned"], "after": a["mentioned"], "change": difference(b["mentioned"]["k"], b["mentioned"]["n"], a["mentioned"]["k"], a["mentioned"]["n"])},
            }
        )

    def side(run: dict[str, Any], grouped: dict) -> dict[str, Any]:
        return {
            "id": run["id"],
            "created_at": run.get("created_at"),
            "pack": (run.get("pack") or {}).get("name"),
            "answers": sum(len(v) for v in grouped.values()),
            "compared_answers": sum(len(grouped[k]) for k in shared),
        }

    return {
        "schema_version": 1,
        "brand": profile.name,
        "before": side(before_run, before),
        "after": side(after_run, after),
        "questions_compared": len(shared),
        "only_before": len(set(before) - set(after)),
        "only_after": len(set(after) - set(before)),
        "overall": _change(_measure(before_rows, names), _measure(after_rows, names)),
        "by_engine": by_engine,
        "by_language": by_language,
        "by_prompt": by_prompt,
        "note": "Only questions asked of the same engine in both runs are compared, without the ones that name the brand. "
        "A change is called up or down only when its 95% interval excludes zero.",
    }


def compare_saved(before_id: str, after_id: str, profile: BrandProfile | None = None) -> dict[str, Any]:
    before_run, after_run = store.load_run(before_id), store.load_run(after_id)
    if (before_run.get("created_at") or "") > (after_run.get("created_at") or ""):
        before_run, after_run = after_run, before_run
    return compare(before_run, store.load_samples(before_run["id"]), after_run, store.load_samples(after_run["id"]), profile)


def trend(brand_name: str, limit: int = 50) -> dict[str, Any]:
    """Every saved run for a brand, oldest first, with its headline rates.

    Runs with different packs or engines ask different questions, so each
    point says what it measured; use :func:`compare` for like-for-like changes."""
    wanted = normalise(brand_name.strip())
    points = []
    for summary in store.list_runs(limit=500):
        if normalise(summary.get("brand") or "") != wanted:
            continue
        run = store.load_run(summary["id"])
        profile = parse_profile(run["brand"])
        answered = [s for s in store.load_samples(run["id"]) if s.get("outcome") in ANSWERED and not s.get("branded")]
        found = [_flags(analyse(s, profile)) for s in answered]
        n = len(found)
        points.append(
            {
                "id": run["id"],
                "created_at": run.get("created_at"),
                "status": run.get("status"),
                "pack": (run.get("pack") or {}).get("name"),
                "engines": [e.get("label", e["id"]) for e in run.get("engines", [])],
                "answers": n,
                **{m: rate(sum(f[m] for f in found), n) for m in ("mentioned", "cited")},
            }
        )
    points.sort(key=lambda point: (point["created_at"] or "", point["id"]))
    return {"brand": brand_name, "runs": points[-limit:]}
