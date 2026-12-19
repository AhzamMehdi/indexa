"""The checks behind Indexa's tools.

Shared by the local app's server (``indexa.server.app``) and the MCP server
(``indexa.mcp``), so both give the same answers from one implementation.
Callers validate URLs with :func:`validate_target` first.
"""

from __future__ import annotations

import json
from typing import Any

from indexa.audit.rules.ai_readiness import llms_txt_problems
from indexa.audit.rules.structured_data import has_schema_context, missing_required_properties
from indexa.crawler.crawler import DEFAULT_USER_AGENT, fetch_robots, fetch_text, load_sitemaps
from indexa.crawler.page import iter_types, parse_html
from indexa.crawler.robots import RobotsTxt
from indexa.crawler.urls import host_of, origin_of, path_and_query
from indexa.data.ai_crawlers import AI_CRAWLERS, SEARCH_CRAWLERS
from indexa.net.fetcher import Fetcher
from indexa.net.safety import SafetyPolicy, validate_url

# For checks that never touch the network: URL syntax only.
SYNTAX_ONLY = SafetyPolicy(allow_private=True)


class CheckError(RuntimeError):
    """The check ran but couldn't produce a result (e.g. the URL isn't an HTML page)."""


def validate_target(url: str, policy: SafetyPolicy) -> str:
    """Normalise a user-supplied URL and apply the network safety policy.

    Raises InvalidURLError or UnsafeTargetError."""
    return validate_url(url, policy, assume_scheme=True)


def make_fetcher(policy: SafetyPolicy, transport=None) -> Fetcher:
    return Fetcher(policy, user_agent=DEFAULT_USER_AGENT, timeout=15.0, concurrency=4, transport=transport)


def crawler_rows(robots: RobotsTxt | None, url: str) -> list[dict[str, Any]]:
    rows = []
    for crawler in SEARCH_CRAWLERS + AI_CRAWLERS:
        decision = robots.decide(crawler.token, path_and_query(url)) if robots else None
        rows.append(
            {
                "agent": crawler.token,
                "operator": crawler.operator,
                "purpose": crawler.purpose,
                "note": crawler.note,
                "allowed": None if decision is None else decision.allowed,
                "matched_rule": decision.rule.directive if decision and decision.rule else None,
                "line": decision.rule.line if decision and decision.rule else None,
            }
        )
    return rows


def robots_summary(parsed: RobotsTxt) -> dict[str, Any]:
    return {
        "groups": [
            {
                "agents": group.agents,
                "rules": [{"directive": rule.directive, "line": rule.line} for rule in group.rules],
                "crawl_delay": group.crawl_delay,
            }
            for group in parsed.groups
        ],
        "sitemaps": parsed.sitemaps,
        "invalid_lines": parsed.invalid_lines,
    }


def jsonld_result(blocks: list[tuple[Any, str | None]]) -> list[dict[str, Any]]:
    out = []
    for data, error in blocks:
        if error:
            out.append({"valid": False, "error": error, "types": [], "missing_required": [], "has_context": None})
            continue
        out.append(
            {
                "valid": True,
                "error": None,
                "types": sorted(set(iter_types(data))),
                "has_context": has_schema_context(data),
                "missing_required": [{"type": t, "property": p} for t, p in missing_required_properties(data)],
                "data": data,
            }
        )
    return out


async def robots_report(url: str, *, policy: SafetyPolicy, transport=None) -> dict[str, Any]:
    """Fetch a site's robots.txt and show which crawlers may reach ``url``."""
    async with make_fetcher(policy, transport) as f:
        info = await fetch_robots(f, origin_of(url))
    parsed = info.parsed if info.outcome == "ok" else None
    return {
        "url": info.url,
        "checked_url": url,
        "outcome": info.outcome,
        "status": info.status,
        "error": info.error,
        "truncated": info.truncated,
        "text": info.text,
        **robots_summary(parsed or RobotsTxt()),
        "crawlers": crawler_rows(parsed, url),
    }


def robots_test(robots_txt: str, url: str, agent: str | None = None) -> dict[str, Any]:
    """Test robots.txt rules against a URL. Makes no network requests."""
    url = validate_url(url, SYNTAX_ONLY, assume_scheme=True)
    parsed = RobotsTxt.parse(robots_txt)
    rows = crawler_rows(parsed, url)
    if agent:
        decision = parsed.decide(agent, path_and_query(url))
        rows.insert(
            0,
            {
                "agent": agent,
                "operator": "custom",
                "purpose": None,
                "note": "",
                "allowed": decision.allowed,
                "matched_rule": decision.rule.directive if decision.rule else None,
                "line": decision.rule.line if decision.rule else None,
            },
        )
    return {"checked_url": url, **robots_summary(parsed), "crawlers": rows}


async def sitemap_report(url: str, *, policy: SafetyPolicy, transport=None) -> dict[str, Any]:
    """Discover and validate a site's sitemaps."""
    async with make_fetcher(policy, transport) as f:
        origin = origin_of(url)
        robots = await fetch_robots(f, origin)
        docs, urls = await load_sitemaps(f, origin, robots, host_of(url))
    return {
        "robots_lists_sitemaps": bool(robots.outcome == "ok" and robots.parsed.sitemaps),
        "sitemaps": [
            {
                "url": d.url,
                "source": d.source,
                "status": d.status,
                "kind": d.kind,
                "url_count": d.url_count,
                "child_sitemaps": d.child_sitemaps,
                "foreign_urls": d.foreign_urls,
                "error": d.error,
            }
            for d in docs
        ],
        "total_urls": len(urls),
        "sample_urls": urls[:50],
    }


async def llms_txt_report(url: str, *, policy: SafetyPolicy, transport=None) -> dict[str, Any]:
    """Fetch /llms.txt and check it against the llmstxt.org proposal."""
    async with make_fetcher(policy, transport) as f:
        resource = await fetch_text(f, f"{origin_of(url)}/llms.txt", max_bytes=256 * 1024)
    return {
        "url": resource.url,
        "found": resource.found,
        "status": resource.status,
        "content_type": resource.content_type or None,
        "error": resource.error,
        "problems": llms_txt_problems(resource.text, resource.content_type) if resource.found else [],
        "text": resource.text,
    }


def schema_from_jsonld(text: str) -> dict[str, Any]:
    """Check pasted JSON-LD."""
    try:
        blocks = [(json.loads(text), None)]
    except json.JSONDecodeError as exc:
        blocks = [(None, f"{exc.msg} (line {exc.lineno}, column {exc.colno})")]
    return {"source": "pasted", "url": None, "blocks": jsonld_result(blocks)}


async def schema_from_url(url: str, *, policy: SafetyPolicy, transport=None) -> dict[str, Any]:
    """Check the JSON-LD on a page."""
    async with make_fetcher(policy, transport) as f:
        fetched = await f.fetch(url)
    if not fetched.ok or not fetched.is_html:
        raise CheckError(f"Could not load an HTML page from {url} ({fetched.error or fetched.status}).")
    data = parse_html(fetched.body, fetched.final_url, host_of(fetched.final_url), fetched.charset)
    return {
        "source": "url",
        "url": fetched.final_url,
        "has_microdata": data.has_microdata,
        "blocks": jsonld_result([(b.data, b.error) for b in data.jsonld]),
    }
