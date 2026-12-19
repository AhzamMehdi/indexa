"""Render a JSON audit report as Markdown or terminal text.

Both renderers take the report dict, not internal objects, so any saved
report (including one produced by another machine) can be re-rendered.
"""

from __future__ import annotations

import os
import sys
from collections import OrderedDict
from typing import Any

from indexa.audit.models import CATEGORIES

SEVERITY_ORDER = ("error", "warning", "notice")
SEVERITY_HEADINGS = {"error": "Errors", "warning": "Warnings", "notice": "Notices"}
URL_LIMIT_MARKDOWN = 15
URL_LIMIT_TEXT = 5


def group_findings(report: dict[str, Any]) -> dict[str, list[tuple[str, list[dict]]]]:
    """severity -> [(rule_id, findings)], preserving report order."""
    grouped: dict[str, OrderedDict[str, list[dict]]] = {s: OrderedDict() for s in SEVERITY_ORDER}
    for finding in report["findings"]:
        grouped.setdefault(finding["severity"], OrderedDict()).setdefault(finding["rule_id"], []).append(finding)
    return {severity: list(rules.items()) for severity, rules in grouped.items()}


def _rule_description(rule_id: str) -> str | None:
    from indexa.audit.registry import get_rule

    try:
        return get_rule(rule_id).description
    except KeyError:
        return None


def _count_label(findings: list[dict]) -> str:
    urls = {f["url"] for f in findings if f["url"]}
    if len(urls) == len(findings) and len(findings) > 1:
        return f"{len(findings)} URLs"
    return f"{len(findings)} occurrence" + ("s" if len(findings) != 1 else "")


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


# -- Markdown ---------------------------------------------------------------------


def to_markdown(report: dict[str, Any]) -> str:
    site, summary, prov = report["site"], report["summary"], report["provenance"]
    counts = summary["findings"]
    out: list[str] = []
    out.append(f"# Website audit: {site['host']}")
    out.append("")
    out.append(
        f"Audited <{site['start_url']}> on {prov['started_at']} with {report['tool']['name']} "
        f"{report['tool']['version']}. Crawled {summary['pages_crawled']} URLs "
        f"({summary['html_pages']} HTML pages, {summary['indexable_pages']} indexable)."
    )
    if summary["truncated"]:
        out.append("")
        out.append(
            f"> The crawl stopped at the {prov['settings']['max_pages']}-page limit, so site-wide checks cover "
            "only the crawled pages."
        )
    out.append("")
    out.append("## Summary")
    out.append("")
    out.append("| Severity | Findings | Distinct issues |")
    out.append("|---|---:|---:|")
    grouped = group_findings(report)
    for severity in SEVERITY_ORDER:
        out.append(f"| {SEVERITY_HEADINGS[severity]} | {counts[severity]} | {len(grouped.get(severity, []))} |")
    out.append("")

    out.append("## Findings")
    if not report["findings"]:
        out.append("")
        out.append("No issues found by the deterministic checks.")
    for severity in SEVERITY_ORDER:
        rules = grouped.get(severity) or []
        if not rules:
            continue
        out.append("")
        out.append(f"### {SEVERITY_HEADINGS[severity]}")
        for rule_id, findings in rules:
            first = findings[0]
            category = CATEGORIES.get(first["category"], first["category"])
            out.append("")
            out.append(f"#### {first['title']}: {_count_label(findings)}")
            out.append("")
            out.append(f"`{rule_id}` · {category}")
            description = _rule_description(rule_id)
            if description:
                out.append("")
                out.append(description)
            out.append("")
            out.append(f"**Suggested fix:** {first['recommendation']}")
            out.append("")
            for finding in findings[:URL_LIMIT_MARKDOWN]:
                location = f"<{finding['url']}>" if finding["url"] else "site-wide"
                out.append(f"- {location}: {finding['message']}")
            if len(findings) > URL_LIMIT_MARKDOWN:
                out.append(f"- …and {len(findings) - URL_LIMIT_MARKDOWN} more (see the JSON report).")

    out.extend(_md_crawler_section(report))
    out.extend(_md_sitemap_section(report))
    out.extend(_md_performance_section(report))

    out.append("")
    out.append("## About this report")
    out.append("")
    out.append(
        "Every finding comes from a deterministic check with a stable rule ID; no AI model was used. "
        "Findings are measurements of what the crawler saw, not a score, and thresholds such as title length "
        "are guides. Run `indexa rules` to see every check and its rationale."
    )
    out.append("")
    return "\n".join(out)


def _md_crawler_section(report: dict[str, Any]) -> list[str]:
    robots = report["robots"]
    out = ["", "## Crawler access (robots.txt)", ""]
    if robots["outcome"] != "ok":
        out.append(f"robots.txt outcome: **{robots['outcome']}** (HTTP {robots['status']}).")
        if robots["outcome"] == "missing":
            out.append("All crawlers may access every URL.")
        return out
    out.append("Access to the start URL for each crawler:")
    out.append("")
    out.append("| Crawler | Operator | Purpose | Allowed | Matching rule |")
    out.append("|---|---|---|---|---|")
    for row in robots["search_crawlers"] + robots["ai_crawlers"]:
        allowed = "yes" if row["allowed"] else "**no**"
        rule = f"`{row['matched_rule']}`" if row["matched_rule"] else "-"
        out.append(f"| {row['agent']} | {row['operator']} | {row['purpose']} | {allowed} | {rule} |")
    return out


