"""The fetchers: gather a skill's inputs before any AI is involved.

Everything a skill sees is collected here, deterministically: by crawling and
auditing a site (the same engine as ``indexa audit``) or from a saved AI
visibility run. Each item gets an evidence ID (``F`` findings, ``P`` pages,
``S`` the site, ``B`` the brand, ``V`` visibility results, ``A`` answers) so
the model's output can point back to it, and the runner can check it does.

Only what the skill declares is sent, and within size limits: a person sees
what will go to their AI provider (and can print it with ``--show-input``)
before anything is sent.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from indexa.audit.context import AuditContext
from indexa.audit.engine import run_rules
from indexa.crawler.crawler import CrawlLimits, CrawlResult, crawl_site
from indexa.net.safety import SafetyPolicy
from indexa.report.builder import build_report
from indexa.visibility import analysis, store
from indexa.visibility.brand import parse_profile

MAX_PAGES = 20
MAX_FINDINGS = 60
FINDINGS_PER_RULE = 5
MAX_HEADINGS = 30
MAX_ANSWERS = 40
MAX_INPUT_CHARS = 120_000  # about 30,000-40,000 tokens
TEXT_FOCUS, TEXT_OTHER = 6000, 1200
JSONLD_CHARS, JSONLD_BLOCKS = 3000, 5
ROBOTS_CHARS, LLMS_CHARS = 3000, 4000
EXCERPT_CHARS = 700


class InputError(ValueError):
    """The inputs can't be gathered; the message is for the person."""


@dataclass
class SiteData:
    """A crawl and its audit, fetched once for every skill in a request."""

    crawl: CrawlResult
    report: dict[str, Any]


@dataclass
class Inputs:
    data: dict[str, Any]  # what the model is given, by input
    labels: dict[str, str] = field(default_factory=dict)  # evidence ID -> what it is, for people
    summary: dict[str, Any] = field(default_factory=dict)  # what was gathered and sent

    @property
    def ids(self) -> set[str]:
        return set(self.labels)

    def as_json(self) -> str:
        """Valid JSON with one item per line: compact for the model, still readable with --show-input."""

        def dump(value: Any) -> str:
            return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)

        parts = []
        for key, value in self.data.items():
            if isinstance(value, list):
                inner = ",\n".join(dump(item) for item in value)
                parts.append(f"{dump(key)}:[\n{inner}\n]")
            else:
                parts.append(f"{dump(key)}:{dump(value)}")
        return "{\n" + ",\n".join(parts) + "\n}"


async def fetch_site(
    url: str,
    *,
    max_pages: int = 25,
    policy: SafetyPolicy | None = None,
    transport=None,
    resolver=None,
    progress=None,
) -> SiteData:
    """Crawl and audit a site: the same engine and safety checks as ``indexa audit``."""
    limits = CrawlLimits(max_pages=max_pages)
    crawl = await crawl_site(url, limits, policy, transport=transport, resolver=resolver, progress=progress)
    ctx = AuditContext(crawl=crawl, pagespeed=None)
    report = build_report(crawl, run_rules(ctx), ctx=ctx, interface="api")
    return SiteData(crawl, report)


def _clip(value: Any, limit: int) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _small(value: Any, limit: int) -> Any:
    """``value`` itself when its JSON is short, otherwise a clipped string of it."""
    text = json.dumps(value, ensure_ascii=False, default=str)
    return value if len(text) <= limit else _clip(text, limit)


def _key(url: str | None) -> str:
    return (url or "").rstrip("/").lower()


