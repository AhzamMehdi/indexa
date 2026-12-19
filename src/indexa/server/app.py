"""The local server behind Indexa's browser interface.

``indexa`` starts it on 127.0.0.1 and opens the browser. Every tool endpoint
calls the same engine functions as the CLI (PRD §8.3); the interface itself is
a static build served from ``indexa/ui/static``.

Because it runs on the user's machine, the server defends against the web
pages the user visits rather than against the user:

* it only answers requests whose Host is localhost, which blocks DNS
  rebinding (a remote site that re-points its name at 127.0.0.1);
* requests that change anything must carry an ``X-Indexa`` header, which a
  cross-site page cannot add without a CORS preflight this server never
  approves;
* keys are kept in the OS credential store and never returned to the browser.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from indexa import __version__
from indexa.ai import credentials
from indexa.ai.openrouter import OpenRouterError, PendingFlows, exchange
from indexa.ai.providers import PROVIDERS
from indexa.ai.verify import check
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

PACKAGED_UI = Path(__file__).resolve().parent.parent / "ui" / "static"
LOCAL_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "[::1]"})
CLIENT_HEADER = "x-indexa"
MAX_PASTE_BYTES = 512 * 1024

# For endpoints that never touch the network: URL syntax checks only.
_SYNTAX_ONLY = SafetyPolicy(allow_private=True)


@dataclass
class ServerSettings:
    allow_private: bool = False  # set by `indexa --allow-private`, to audit local dev servers
    default_max_pages: int = 100
    max_pages_limit: int = 5000
    max_concurrent_audits: int = 2
    audit_timeout: float = 1800.0
    static_dir: Path | None = field(default_factory=lambda: PACKAGED_UI)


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


class KeyBody(BaseModel):
    key: str = Field(min_length=8, max_length=1000)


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


def hostname(host_header: str) -> str:
    """The host part of a Host header, lower-cased, without the port."""
    host = host_header.strip().lower()
    if host.startswith("["):
        return host[: host.find("]") + 1]
    return host.split(":", 1)[0]


_UI_MISSING = """<!doctype html><meta charset="utf-8"><title>Indexa</title>
<body style="font-family:system-ui;max-width:40rem;margin:4rem auto;line-height:1.5">
<h1>Indexa is running, but its interface isn't built</h1>
<p>This happens when Indexa is installed from a source checkout. Build the interface once:</p>
<pre>cd apps/web
npm install
npm run build</pre>
<p>Then restart <code>indexa</code>. The command-line tools (<code>indexa audit</code>) work without it.</p>
</body>"""


def create_app(
    settings: ServerSettings | None = None,
    *,
    transport=None,
    pagespeed_transport=None,
    provider_transport=None,
) -> FastAPI:
    """Build the app. The ``*_transport`` arguments replace network layers in tests."""
    settings = settings or ServerSettings()
    policy = SafetyPolicy(allow_private=settings.allow_private)
    audit_slots = asyncio.Semaphore(settings.max_concurrent_audits)
    openrouter_flows = PendingFlows()

    app = FastAPI(title="Indexa", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if hostname(request.headers.get("host", "")) not in LOCAL_HOSTNAMES:
            return PlainTextResponse("Indexa only answers requests addressed to localhost.", status_code=403)
        if (
            request.method not in ("GET", "HEAD", "OPTIONS")
            and request.url.path.startswith("/api/")
            and request.headers.get(CLIENT_HEADER) != "1"
        ):
            return JSONResponse({"detail": "Missing X-Indexa header."}, status_code=403)
        return await call_next(request)

    def target(url: str) -> str:
        try:
            return validate_url(url, policy, assume_scheme=True)
        except UnsafeTargetError as exc:
            hint = "" if settings.allow_private else " To check a local development server, start Indexa with `indexa --allow-private`."
            raise HTTPException(400, detail=f"{exc}.{hint}") from exc
        except InvalidURLError as exc:
            raise HTTPException(400, detail=str(exc)) from exc

    def fetcher() -> Fetcher:
        return Fetcher(policy, user_agent=DEFAULT_USER_AGENT, timeout=15.0, concurrency=4, transport=transport)

    # -- app information ---------------------------------------------------------

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "version": __version__}

    @app.get("/api/status")
    async def status():
        return {
            "version": __version__,
            "allow_private": settings.allow_private,
            "default_max_pages": settings.default_max_pages,
            "max_pages_limit": settings.max_pages_limit,
            "pagespeed_connected": credentials.get("pagespeed").connected,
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

    # -- tools -------------------------------------------------------------------

    @app.post("/api/audit")
    async def run_audit(body: AuditBody):
        """Full website audit."""
        url = target(body.url)
        max_pages = min(body.max_pages or settings.default_max_pages, settings.max_pages_limit)
        return await _audit(url, CrawlLimits(max_pages=max_pages))

    @app.post("/api/tools/page")
    async def page_check(body: UrlBody):
        """Audit a single page (no crawl beyond it, no sitemaps)."""
        return await _audit(target(body.url), CrawlLimits(max_pages=1, use_sitemaps=False))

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
    async def robots_check(body: UrlBody):
        """Fetch a site's robots.txt and show which crawlers may reach the URL."""
        url = target(body.url)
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
    async def robots_test(body: RobotsTestBody):
        """Test pasted robots.txt rules against a URL. Makes no network requests."""
        # Nothing is fetched, so only the URL's syntax matters.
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
    async def sitemap_check(body: UrlBody):
        """Discover and validate a site's sitemaps."""
        url = target(body.url)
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
    async def llms_txt_check(body: UrlBody):
        """Fetch /llms.txt and check it against the llmstxt.org proposal."""
        url = target(body.url)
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
    async def schema_check(body: SchemaBody):
        """Check JSON-LD from a page URL or pasted code."""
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
    async def render_markdown(report: dict[str, Any]):
        """Render a JSON audit report as Markdown with the CLI's renderer."""
        if report.get("report_type") != "website-audit" or not str(report.get("schema_version", "")).startswith("1."):
            raise HTTPException(400, detail="Not a version 1 website-audit report.")
        try:
            return to_markdown(report)
        except (KeyError, TypeError) as exc:
            raise HTTPException(400, detail="The report is missing required fields.") from exc

    @app.post("/api/tools/pagespeed")
    async def pagespeed(body: PageSpeedBody):
        """Core Web Vitals (CrUX field data) and Lighthouse lab data via PageSpeed Insights."""
        url = target(body.url)
        key = credentials.get("pagespeed").key
        return await run_pagespeed(url, body.strategy, key, transport=pagespeed_transport)

    # -- connections (AI providers and keyed services) ---------------------------

    async def connection_row(provider_id: str) -> dict[str, Any]:
        provider = PROVIDERS[provider_id]
        credential = credentials.get(provider_id)
        row = {
            "id": provider.id,
            "name": provider.name,
            "kind": provider.kind,
            "note": provider.note,
            "key_url": provider.key_url,
            "needs_key": provider.needs_key,
            "sign_in": provider.sign_in,
            "env_vars": list(provider.env_vars),
            "connected": credential.connected,
            "source": credential.source,
            "description": credential.describe(),
        }
        if not provider.needs_key:
            result = await check(provider_id, None, transport=provider_transport)
            row.update(connected=result.ok, description=result.message)
        return row

    def provider_or_404(provider_id: str):
        if provider_id not in PROVIDERS:
            raise HTTPException(404, detail=f"Unknown provider {provider_id!r}.")
        return PROVIDERS[provider_id]

    @app.get("/api/connections")
    async def connections():
        return await asyncio.gather(*(connection_row(p) for p in PROVIDERS))

    @app.post("/api/connections/{provider_id}")
    async def connect(provider_id: str, body: KeyBody):
        """Check a pasted key, then keep it in the OS credential store."""
        provider = provider_or_404(provider_id)
        if not provider.needs_key:
            raise HTTPException(400, detail=f"{provider.name} doesn't use a key.")
        key = body.key.strip()
        if any(ch.isspace() for ch in key):
            raise HTTPException(400, detail="That doesn't look like a key: it contains spaces or line breaks.")
        result = await check(provider_id, key, transport=provider_transport)
        if not result.ok:
            raise HTTPException(400, detail=result.message)
        try:
            credentials.store_key(provider_id, key)
        except credentials.CredentialStoreError as exc:
            raise HTTPException(500, detail=str(exc)) from exc
        return {**await connection_row(provider_id), "message": result.message}

    @app.post("/api/connections/{provider_id}/sign-in")
    async def connect_with_sign_in(provider_id: str):
        """Use the Anthropic CLI sign-in (`ant auth login`) instead of a key."""
        provider = provider_or_404(provider_id)
        if provider.sign_in != "ant":
            raise HTTPException(400, detail=f"{provider.name} has no command-line sign-in.")
        result = await check(provider_id, None, transport=provider_transport)
        if not result.ok:
            raise HTTPException(400, detail=result.message)
        credentials.use_sign_in(provider_id)
        return {**await connection_row(provider_id), "message": result.message}

    @app.post("/api/connections/{provider_id}/test")
    async def test_connection(provider_id: str):
        provider = provider_or_404(provider_id)
        credential = credentials.get(provider_id)
        if provider.needs_key and not credential.connected:
            raise HTTPException(400, detail=f"{provider.name} isn't connected.")
        result = await check(provider_id, credential.key, transport=provider_transport)
        return {"ok": result.ok, "message": result.message}

    @app.delete("/api/connections/{provider_id}")
    async def disconnect(provider_id: str):
        provider = provider_or_404(provider_id)
        try:
            credentials.delete(provider_id)
        except credentials.CredentialStoreError as exc:
            raise HTTPException(500, detail=str(exc)) from exc
        row = await connection_row(provider_id)
        if row["source"] and row["source"].startswith("env:"):
            row["message"] = f"Still connected through the {row['source'][4:]} environment variable; remove it there."
        else:
            row["message"] = f"Disconnected {provider.name}."
        return row

    @app.get("/api/connect/openrouter/start")
    async def openrouter_start(request: Request):
        """Begin the OpenRouter browser sign-in. OpenRouter documents localhost callbacks on any port."""
        flow = openrouter_flows.start()
        port = request.url.port or 80
        callback = f"http://localhost:{port}/api/connect/openrouter/callback"
        return RedirectResponse(flow.authorize_url(callback), status_code=307)

    @app.get("/api/connect/openrouter/callback")
    async def openrouter_callback(code: str | None = None, state: str | None = None):
        try:
            if not code:
                raise OpenRouterError("OpenRouter didn't return a sign-in code (was access denied?).")
            flow = openrouter_flows.finish(state)
            key = await exchange(code, flow, transport=provider_transport)
            credentials.store_key("openrouter", key)
        except (OpenRouterError, credentials.CredentialStoreError) as exc:
            return RedirectResponse(f"/settings/?error={quote(str(exc))}", status_code=303)
        return RedirectResponse("/settings/?connected=openrouter", status_code=303)

    # -- the interface -----------------------------------------------------------

    if settings.static_dir and (settings.static_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="ui")
    else:

        @app.get("/", response_class=HTMLResponse)
        async def ui_missing():
            return _UI_MISSING

    return app
