"""Assemble the versioned JSON audit report.

The JSON report is the contract between the CLI, the future web app and any
other consumer. Its schema lives in ``indexa/schemas/audit-report.v1.json``.
Within major version 1, fields may be added but never removed or renamed.
Raw page HTML and credentials are never included.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from indexa import TOOL_NAME, __version__
from indexa.audit.context import AuditContext
from indexa.audit.engine import AuditOutcome
from indexa.crawler.crawler import CrawlResult, PageRecord
from indexa.crawler.urls import strip_www
from indexa.data.ai_crawlers import AI_CRAWLERS, SEARCH_CRAWLERS

SCHEMA_VERSION = "1.0.0"
REPORT_TYPE = "website-audit"


def _iso(value) -> str | None:
    return value.isoformat(timespec="seconds") if value else None


def _page(ctx: AuditContext, record: PageRecord, indexable: set[str]) -> dict[str, Any]:
    data = record.data
    internal = [link for link in data.links if link.internal] if data else []
    return {
        "url": record.url,
        "final_url": record.final_url,
        "status": record.status,
        "depth": record.depth,
        "redirect_target": record.redirect_target,
        "content_type": record.content_type or None,
        "elapsed_ms": record.elapsed_ms,
        "size_bytes": record.size_bytes,
        "truncated": record.truncated,
        "error": record.error,
        "blocked_by_robots": record.blocked_by_robots,
        "in_sitemap": record.in_sitemap,
        "indexable": record.url in indexable,
        "noindex": record.noindex if data else None,
        "title": data.titles[0] if data and data.titles else None,
        "meta_description": data.meta_descriptions[0] if data and data.meta_descriptions else None,
        "h1": data.h1s[0] if data and data.h1s else None,
        "canonical": ctx.canonical_target(record) if data else None,
        "lang": data.lang if data else None,
        "word_count": data.word_count if data else None,
        "schema_types": data.schema_types if data else [],
        "inlinks": len(ctx.inlinks(record.url)),
        "internal_links": len(internal),
        "external_links": (len(data.links) - len(internal)) if data else 0,
    }


def _crawler_access(ctx: AuditContext, crawlers) -> list[dict[str, Any]]:
    rows = []
    for crawler in crawlers:
        decision = ctx.robots_decision(crawler.token, ctx.crawl.start_url)
        rows.append(
            {
                "agent": crawler.token,
                "operator": crawler.operator,
                "purpose": crawler.purpose,
                "allowed": None if decision is None else decision.allowed,
                "matched_rule": decision.rule.directive if decision and decision.rule else None,
                "has_own_group": bool(ctx.crawl.robots and ctx.crawl.robots.parsed.has_group_for(crawler.token)),
            }
        )
    return rows


def build_report(
    crawl: CrawlResult,
    outcome: AuditOutcome,
    *,
    ctx: AuditContext,
    interface: str = "api",
    pagespeed_strategies: list[str] | None = None,
) -> dict[str, Any]:
    indexable = {p.url for p in ctx.indexable_pages()}
    html_pages = ctx.html_pages()
    severities = Counter(f.severity.value for f in outcome.findings)
    duration_ms = (
        int((crawl.finished_at - crawl.started_at).total_seconds() * 1000) if crawl.finished_at else None
    )
    robots = crawl.robots
    llms = crawl.llms_txt
    return {
        "schema_version": SCHEMA_VERSION,
        "report_type": REPORT_TYPE,
        "tool": {"name": TOOL_NAME, "version": __version__},
        "provenance": {
            "interface": interface,
            "started_at": _iso(crawl.started_at),
            "finished_at": _iso(crawl.finished_at),
            "duration_ms": duration_ms,
            "settings": {
                "max_pages": crawl.limits.max_pages,
                "max_depth": crawl.limits.max_depth,
                "respect_robots": crawl.limits.respect_robots,
                "use_sitemaps": crawl.limits.use_sitemaps,
                "user_agent": crawl.limits.user_agent,
                "pagespeed": pagespeed_strategies or [],
            },
            "ai_used": False,
        },
        "site": {
            "site_id": strip_www(crawl.root_host),
            "host": crawl.root_host,
            "input_url": crawl.input_url,
            "start_url": crawl.start_url,
        },
        "summary": {
            "pages_crawled": sum(1 for p in crawl.pages.values() if not p.blocked_by_robots),
            "html_pages": len(html_pages),
            "indexable_pages": len(indexable),
            "blocked_by_robots": sum(1 for p in crawl.pages.values() if p.blocked_by_robots),
            "sitemap_urls": len(crawl.sitemap_urls),
            "truncated": crawl.truncated,
            "findings": {
                "total": len(outcome.findings),
                "error": severities.get("error", 0),
                "warning": severities.get("warning", 0),
                "notice": severities.get("notice", 0),
            },
            "by_rule": dict(sorted(Counter(f.rule_id for f in outcome.findings).items())),
            "rules_run": len(outcome.rules_run),
            "rules_skipped": outcome.rules_skipped,
            "rule_errors": outcome.rule_errors,
        },
        "robots": {
            "url": robots.url if robots else None,
            "outcome": robots.outcome if robots else None,
            "status": robots.status if robots else None,
            "sitemaps": robots.parsed.sitemaps if robots else [],
            "search_crawlers": _crawler_access(ctx, SEARCH_CRAWLERS),
            "ai_crawlers": _crawler_access(ctx, AI_CRAWLERS),
        },
        "sitemaps": [
            {
                "url": doc.url,
                "source": doc.source,
                "status": doc.status,
                "kind": doc.kind,
                "url_count": doc.url_count,
                "child_sitemaps": doc.child_sitemaps,
                "error": doc.error,
            }
            for doc in crawl.sitemaps
        ],
        "llms_txt": {
            "url": llms.url if llms else None,
            "found": bool(llms and llms.found),
            "status": llms.status if llms else None,
            "content_type": (llms.content_type or None) if llms else None,
        },
        "performance": ctx.pagespeed,
        "pages": [_page(ctx, record, indexable) for record in crawl.pages.values()],
        "findings": [finding.to_dict() for finding in outcome.findings],
    }
