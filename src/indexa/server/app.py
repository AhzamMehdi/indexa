"""FastAPI application behind the web interface.

Every endpoint calls the same engine functions as the CLI (PRD §8.3): the web
app never re-implements audit logic. All targets are validated with the
default :class:`SafetyPolicy`, which cannot be relaxed through the API.

Run with ``indexa serve`` (development) or any ASGI server:
``uvicorn indexa.server.app:create_app --factory``.
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from indexa import __version__
from indexa.api import audit_async
from indexa.audit.registry import all_rules
from indexa.audit.rules.ai_readiness import llms_txt_problems
from indexa.audit.rules.structured_data import has_schema_context, missing_required_properties
from indexa.crawler.crawler import (
    DEFAULT_USER_AGENT,
    CrawlError,
    CrawlLimits,
    fetch_robots,
    fetch_text,
    load_sitemaps,
)
from indexa.crawler.page import iter_types, parse_html
from indexa.crawler.robots import RobotsTxt
from indexa.crawler.urls import host_of, origin_of, path_and_query
from indexa.data.ai_crawlers import AI_CRAWLERS, SEARCH_CRAWLERS
from indexa.integrations.pagespeed import run_pagespeed
from indexa.net.fetcher import Fetcher
from indexa.net.safety import InvalidURLError, SafetyPolicy, UnsafeTargetError, validate_url
from indexa.report.render import to_markdown
from indexa.server.ratelimit import RateLimiter

# For endpoints that never touch the network: URL syntax checks only.
_SYNTAX_ONLY = SafetyPolicy(allow_private=True)

MAX_PASTE_BYTES = 512 * 1024


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class ServerSettings:
    max_pages: int = field(default_factory=lambda: _env_int("INDEXA_MAX_PAGES", 20))
    audits_per_hour: int = field(default_factory=lambda: _env_int("INDEXA_AUDITS_PER_HOUR", 10))
    tools_per_hour: int = field(default_factory=lambda: _env_int("INDEXA_TOOLS_PER_HOUR", 120))
    max_concurrent_audits: int = field(default_factory=lambda: _env_int("INDEXA_MAX_CONCURRENT_AUDITS", 4))
    audit_timeout: float = field(default_factory=lambda: float(_env_int("INDEXA_AUDIT_TIMEOUT", 90)))
    cors_origins: list[str] = field(
        default_factory=lambda: [o for o in os.environ.get("INDEXA_CORS_ORIGINS", "").split(",") if o]
    )
    # Number of reverse proxies in front of the API that append to X-Forwarded-For
    # (0 = use the socket address). See client_address().
    trusted_proxies: int = field(default_factory=lambda: max(0, _env_int("INDEXA_TRUST_PROXY", 0)))
    pagespeed_api_key: str | None = field(default_factory=lambda: os.environ.get("PAGESPEED_API_KEY") or None)


def client_address(forwarded_for: str, socket_address: str, trusted_proxies: int) -> str:
    """The address rate limits are keyed on.

    Each proxy appends the address it received the request from to
    X-Forwarded-For, and anything to the left of what our own proxies added
    was written by the client, so it can be forged. With N trusted proxies the
    client is therefore the Nth entry from the right, never the first.
    """
    if trusted_proxies <= 0:
        return socket_address
    hops = [part.strip() for part in forwarded_for.split(",") if part.strip()]
    if len(hops) < trusted_proxies:
        return socket_address  # not sent through the expected proxies
    return hops[-trusted_proxies]


# -- request bodies -------------------------------------------------------------


class UrlBody(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class AuditBody(UrlBody):
    max_pages: int | None = Field(default=None, ge=1)


class RobotsTestBody(BaseModel):
    robots_txt: str = Field(max_length=MAX_PASTE_BYTES)
    url: str = Field(min_length=1, max_length=2048)
    agent: str | None = Field(default=None, max_length=100)


class SchemaBody(BaseModel):
    url: str | None = Field(default=None, max_length=2048)
    jsonld: str | None = Field(default=None, max_length=MAX_PASTE_BYTES)


class PageSpeedBody(UrlBody):
    strategy: str = Field(default="mobile", pattern="^(mobile|desktop)$")


# -- helpers --------------------------------------------------------------------


def _crawler_rows(robots: RobotsTxt | None, url: str) -> list[dict[str, Any]]:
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


def _robots_summary(parsed: RobotsTxt) -> dict[str, Any]:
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


def _jsonld_result(blocks: list[tuple[Any, str | None]]) -> list[dict[str, Any]]:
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


def create_app(settings: ServerSettings | None = None, *, transport=None, pagespeed_transport=None) -> FastAPI:
    """Build the app. ``transport`` replaces the network layer in tests."""
    settings = settings or ServerSettings()
    policy = SafetyPolicy()  # never relaxed for network-facing deployments
    limiter = RateLimiter({"audit": (settings.audits_per_hour, 3600.0), "tool": (settings.tools_per_hour, 3600.0)})
    audit_slots = asyncio.Semaphore(settings.max_concurrent_audits)

    app = FastAPI(
        title="indexa API",
        version=__version__,
        description="Website audit and AI-readiness tools. Same engine as the indexa CLI.",
    )
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST"], allow_headers=["*"]
        )

    def client_id(request: Request) -> str:
        socket = request.client.host if request.client else "unknown"
        return client_address(request.headers.get("x-forwarded-for", ""), socket, settings.trusted_proxies)

    def throttle(request: Request, bucket: str) -> None:
        retry = limiter.check(bucket, client_id(request))
        if retry is not None:
            raise HTTPException(
                429, detail=f"Rate limit reached. Try again in {int(retry) + 1} seconds.",
                headers={"Retry-After": str(int(retry) + 1)},
            )

    def target(url: str) -> str:
        try:
            return validate_url(url, policy, assume_scheme=True)
        except (InvalidURLError, UnsafeTargetError) as exc:
            raise HTTPException(400, detail=str(exc)) from exc

    def fetcher() -> Fetcher:
        return Fetcher(policy, user_agent=DEFAULT_USER_AGENT, timeout=15.0, concurrency=4, transport=transport)

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "version": __version__}

    @app.get("/api/limits")
    async def limits():
        return {
            "max_pages": settings.max_pages,
            "audits_per_hour": settings.audits_per_hour,
            "tools_per_hour": settings.tools_per_hour,
            "pagespeed": bool(settings.pagespeed_api_key),
        }

    @app.get("/api/rules")
    async def rules():
        return [
            {
                "id": r.id,
                "title": r.title,
                "category": r.category,
                "severity": r.severity.value,
                "description": r.description,
                "recommendation": r.recommendation,
                "references": list(r.references),
            }
            for r in all_rules()
        ]

    @app.get("/api/crawlers")
    async def crawlers():
        return [
            {"agent": c.token, "operator": c.operator, "purpose": c.purpose, "note": c.note}
            for c in SEARCH_CRAWLERS + AI_CRAWLERS
        ]

    @app.post("/api/audit")
    async def run_audit(body: AuditBody, request: Request):
        """Full website audit. Pages are capped at the server's anonymous limit."""
        url = target(body.url)
        throttle(request, "audit")
        max_pages = min(body.max_pages or settings.max_pages, settings.max_pages)
        return await _audit(url, CrawlLimits(max_pages=max_pages))

    @app.post("/api/tools/page")
    async def page_check(body: UrlBody, request: Request):
        """Audit a single page (no crawl beyond it, no sitemaps)."""
        url = target(body.url)
        throttle(request, "tool")
        return await _audit(url, CrawlLimits(max_pages=1, use_sitemaps=False))

    async def _audit(url: str, limits: CrawlLimits) -> dict[str, Any]:
        async with audit_slots:
            try:
                return await asyncio.wait_for(
                    audit_async(url, limits=limits, policy=policy, interface="web", transport=transport),
                    settings.audit_timeout,
                )
            except asyncio.TimeoutError as exc:
                raise HTTPException(504, detail="The audit took too long and was stopped.") from exc
            except (InvalidURLError, UnsafeTargetError) as exc:
                raise HTTPException(400, detail=str(exc)) from exc
            except CrawlError as exc:
                raise HTTPException(422, detail=str(exc)) from exc

    @app.post("/api/tools/robots")
    async def robots_check(body: UrlBody, request: Request):
        """Fetch a site's robots.txt and show which crawlers may reach the URL."""
        url = target(body.url)
        throttle(request, "tool")
        async with fetcher() as f:
            info = await fetch_robots(f, origin_of(url))
        return {
            "url": info.url,
            "checked_url": url,
            "outcome": info.outcome,
            "status": info.status,
            "error": info.error,
            "truncated": info.truncated,
            "text": info.text,
            **_robots_summary(info.parsed if info.outcome == "ok" else RobotsTxt()),
            "crawlers": _crawler_rows(info.parsed if info.outcome == "ok" else None, url),
        }

    @app.post("/api/tools/robots-test")
    async def robots_test(body: RobotsTestBody, request: Request):
        """Test pasted robots.txt rules against a URL. Makes no network requests."""
        throttle(request, "tool")
        # Nothing is fetched, so only the URL's syntax matters: testing rules for
        # localhost or an intranet address is legitimate here.
        try:
            url = validate_url(body.url, _SYNTAX_ONLY, assume_scheme=True)
        except (InvalidURLError, UnsafeTargetError) as exc:
            raise HTTPException(400, detail=str(exc)) from exc
        parsed = RobotsTxt.parse(body.robots_txt)
        rows = _crawler_rows(parsed, url)
        if body.agent:
            decision = parsed.decide(body.agent, path_and_query(url))
            rows.insert(
                0,
                {
                    "agent": body.agent,
                    "operator": "custom",
                    "purpose": None,
                    "note": "",
                    "allowed": decision.allowed,
                    "matched_rule": decision.rule.directive if decision.rule else None,
                    "line": decision.rule.line if decision.rule else None,
                },
            )
        return {"checked_url": url, **_robots_summary(parsed), "crawlers": rows}

    @app.post("/api/tools/sitemap")
    async def sitemap_check(body: UrlBody, request: Request):
        """Discover and validate a site's sitemaps."""
        url = target(body.url)
        throttle(request, "tool")
        async with fetcher() as f:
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

    @app.post("/api/tools/llms-txt")
    async def llms_txt_check(body: UrlBody, request: Request):
        """Fetch /llms.txt and check it against the llmstxt.org proposal."""
        url = target(body.url)
        throttle(request, "tool")
        async with fetcher() as f:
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

    @app.post("/api/tools/schema")
    async def schema_check(body: SchemaBody, request: Request):
        """Check JSON-LD from a page URL or pasted code."""
        throttle(request, "tool")
        if body.jsonld:
            try:
                blocks = [(json.loads(body.jsonld), None)]
            except json.JSONDecodeError as exc:
                blocks = [(None, f"{exc.msg} (line {exc.lineno}, column {exc.colno})")]
            return {"source": "pasted", "url": None, "blocks": _jsonld_result(blocks)}
        if not body.url:
            raise HTTPException(400, detail="Provide a URL or JSON-LD to check.")
        url = target(body.url)
        async with fetcher() as f:
            fetched = await f.fetch(url)
        if not fetched.ok or not fetched.is_html:
            raise HTTPException(422, detail=f"Could not load an HTML page from {url} ({fetched.error or fetched.status}).")
        data = parse_html(fetched.body, fetched.final_url, host_of(fetched.final_url), fetched.charset)
        blocks = [(b.data, b.error) for b in data.jsonld]
        return {
            "source": "url",
            "url": fetched.final_url,
            "has_microdata": data.has_microdata,
            "blocks": _jsonld_result(blocks),
        }

    @app.post("/api/render/markdown", response_class=PlainTextResponse)
    async def render_markdown(report: dict[str, Any], request: Request):
        """Render a JSON audit report as Markdown with the CLI's renderer."""
        throttle(request, "tool")
        if report.get("report_type") != "website-audit" or not str(report.get("schema_version", "")).startswith("1."):
            raise HTTPException(400, detail="Not a version 1 website-audit report.")
        try:
            return to_markdown(report)
        except (KeyError, TypeError) as exc:
            raise HTTPException(400, detail="The report is missing required fields.") from exc

    @app.post("/api/tools/pagespeed")
    async def pagespeed(body: PageSpeedBody, request: Request):
        """Core Web Vitals (CrUX field data) and Lighthouse lab data via PageSpeed Insights."""
        url = target(body.url)
        throttle(request, "audit")
        return await run_pagespeed(url, body.strategy, settings.pagespeed_api_key, transport=pagespeed_transport)

    return app