def _md_sitemap_section(report: dict[str, Any]) -> list[str]:
    out = ["", "## Sitemaps", ""]
    if not report["sitemaps"]:
        out.append("Sitemap discovery was turned off.")
        return out
    out.append("| Sitemap | Found via | Status | Type | URLs |")
    out.append("|---|---|---|---|---:|")
    for doc in report["sitemaps"]:
        out.append(
            f"| <{doc['url']}> | {doc['source']} | {doc['status'] or '-'} | {doc['kind']} | {doc['url_count']} |"
        )
    llms = report["llms_txt"]
    out.append("")
    out.append(f"llms.txt: {'found' if llms['found'] else 'not found'} (HTTP {llms['status']}).")
    return out


def _fmt_ms(value) -> str:
    if value is None:
        return "-"
    return f"{value / 1000:.2f} s" if value >= 1000 else f"{value:.0f} ms"


def _fmt_field(field, name) -> str:
    if not field or name not in field["metrics"]:
        return "-"
    metric = field["metrics"][name]
    value = f"{metric['p75']:.2f}" if metric["unit"] == "score" else _fmt_ms(metric["p75"])
    return f"{value} ({metric['category'].replace('_', ' ')})"


def _md_performance_section(report: dict[str, Any]) -> list[str]:
    results = report.get("performance")
    if not results:
        return []
    out = ["", "## Performance (PageSpeed Insights)", ""]
    out.append("Lab = one simulated Lighthouse load. Field = Chrome UX Report, real users, 75th percentile.")
    out.append("")
    out.append("| URL | Device | Lab score | Lab LCP | Lab CLS | Lab TBT | Field LCP | Field INP | Field CLS | Field data |")
    out.append("|---|---|---:|---:|---:|---:|---|---|---|---|")
    for result in results:
        if result.get("error"):
            out.append(f"| <{result['url']}> | {result['strategy']} | {_md_escape(result['error'])} ||||||||")
            continue
        lab = result.get("lab") or {}
        field = result.get("field")
        cls = lab.get("cls")
        out.append(
            f"| <{result['url']}> | {result['strategy']} | {lab.get('performance_score', '-')} | "
            f"{_fmt_ms(lab.get('lcp_ms'))} | {'-' if cls is None else f'{cls:.3f}'} | {_fmt_ms(lab.get('tbt_ms'))} | "
            f"{_fmt_field(field, 'lcp')} | {_fmt_field(field, 'inp')} | {_fmt_field(field, 'cls')} | "
            f"{field['source'] if field else 'none'} |"
        )
    return out


# -- Terminal text ------------------------------------------------------------------


class _Style:
    def __init__(self, enabled: bool):
        self.enabled = enabled

    def __call__(self, text: str, code: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.enabled else text


def color_enabled(stream=None) -> bool:
    stream = stream or sys.stdout
    return hasattr(stream, "isatty") and stream.isatty() and "NO_COLOR" not in os.environ


def to_text(report: dict[str, Any], *, color: bool = False) -> str:
    style = _Style(color)
    site, summary = report["site"], report["summary"]
    counts = summary["findings"]
    severity_color = {"error": "31", "warning": "33", "notice": "36"}
    out: list[str] = []
    duration = report["provenance"].get("duration_ms")
    out.append(style(f"Website audit: {site['host']}", "1"))
    out.append(
        f"Crawled {summary['pages_crawled']} URLs ({summary['html_pages']} HTML, {summary['indexable_pages']} "
        f"indexable)" + (f" in {duration / 1000:.1f} s" if duration else "") + "."
    )
    if summary["truncated"]:
        out.append(style("Stopped at the page limit; raise --max-pages to crawl more.", "2"))
    grouped = group_findings(report)
    for severity in SEVERITY_ORDER:
        rules = grouped.get(severity) or []
        if not rules:
            continue
        out.append("")
        out.append(style(f"{SEVERITY_HEADINGS[severity].upper()} ({counts[severity]})", f"1;{severity_color[severity]}"))
        for rule_id, findings in rules:
            out.append(f"  {style(findings[0]['title'], '1')} [{_count_label(findings)}]  {style(rule_id, '2')}")
            for finding in findings[:URL_LIMIT_TEXT]:
                location = finding["url"] or "site-wide"
                out.append(f"    {location}")
                out.append(style(f"      {finding['message']}", "2"))
            if len(findings) > URL_LIMIT_TEXT:
                out.append(style(f"    ...and {len(findings) - URL_LIMIT_TEXT} more", "2"))

    robots = report["robots"]
    blocked = [r for r in robots["ai_crawlers"] + robots["search_crawlers"] if r["allowed"] is False]
    out.append("")
    if robots["outcome"] == "ok":
        if blocked:
            out.append("Crawlers blocked from the start URL: " + ", ".join(r["agent"] for r in blocked))
        else:
            out.append("robots.txt allows every tracked search and AI crawler to reach the start URL.")
    out.append(
        f"{counts['total']} findings: {counts['error']} errors, {counts['warning']} warnings, "
        f"{counts['notice']} notices."
    )
    if summary["rule_errors"]:
        out.append(style(f"{len(summary['rule_errors'])} rule(s) failed to run: {', '.join(summary['rule_errors'])}", "31"))
    return "\n".join(out) + "\n"
