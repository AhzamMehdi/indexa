"""Baseline against after, treatment against control.

Observations dated before the first recorded change are the baseline; the rest
come after it. For each group (treatment, control) and each page, the
baseline rate is compared with the after rate: the change has a 95% interval
(Newcombe's method, as in :mod:`indexa.visibility.compare`). The treatment's
change minus the control's (a difference in differences) has an interval
combined the same way from the two changes' intervals; it is an
approximation, and it is called real only when it excludes zero.

A group's rate pools its pages: hits over answers, summed across pages and
observations, so it is the share of page-and-answer pairs in which the page
was cited.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from indexa.experiments.model import METRICS, ROLES, page_key
from indexa.visibility.compare import difference
from indexa.visibility.stats import describe, rate

FEW_ANSWERS = 30  # below this, per group and phase, intervals are wide


def _week(day: str) -> str:
    d = date.fromisoformat(day)
    return (d - timedelta(days=d.weekday())).isoformat()


def _sum(observations: list[dict[str, Any]]) -> tuple[int, int]:
    return sum(o["k"] for o in observations), sum(o["n"] for o in observations)


def _compare(baseline: list[dict[str, Any]], after: list[dict[str, Any]]) -> dict[str, Any]:
    kb, nb = _sum(baseline)
    ka, na = _sum(after)
    return {"baseline": rate(kb, nb), "after": rate(ka, na), "change": difference(kb, nb, ka, na) if nb and na else None}


def _did(treatment: dict[str, Any] | None, control: dict[str, Any] | None) -> dict[str, Any] | None:
    if not treatment or not control:
        return None
    t, c = treatment["change"], control["change"]
    value = t - c
    low = value - math.sqrt((t - treatment["low"]) ** 2 + (control["high"] - c) ** 2)
    high = value + math.sqrt((treatment["high"] - t) ** 2 + (c - control["low"]) ** 2)
    verdict = "treatment ahead" if low > 0 else "treatment behind" if high < 0 else "unclear"
    return {"difference": value, "low": max(-2.0, low), "high": min(2.0, high), "verdict": verdict}


def analyse(experiment: dict[str, Any]) -> dict[str, Any]:
    start = experiment["changes"][0]["date"] if experiment["changes"] else None
    roles = {page_key(p["url"]): p["role"] for p in experiment["pages"]}
    by_page: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for obs in experiment["observations"]:
        by_page[page_key(obs["page"])].append(obs)

    def split(observations: list[dict[str, Any]]):
        baseline = [o for o in observations if start is None or o["date"] < start]
        after = [o for o in observations if start is not None and o["date"] >= start]
        return baseline, after

    groups: dict[str, Any] = {}
    pages = []
    for role in ROLES:
        observations = [o for o in experiment["observations"] if roles.get(page_key(o["page"])) == role]
        baseline, after = split(observations)
        groups[role] = {**_compare(baseline, after), "observations": len(observations)}
    for page in experiment["pages"]:
        baseline, after = split(by_page.get(page_key(page["url"]), []))
        pages.append({"url": page["url"], "role": page["role"], "label": page.get("label", ""), **_compare(baseline, after)})

    weekly: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for obs in experiment["observations"]:
        role = roles.get(page_key(obs["page"]))
        if role:
            weekly[(_week(obs["date"]), role)].append(obs)
    weeks = sorted({w for w, _ in weekly})
    series = [
        {
            "week": w,
            "phase": "baseline" if start is None or w < _week(start) else ("change" if w == _week(start) else "after"),
            **{role: rate(*_sum(weekly.get((w, role), []))) if weekly.get((w, role)) else None for role in ROLES},
        }
        for w in weeks
    ]

    notes = []
    if not experiment["observations"]:
        status = "no observations yet"
        notes.append("Record a baseline: measure every page a few times before changing anything.")
    elif start is None:
        status = "baseline"
        notes.append("No change recorded yet. When you change the treatment pages, record the date.")
    elif not any(o["date"] >= start for o in experiment["observations"]):
        status = "waiting for measurements after the change"
    else:
        status = "running"
    if start and not any(o["date"] < start for o in experiment["observations"]):
        notes.append("There's no baseline before the first change, so nothing can be compared.")
    for role in ROLES:
        for phase in ("baseline", "after"):
            n = groups[role][phase]["n"]
            if 0 < n < FEW_ANSWERS:
                notes.append(f"The {role} pages have only {n} answers {'before' if phase == 'baseline' else 'after'} the change; their interval is wide.")
    notes.append(
        "AI answers vary from run to run, and other things change at the same time (the engines, other sites). "
        "The control pages are there to show that background change; the comparison can't prove the change caused a difference."
    )
    return {
        "schema_version": 1,
        "experiment": {k: experiment.get(k) for k in ("id", "name", "hypothesis", "site", "metric", "created_at", "updated_at")},
        "metric": METRICS[experiment["metric"]],
        "status": status,
        "change_date": start,
        "changes": experiment["changes"],
        "groups": groups,
        "difference_in_differences": _did(groups["treatment"]["change"], groups["control"]["change"]),
        "pages": pages,
        "weekly": series,
        "notes": notes,
    }


def _pct(value: float | None) -> str:
    return "–" if value is None else f"{value * 100:+.0f} pts" if value else "0 pts"


def to_markdown(result: dict[str, Any]) -> str:
    e = result["experiment"]
    lines = [f"# Experiment: {e['name']}", "", f"`{e['id']}` · {e['site']} · {result['status']}", ""]
    if e.get("hypothesis"):
        lines += [f"**Hypothesis:** {e['hypothesis']}", ""]
    lines += [f"Measured: how often each page is {result['metric']} (k of n answers, with a 95% interval).", ""]
    if result["changes"]:
        lines += ["## Changes", ""] + [f"- {c['date']}: {c['description']}" for c in result["changes"]] + [""]
    lines += ["## Treatment against control", "", "| Group | Baseline | After | Change |", "|---|---|---|---|"]
    for role in ROLES:
        g = result["groups"][role]
        change = g["change"]
        shown = f"{_pct(change['change'])} ({change['low'] * 100:+.0f} to {change['high'] * 100:+.0f}), {change['verdict']}" if change else "–"
        lines.append(f"| {role.title()} | {describe(g['baseline'])} | {describe(g['after'])} | {shown} |")
    lines.append("")
    did = result["difference_in_differences"]
    if did:
        lines += [
            f"**Treatment's change minus control's:** {_pct(did['difference'])} "
            f"(95% interval {did['low'] * 100:+.0f} to {did['high'] * 100:+.0f} pts): {did['verdict']}.",
            "",
        ]
    lines += ["## Pages", "", "| Page | Role | Baseline | After |", "|---|---|---|---|"]
    for p in result["pages"]:
        lines.append(f"| {p['url']} | {p['role']} | {describe(p['baseline'])} | {describe(p['after'])} |")
    lines.append("")
    if result["weekly"]:
        lines += ["## By week", "", "| Week of | Phase | Treatment | Control |", "|---|---|---|---|"]
        for w in result["weekly"]:
            lines.append(f"| {w['week']} | {w['phase']} | {describe(w['treatment']) if w['treatment'] else '–'} | {describe(w['control']) if w['control'] else '–'} |")
        lines.append("")
    lines += ["## Notes", ""] + [f"- {n}" for n in result["notes"]]
    return "\n".join(lines).rstrip() + "\n"
