"""Programmatic entry point. The CLI and any future web API call this.

Example::

    from indexa.api import audit
    report = audit("https://example.com", limits=CrawlLimits(max_pages=20))
    print(report["summary"]["findings"])
"""

from __future__ import annotations

import asyncio
from typing import Any

from indexa.audit.context import AuditContext
from indexa.audit.engine import run_rules
from indexa.crawler.crawler import CrawlLimits, crawl_site
from indexa.integrations.pagespeed import run_pagespeed
from indexa.net.safety import SafetyPolicy
from indexa.report.builder import build_report


async def audit_async(
    url: str,
    *,
    limits: CrawlLimits | None = None,
    policy: SafetyPolicy | None = None,
    pagespeed: list[str] | None = None,
    pagespeed_api_key: str | None = None,
    interface: str = "api",
    transport=None,
    resolver=None,
    pagespeed_transport=None,
    progress=None,
) -> dict[str, Any]:
    """Crawl ``url``, run every deterministic rule and return the JSON report dict.

    ``pagespeed`` lists PageSpeed Insights strategies ("mobile", "desktop") to
    run for the start page; leave it empty to make no third-party requests.
    """
    crawl = await crawl_site(url, limits, policy, transport=transport, resolver=resolver, progress=progress)

    pagespeed_results = None
    if pagespeed:
        home = crawl.resolve(crawl.start_url)
        target = home.url if home else crawl.start_url
        pagespeed_results = list(
            await asyncio.gather(
                *(run_pagespeed(target, s, pagespeed_api_key, transport=pagespeed_transport) for s in pagespeed)
            )
        )

    ctx = AuditContext(crawl=crawl, pagespeed=pagespeed_results)
    outcome = run_rules(ctx)
    return build_report(crawl, outcome, ctx=ctx, interface=interface, pagespeed_strategies=pagespeed)


def audit(url: str, **kwargs) -> dict[str, Any]:
    """Synchronous wrapper around :func:`audit_async`."""
    return asyncio.run(audit_async(url, **kwargs))