def site_inputs(site: SiteData, kinds: set[str], *, focus: str | None = None, text_scale: float = 1.0, page_limit: int = MAX_PAGES) -> Inputs:
    crawl, report = site.crawl, site.report
    data: dict[str, Any] = {}
    labels: dict[str, str] = {}
    summary: dict[str, Any] = {"site": report["site"]["start_url"], "pages_crawled": report["summary"]["pages_crawled"]}

    page_ids: dict[str, str] = {}
    if kinds & {"pages", "page_text", "jsonld", "findings"}:
        facts = {_key(p["url"]): p for p in report.get("pages", [])}
        records = [r for r in crawl.pages.values() if r.is_html_ok]
        focus_key = _key(focus)
        if focus and not any(_key(r.url) == focus_key or _key(r.final_url) == focus_key for r in records):
            raise InputError(f"{focus} wasn't among the pages crawled; check the address, or crawl more pages")
        records.sort(key=lambda r: (not (_key(r.url) == focus_key or _key(r.final_url) == focus_key), r.depth if r.depth is not None else 99, r.url))
        chosen = records[:page_limit]
        pages = []
        for n, record in enumerate(chosen, 1):
            pid = f"P{n}"
            page_ids[_key(record.url)] = pid
            if record.final_url:
                page_ids.setdefault(_key(record.final_url), pid)
            labels[pid] = record.url
            if not kinds & {"pages", "page_text", "jsonld"}:
                continue
            fact = facts.get(_key(record.url), {})
            item: dict[str, Any] = {
                "id": pid,
                "url": record.url,
                "title": fact.get("title"),
                "meta_description": fact.get("meta_description"),
                "headings": [f"H{h.level}: {_clip(h.text, 200)}" for h in record.data.headings[:MAX_HEADINGS]],
                "word_count": fact.get("word_count"),
                "lang": fact.get("lang"),
                "schema_types": fact.get("schema_types") or [],
                "indexable": fact.get("indexable"),
                "inlinks": fact.get("inlinks"),
            }
            if "page_text" in kinds:
                is_focus = bool(focus) and n == 1
                limit = int((TEXT_FOCUS if is_focus else (TEXT_OTHER // 2 if focus else TEXT_OTHER)) * text_scale)
                item["text"] = _clip(record.data.text_excerpt, max(limit, 200))
            if "jsonld" in kinds:
                item["structured_data"] = [
                    {"error": block.error, "snippet": _clip(block.snippet, 300)} if block.error else _clip(block.data, int(JSONLD_CHARS * text_scale))
                    for block in record.data.jsonld[:JSONLD_BLOCKS]
                ]
            pages.append(item)
        if pages:
            data["pages"] = pages
        summary["pages_sent"] = len(chosen)

    if "findings" in kinds:
        findings = sorted(report.get("findings", []), key=lambda f: ({"error": 0, "warning": 1, "notice": 2}[f["severity"]], f["rule_id"], f.get("url") or ""))
        if focus:
            focus_key = _key(focus)
            findings.sort(key=lambda f: 0 if _key(f.get("url")) == focus_key else (1 if not f.get("url") else 2))
        per_rule: dict[str, int] = {}
        sent = []
        for finding in findings:
            if len(sent) >= MAX_FINDINGS:
                break
            if per_rule.get(finding["rule_id"], 0) >= FINDINGS_PER_RULE:
                continue
            per_rule[finding["rule_id"]] = per_rule.get(finding["rule_id"], 0) + 1
            fid = f"F{len(sent) + 1}"
            labels[fid] = f"{finding['rule_id']}" + (f" on {finding['url']}" if finding.get("url") else " (whole site)")
            sent.append(
                {
                    "id": fid,
                    "rule_id": finding["rule_id"],
                    "severity": finding["severity"],
                    "title": finding["title"],
                    "message": _clip(finding["message"], 400),
                    "url": finding.get("url"),
                    "page": page_ids.get(_key(finding.get("url"))),
                    "evidence": _small(finding.get("evidence") or {}, 500),
                    "standard_recommendation": finding["recommendation"],
                }
            )
        data["findings"] = sent
        summary["findings"] = {"sent": len(sent), "total": len(report.get("findings", []))}

    if "site" in kinds:
        robots = crawl.robots
        llms = crawl.llms_txt
        data["site"] = {
            "id": "S1",
            "start_url": report["site"]["start_url"],
            "robots_txt": {"outcome": robots.outcome, "text": _clip(robots.text or "", ROBOTS_CHARS)} if robots else None,
            "sitemaps": [{"url": d.url, "kind": d.kind, "urls": d.url_count, "error": d.error} for d in crawl.sitemaps[:10]],
            "sitemap_url_count": len(crawl.sitemap_urls),
            "llms_txt": {"url": llms.url, "found": llms.found, "text": _clip(llms.text or "", LLMS_CHARS)} if llms else None,
        }
        labels["S1"] = f"site files of {report['site']['start_url']}"
    return Inputs(data, labels, summary)


def run_inputs(run_id: str, kinds: set[str]) -> Inputs:
    """Inputs from a saved AI visibility run."""
    try:
        run = store.load_run(run_id)
    except store.RunNotFound:
        raise InputError(f"no AI visibility run {run_id!r} (see `indexa visibility runs`)") from None
    samples = store.load_samples(run_id)
    profile = parse_profile(run["brand"])
    built = analysis.build_report(run, samples, profile)
    if not built["totals"]["answered"]:
        raise InputError(f"run {run_id} has no answers yet")
    data: dict[str, Any] = {}
    labels: dict[str, str] = {}
    summary: dict[str, Any] = {"run": run_id, "brand": profile.name}
    if "brand" in kinds:
        data["brand"] = {"id": "B1", **profile.to_dict()}
        labels["B1"] = f"brand profile of {profile.name}"
    if "visibility" in kinds:
        engines = {e["id"]: e.get("label", e["id"]) for e in run.get("engines", [])}
        data["visibility"] = {
            "id": "V1",
            "run": {"id": run_id, "created_at": run.get("created_at"), "mode": run.get("mode", "api"), "pack": (run.get("pack") or {}).get("name")},
            "note": "Rates count unbranded questions only. k of n answers, with a 95% interval (low-high).",
            "overall": built["overall"],
            "by_engine": [{k: e[k] for k in ("label", "web_search", "answers", "mentioned", "cited", "in_sources", "first_named")} for e in built["by_engine"]],
            "by_language": [{k: e[k] for k in ("name", "answers", "mentioned", "cited")} for e in built["by_language"]],
            "top_cited_domains": built["top_cited_domains"][:15],
            "engines": list(engines.values()),
            "disclaimer": built["disclaimer"],
        }
        labels["V1"] = f"results of AI visibility run {run_id}"
    if "answers" in kinds:
        engines = {e["id"]: e.get("label", e["id"]) for e in run.get("engines", [])}
        answered = [s for s in samples if s.get("outcome") in analysis.ANSWERED]
        # Spread the excerpts across questions and engines rather than taking the first ones.
        answered.sort(key=lambda s: (s.get("sample", 1), s.get("intent", ""), s.get("engine", "")))
        items = []
        for sample in answered[:MAX_ANSWERS]:
            found = analysis.analyse(sample, profile)
            aid = f"A{len(items) + 1}"
            labels[aid] = f"{engines.get(sample['engine'], sample['engine'])} answer to “{_clip(sample.get('prompt', ''), 80)}”"
            items.append(
                {
                    "id": aid,
                    "engine": engines.get(sample["engine"], sample["engine"]),
                    "question": sample.get("prompt"),
                    "intent": sample.get("intent"),
                    "language": sample.get("language"),
                    "branded_question": bool(sample.get("branded")),
                    "mentions_brand": found["mentioned"],
                    "cites_brand_site": found["cited"],
                    "sentences_naming_brand": analysis.excerpts(sample.get("text") or "", profile.brand),
                    "excerpt": _clip(sample.get("text") or "", EXCERPT_CHARS),
                    "cited_domains": sorted({c.get("domain", "") for c in sample.get("citations") or [] if c.get("domain")})[:10],
                }
            )
        data["answers"] = items
        summary["answers"] = {"sent": len(items), "total": len(answered)}
    return Inputs(data, labels, summary)


def gather(kinds: set[str], *, site: SiteData | None, run_id: str | None, focus: str | None = None) -> Inputs:
    """Combine site and run inputs, trimming text until the whole fits the size limit."""
    from indexa.skills.spec import RUN_INPUTS, SITE_INPUTS

    if kinds & SITE_INPUTS and site is None:
        raise InputError("this skill needs a website: give --site")
    if kinds & RUN_INPUTS and not run_id:
        raise InputError("this skill needs an AI visibility run: give --run (see `indexa visibility runs`)")
    run_part = run_inputs(run_id, kinds & RUN_INPUTS) if kinds & RUN_INPUTS and run_id else Inputs({})
    scale, pages = 1.0, MAX_PAGES
    while True:
        site_part = site_inputs(site, kinds & SITE_INPUTS, focus=focus, text_scale=scale, page_limit=pages) if kinds & SITE_INPUTS and site else Inputs({})
        combined = Inputs({**site_part.data, **run_part.data}, {**site_part.labels, **run_part.labels}, {**site_part.summary, **run_part.summary})
        size = len(combined.as_json())
        if size <= MAX_INPUT_CHARS or (scale <= 0.25 and pages <= 5):
            combined.summary["characters"] = size
            return combined
        scale, pages = max(0.25, scale * 0.6), max(5, int(pages * 0.7))
