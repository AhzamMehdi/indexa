"""AI visibility reports as Markdown and plain text.

AI answers, provider error messages and pack text are outside text, so
everything inserted into the Markdown is escaped: an answer containing
``![x](https://tracker.example/pixel.png)`` or ``<img src=...>`` shows as
text instead of loading an image when the report is opened in a viewer.
"""

from __future__ import annotations

import re
from typing import Any

from indexa.visibility.stats import describe


def _pct(r: dict[str, Any]) -> str:
    return "–" if not r["n"] else f"{r['rate']:.0%} ({r['k']}/{r['n']})"


def _interval(r: dict[str, Any]) -> str:
    return "–" if not r["n"] else f"{r['low']:.0%}–{r['high']:.0%}"


_MARKUP = re.compile(r"([\\\[\]|`])")


def _escape(text: Any) -> str:
    """Plain text for Markdown: no links, images, HTML, code spans or table breaks."""
    text = str(text if text is not None else "")
    text = _MARKUP.sub(r"\\\1", text).replace("<", "&lt;")
    return " ".join(text.split())


def to_markdown(report: dict[str, Any]) -> str:
    run, brand, totals = report["run"], report["brand"], report["totals"]
    lines = [
        f"# AI visibility: {_escape(brand['brand_name'])}",
        "",
        f"Run `{run['id']}` · {run['created_at']} · status: {run['status']}"
        + (f" ({run['stop_reason']})" if run.get("stop_reason") else ""),
        "",
        f"Prompt pack: {_escape(report['pack']['name'])} (v{_escape(report['pack']['version'])})"
        + (f" · location: {', '.join(f'{k} {v}' for k, v in run['location'].items())}" if run.get("location") else ""),
        (
            f"Answers: {totals['answered']} of {run.get('planned') or totals['samples']} pasted from the apps"
            if run.get("mode") == "manual"
            else f"Answers: {totals['answered']} of {totals['samples']} requests answered"
        )
        + f" ({totals['unbranded_answers']} to prompts that don't name the brand)"
        f" · {run['samples_per_prompt']} samples per prompt",
        "",
        f"> {report['disclaimer']}",
        "",
        "## Headline",
        "",
        "Prompts that don't name the brand, all engines together:",
        "",
        f"- Mentioned: {describe(report['overall']['mentioned'])}",
        f"- Brand's site cited: {describe(report['overall']['cited'])}",
        f"- Brand's site among the sources looked at: {describe(report['overall']['in_sources'])}",
        f"- Named before every competitor: {describe(report['overall']['first_named'])}",
        "",
        "## By engine",
        "",
        "| Engine | Answers | Mentioned | 95% CI | Cited | 95% CI | Avg. position |",
        "|---|---|---|---|---|---|---|",
    ]
    for e in report["by_engine"]:
        position = f"{e['average_position']:.1f}" if e["average_position"] else "–"
        label = e["label"] + ("" if e["web_search"] else " (no web search)")
        lines.append(
            f"| {_escape(label)} | {e['answers']} | {_pct(e['mentioned'])} | {_interval(e['mentioned'])} | "
            f"{_pct(e['cited'])} | {_interval(e['cited'])} | {position} |"
        )
    if len(report["by_language"]) > 1:
        lines += ["", "## By language", "", "| Language | Answers | Mentioned | 95% CI | Cited |", "|---|---|---|---|---|"]
        for lang in report["by_language"]:
            lines.append(
                f"| {lang['name']} | {lang['answers']} | {_pct(lang['mentioned'])} | {_interval(lang['mentioned'])} | {_pct(lang['cited'])} |"
            )
    competitors = report["overall"]["competitors"]
    if competitors:
        lines += ["", "## Competitors", "", "| Brand | Mentioned | Cited |", "|---|---|---|"]
        lines.append(f"| **{_escape(brand['brand_name'])}** | {_pct(report['overall']['mentioned'])} | {_pct(report['overall']['cited'])} |")
        for name, r in competitors.items():
            lines.append(f"| {_escape(name)} | {_pct(r['mentioned'])} | {_pct(r['cited'])} |")
    lines += ["", "## By prompt", "", "| Prompt | Language | Engine | Mentioned | Cited |", "|---|---|---|---|---|"]
    for row in report["by_prompt"]:
        prompt = _escape(row["prompt"]) + (" *(names the brand)*" if row["branded"] else "")
        lines.append(f"| {prompt} | {_escape(row['language'])} | {_escape(row['engine'])} | {_pct(row['mentioned'])} | {_pct(row['cited'])} |")
    if report["top_cited_domains"]:
        lines += ["", "## Most cited sites", "", "| Site | Answers citing it | |", "|---|---|---|"]
        for d in report["top_cited_domains"]:
            lines.append(f"| {_escape(d['domain'])} | {d['answers']} ({d['share']:.0%}) | {_escape(d['tracked'] or '')} |")
    if report["representation"]:
        lines += ["", "## How answers describe the brand", "", "Sentences naming the brand, for you to check against how you describe it."]
        if report["official_descriptions"]:
            lines += ["", "Your description:", *[f"> {_escape(d)}" for d in report["official_descriptions"]]]
        lines.append("")
        for item in report["representation"]:
            lines.append(f"- *{_escape(item['engine'])}, {_escape(item['language'])}, {_escape(item['intent'])}*: {_escape(item['text'])}")
    if report["errors"]:
        lines += ["", "## Errors", ""]
        lines += [f"- {_escape(e['engine'])} · {_escape(e['intent'])} ({_escape(e['language'])}): {_escape(e['error'])}" for e in report["errors"]]
    cost = report["cost"]
    if report["run"].get("mode") == "manual":
        lines += ["", "## Cost", "", "None: the answers were pasted by hand from the apps.", ""]
    else:
        estimated = f"${cost['estimated_usd']:.2f}" if cost["estimated_usd"] is not None else "not estimated"
        lines += ["", "## Cost", "", f"Spent about ${cost['spent_usd']:.2f} (estimated beforehand: {estimated}). {cost['note']}", ""]
    return "\n".join(lines)


