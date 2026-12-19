"""Read-only view of a crawl that audit rules query."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

from indexa.crawler.crawler import CrawlResult, PageRecord
from indexa.crawler.urls import origin_of, path_and_query


@dataclass
class AuditContext:
    crawl: CrawlResult
    pagespeed: list[dict[str, Any]] | None = None
    extras: dict[str, Any] = field(default_factory=dict)

    @property
    def root_url(self) -> str:
        return origin_of(self.crawl.start_url) + "/"

    @cached_property
    def home(self) -> PageRecord | None:
        return self.crawl.resolve(self.crawl.start_url)

    def html_pages(self) -> list[PageRecord]:
        """Pages that returned 2xx HTML and were parsed, in crawl order.

        Meta refresh redirect stubs are excluded: like HTTP redirects, they are
        not content pages, so content rules do not apply to them.
        """
        return [r for r in self.crawl.pages.values() if r.is_html_ok and not r.soft_redirect_target]

    def canonical_target(self, page: PageRecord) -> str | None:
        urls = (page.data.canonical_urls if page.data else []) + page.header_canonicals
        return urls[0] if urls else None

    def is_canonical_self(self, page: PageRecord) -> bool:
        target = self.canonical_target(page)
        return target is None or target == page.url

    def indexable_pages(self) -> list[PageRecord]:
        """2xx HTML pages without noindex that are their own canonical."""
        return [p for p in self.html_pages() if not p.noindex and self.is_canonical_self(p)]

    def status_of(self, url: str) -> PageRecord | None:
        return self.crawl.pages.get(url)

    def inlinks(self, url: str) -> list[str]:
        return self.crawl.inlinks.get(url, [])

    def robots_decision(self, agent: str, url: str):
        """robots.txt decision for ``agent`` on ``url``, or None if robots.txt was not readable."""
        robots = self.crawl.robots
        if robots is None or robots.outcome != "ok":
            return None
        return robots.parsed.decide(agent, path_and_query(url))


def sample(items, limit: int = 10) -> list:
    """First ``limit`` items of a sequence, for bounded evidence lists."""
    return list(items)[:limit]