def summary_text(report: dict[str, Any]) -> str:
    """A few lines for the terminal after a run."""
    overall = report["overall"]
    lines = [
        f"{report['brand']['brand_name']}: {report['totals']['answered']} answers ({report['totals']['unbranded_answers']} to prompts that don't name it)",
        f"  Mentioned:   {describe(overall['mentioned'])}",
        f"  Site cited:  {describe(overall['cited'])}",
    ]
    for e in report["by_engine"]:
        lines.append(f"  {e['label']}: mentioned {_pct(e['mentioned'])}, cited {_pct(e['cited'])}")
    if report["run"].get("mode") != "manual":
        lines.append(f"  Spent about ${report['cost']['spent_usd']:.2f}")
    return "\n".join(lines)


# -- comparisons ----------------------------------------------------------------------

_VERDICT = {"up": "up", "down": "down", "unclear": "no clear change"}
_METRIC_NAMES = {
    "mentioned": "Mentioned",
    "cited": "Brand's site cited",
    "in_sources": "Brand's site among sources",
    "first_named": "Named before competitors",
}


def change_text(change: dict[str, Any] | None) -> str:
    """'+15 pts (95% CI −8 to +37): no clear change'."""
    if change is None:
        return "no answers to compare"
    points = lambda value: f"{value * 100:+.0f}"  # noqa: E731
    return f"{points(change['change'])} pts (95% CI {points(change['low'])} to {points(change['high'])}): {_VERDICT[change['verdict']]}"


def _row(name: str, entry: dict[str, Any]) -> str:
    return f"| {_escape(name)} | {_pct(entry['before'])} | {_pct(entry['after'])} | {change_text(entry['change'])} |"


def compare_to_markdown(result: dict[str, Any]) -> str:
    before, after = result["before"], result["after"]
    lines = [
        f"# AI visibility change: {_escape(result['brand'])}",
        "",
        f"From run `{before['id']}` ({before['created_at']}, {_escape(before['pack'])}) to run `{after['id']}` "
        f"({after['created_at']}, {_escape(after['pack'])}).",
        "",
        f"Compared {result['questions_compared']} question-and-engine pairs asked in both runs "
        f"({before['compared_answers']} answers before, {after['compared_answers']} after). "
        f"{result['only_before']} were only in the earlier run and {result['only_after']} only in the later one.",
        "",
        f"> {_escape(result['note'])}",
        "",
    ]
    if not result["questions_compared"]:
        lines.append("These runs share no questions, so there is nothing to compare. Use the same pack, variables and engines.")
        return "\n".join(lines) + "\n"
    lines += ["## Overall", "", "| | Before | After | Change |", "|---|---|---|---|"]
    lines += [_row(_METRIC_NAMES[m], result["overall"][m]) for m in _METRIC_NAMES]
    if result["overall"]["competitors"]:
        lines += ["", "## Competitors mentioned", "", "| | Before | After | Change |", "|---|---|---|---|"]
        lines += [_row(name, entry) for name, entry in result["overall"]["competitors"].items()]
    lines += ["", "## By engine: mentioned", "", "| Engine | Before | After | Change |", "|---|---|---|---|"]
    lines += [_row(e["label"], e["mentioned"]) for e in result["by_engine"]]
    if len(result["by_language"]) > 1:
        lines += ["", "## By language: mentioned", "", "| Language | Before | After | Change |", "|---|---|---|---|"]
        lines += [_row(lang["name"], lang["mentioned"]) for lang in result["by_language"]]
    lines += ["", "## By question: mentioned", "", "| Question | Engine | Before | After | Change |", "|---|---|---|---|---|"]
    for row in result["by_prompt"]:
        entry = row["mentioned"]
        lines.append(
            f"| {_escape(row['prompt'])} ({_escape(row['language'])}) | {_escape(row['engine'])} | {_pct(entry['before'])} | "
            f"{_pct(entry['after'])} | {change_text(entry['change'])} |"
        )
    return "\n".join(lines) + "\n"


def compare_text(result: dict[str, Any]) -> str:
    if not result["questions_compared"]:
        return "These runs share no questions (same pack, variables and engines are needed), so there is nothing to compare."
    overall = result["overall"]
    lines = [f"{result['brand']}: {result['questions_compared']} question-and-engine pairs compared, {result['before']['id']} → {result['after']['id']}"]
    for metric, name in _METRIC_NAMES.items():
        entry = overall[metric]
        lines.append(f"  {name + ':':<29} {_pct(entry['before']):>12} → {_pct(entry['after']):<12} {change_text(entry['change'])}")
    for e in result["by_engine"]:
        lines.append(f"  {e['label']}: {change_text(e['mentioned']['change'])}")
    return "\n".join(lines)


def trend_text(result: dict[str, Any]) -> str:
    if not result["runs"]:
        return f"No saved runs for {result['brand']}."
    lines = [f"{result['brand']}: {len(result['runs'])} runs, oldest first (prompts that don't name the brand)"]
    for point in result["runs"]:
        lines.append(
            f"  {point['created_at'][:10]}  {point['id']}  mentioned {_pct(point['mentioned']):<12} cited {_pct(point['cited']):<12}"
            f" {point['pack']} · {', '.join(point['engines'])}"
        )
    lines.append("Runs with different packs or engines asked different questions. Compare two with `indexa visibility compare`.")
    return "\n".join(lines)
