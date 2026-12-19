"""Crawl orchestration: robots.txt, sitemaps, llms.txt and pages."""

from __future__ import annotations

import asyncio
import heapq
from dataclasses import dataclass, field
from datetime import datetime, timezone

from indexa.crawler.page import PageData, parse_html, robots_directives
from indexa.crawler.robots import ALLOW_ALL, DISALLOW_ALL, MAX_ROBOTS_BYTES, RobotsTxt
from indexa.crawler.sitemap import (
    MAX_SITEMAP_BYTES,
    MAX_URLS_PER_SITEMAP,
    SitemapDoc,
    parse_sitemap,
)
from indexa.crawler.urls import host_of, normalize_url, origin_of, path_and_query, same_site
from indexa.net.fetcher import Fetcher, FetchResult, RedirectHop
from indexa.net.safety import SafetyPolicy, validate_url

DEFAULT_USER_AGENT = "IndexaBot/0.1 (open-source site audit)"
ROBOTS_TOKEN = "indexabot"
SITEMAP_PRIORITY = 1_000_000


class CrawlError(Exception):
    """The crawl could not start (for example, the start URL is unreachable)."""

    def __init__(self, message: str, kind: str):
        super().__init__(message)
        self.kind = kind


@dataclass
class CrawlLimits:
    max_pages: int = 100
    max_depth: int = 10
    concurrency: int = 4
    timeout: float = 15.0
    max_page_bytes: int = 5 * 1024 * 1024
    max_sitemaps: int = 25
    respect_robots: bool = True
    use_sitemaps: bool = True
    user_agent: str = DEFAULT_USER_AGENT


@dataclass
class PageRecord:
    url: str
    depth: int | None
    final_url: str | None = None
    status: int | None = None
    redirects: list[RedirectHop] = field(default_factory=list)
    redirect_target: str | None = None
    content_type: str = ""
    x_robots: list[str] = field(default_factory=list)
    header_canonicals: list[str] = field(default_factory=list)
    elapsed_ms: int = 0
    size_bytes: int = 0
    truncated: bool = False
    error: str | None = None
    error_kind: str | None = None
    blocked_by_robots: bool = False
    data: PageData | None = None
    in_sitemap: bool = False

    @property
    def is_redirect(self) -> bool:
        return self.redirect_target is not None

    @property
    def is_html_ok(self) -> bool:
        return self.data is not None and self.status is not None and 200 <= self.status < 300

    @property
    def soft_redirect_target(self) -> str | None:
        """Target of a meta refresh redirect, which search engines treat like an HTTP redirect."""
        return self.data.meta_refresh_url if self.is_html_ok else None

    @property
    def noindex(self) -> bool:
        return "noindex" in self.x_robots or "none" in self.x_robots or bool(self.data and self.data.noindex)


@dataclass
class RobotsInfo:
    url: str
    outcome: str  # "ok" | "missing" | "unreachable"
    status: int | None = None
    error: str | None = None
    truncated: bool = False
    parsed: RobotsTxt = field(default_factory=RobotsTxt)
    text: str | None = None  # raw robots.txt (public content); not copied into reports


@dataclass
class TextResource:
    url: str
    status: int | None = None
    content_type: str = ""
    text: str | None = None
    error: str | None = None

    @property
    def found(self) -> bool:
        return self.text is not None


@dataclass
class CrawlResult:
    input_url: str
    start_url: str
    root_host: str
    started_at: datetime
    finished_at: datetime | None = None
    limits: CrawlLimits = field(default_factory=CrawlLimits)
    pages: dict[str, PageRecord] = field(default_factory=dict)
    robots: RobotsInfo | None = None
    sitemaps: list[SitemapDoc] = field(default_factory=list)
    sitemap_urls: list[str] = field(default_factory=list)
    llms_txt: TextResource | None = None
    truncated: bool = False
    inlinks: dict[str, list[str]] = field(default_factory=dict)

    def record(self, url: str) -> PageRecord | None:
        return self.pages.get(url)

    def resolve(self, url: str, max_hops: int = 10) -> PageRecord | None:
        """Follow recorded redirects from ``url`` to the record that served content."""
        record = self.pages.get(url)
        hops = 0
        while record is not None and (record.redirect_target or record.soft_redirect_target) and hops < max_hops:
            nxt = self.pages.get(record.redirect_target or record.soft_redirect_target)
            if nxt is None:
                return record
            record, hops = nxt, hops + 1
        return record


def _wants_body(content_type: str) -> bool:
    return content_type in ("text/html", "application/xhtml+xml", "") or content_type.endswith("xml")


class Crawler:
    def __init__(self, limits: CrawlLimits, policy: SafetyPolicy, fetcher: Fetcher):
        self.limits = limits
        self.policy = policy
        self.fetcher = fetcher
        self._queue: list[tuple[int, int, str, int | None]] = []
        self._queued: set[str] = set()
        self._order = 0
        self.progress = None  # optional callable(pages_fetched, url)

    async def crawl(self, input_url: str) -> CrawlResult:
        start = validate_url(input_url, self.policy, assume_scheme=True)
        result = CrawlResult(
            input_url=input_url,
            start_url=start,
            root_host=host_of(start),
            started_at=datetime.now(timezone.utc),
            limits=self.limits,
        )

        first = await self.fetcher.fetch(start, max_bytes=self.limits.max_page_bytes, body_types=_wants_body)
        if first.error and first.status is None:
            raise CrawlError(f"could not fetch {start}: {first.error}", first.error_kind or "fetch_error")
        if first.redirects and first.error is None:
            final_host = host_of(first.final_url)
            if not same_site(first.final_url, result.root_host):
                raise CrawlError(
                    f"{start} redirects to another site ({first.final_url}); audit that URL directly",
                    "offsite_redirect",
                )
            result.root_host = final_host

        origin = origin_of(first.final_url)
        result.robots = await self._fetch_robots(origin)
        result.llms_txt = await self._fetch_text(f"{origin}/llms.txt")
        if self.limits.use_sitemaps:
            await self._load_sitemaps(result, origin)

        self._store(result, start, depth=0, fetched=first)
        sitemap_set = set(result.sitemap_urls)
        for url in result.sitemap_urls:
            if same_site(url, result.root_host):
                self._enqueue(url, None, SITEMAP_PRIORITY)
        await self._crawl_queue(result)

        for record in result.pages.values():
            record.in_sitemap = record.url in sitemap_set
        result.finished_at = datetime.now(timezone.utc)
        return result

    # -- queue -------------------------------------------------------------

    def _enqueue(self, url: str, depth: int | None, priority: int | None = None) -> None:
        if url in self._queued:
            return
        self._queued.add(url)
        self._order += 1
        if priority is None:
            priority = depth if depth is not None else SITEMAP_PRIORITY
        heapq.heappush(self._queue, (priority, self._order, url, depth))

    def _robots_allows(self, result: CrawlResult, url: str) -> bool:
        if not self.limits.respect_robots or result.robots is None:
            return True
        return result.robots.parsed.is_allowed(ROBOTS_TOKEN, path_and_query(url))

    async def _crawl_queue(self, result: CrawlResult) -> None:
        batch_size = max(1, self.limits.concurrency) * 2
        fetched = 1  # the start URL
        while self._queue:
            batch: list[tuple[str, int | None]] = []
            while self._queue and len(batch) < batch_size:
                _, _, url, depth = heapq.heappop(self._queue)
                if url in result.pages:
                    continue
                if not self._robots_allows(result, url):
                    result.pages[url] = PageRecord(url=url, depth=depth, blocked_by_robots=True)
                    continue
                if fetched + len(batch) >= self.limits.max_pages:
                    result.truncated = True
                    self._queue.clear()
                    break
                batch.append((url, depth))
            if not batch:
                continue
            responses = await asyncio.gather(
                *(
                    self.fetcher.fetch(url, max_bytes=self.limits.max_page_bytes, body_types=_wants_body)
                    for url, _ in batch
                )
            )
            for (url, depth), response in zip(batch, responses):
                self._store(result, url, depth, response)
                fetched += 1
                if self.progress:
                    self.progress(fetched, url)

    # -- storing pages -------------------------------------------------------

    def _store(self, result: CrawlResult, url: str, depth: int | None, fetched: FetchResult) -> None:
        self._queued.add(url)
        if fetched.redirects:
            final = normalize_url(fetched.final_url) or fetched.final_url
            result.pages[url] = PageRecord(
                url=url,
                depth=depth,
                final_url=final,
                status=fetched.redirects[0].status,
                redirects=list(fetched.redirects),
                redirect_target=final,
                elapsed_ms=fetched.elapsed_ms,
                error=fetched.error,
                error_kind=fetched.error_kind,
            )
            for hop in fetched.redirects[1:]:
                self._queued.add(hop.url)
            if fetched.error or not same_site(final, result.root_host) or final in result.pages:
                return
            self._queued.add(final)
            url = final
            if not self._robots_allows(result, final) and depth != 0:
                result.pages[final] = PageRecord(url=final, depth=depth, blocked_by_robots=True)
                return

        record = PageRecord(
            url=url,
            depth=depth,
            final_url=url,
            status=fetched.status,
            content_type=fetched.content_type,
            elapsed_ms=fetched.elapsed_ms,
            size_bytes=len(fetched.body),
            truncated=fetched.truncated,
            error=fetched.error,
            error_kind=fetched.error_kind,
        )
        x_robots = fetched.headers.get("x-robots-tag")
        if x_robots:
            record.x_robots = robots_directives(x_robots)
        record.header_canonicals = _link_header_canonicals(fetched.headers.get("link", ""), url)
        result.pages[url] = record

        if fetched.error or not fetched.is_html or not fetched.ok:
            return
        record.data = parse_html(fetched.body, url, result.root_host, fetched.charset)

        next_depth = None if depth is None else depth + 1
        for link in record.data.links:
            if not link.internal:
                continue
            sources = result.inlinks.setdefault(link.url, [])
            if url not in sources:
                sources.append(url)
            if next_depth is None or next_depth <= self.limits.max_depth:
                self._enqueue(link.url, next_depth)
        refresh = record.data.meta_refresh_url
        if refresh and same_site(refresh, result.root_host):
            sources = result.inlinks.setdefault(refresh, [])
            if url not in sources:
                sources.append(url)
            self._enqueue(refresh, depth)
        for canonical in record.data.canonical_urls + record.header_canonicals:
            if same_site(canonical, result.root_host):
                self._enqueue(canonical, next_depth)

    # -- site-level resources --------------------------------------------------

    async def _fetch_robots(self, origin: str) -> RobotsInfo:
        return await fetch_robots(self.fetcher, origin)

    async def _fetch_text(self, url: str) -> TextResource:
        return await fetch_text(self.fetcher, url)

    async def _load_sitemaps(self, result: CrawlResult, origin: str) -> None:
        result.sitemaps, result.sitemap_urls = await load_sitemaps(
            self.fetcher, origin, result.robots, result.root_host, self.limits.max_sitemaps
        )


async def fetch_robots(fetcher: Fetcher, origin: str) -> RobotsInfo:
    """Fetch and interpret ``origin``/robots.txt following RFC 9309 status handling."""
    url = f"{origin}/robots.txt"
    fetched = await fetcher.fetch(url, max_bytes=MAX_ROBOTS_BYTES)
    info = RobotsInfo(url=url, outcome="ok", status=fetched.status, error=fetched.error, truncated=fetched.truncated)
    if fetched.status is not None and 200 <= fetched.status < 300 and not fetched.error:
        info.text = fetched.text()
        info.parsed = RobotsTxt.parse(info.text)
    elif fetched.status is not None and 400 <= fetched.status < 500 and fetched.status != 429:
        # RFC 9309 §2.3.1.3: "unavailable" means crawlers may access everything.
        info.outcome, info.parsed = "missing", ALLOW_ALL
    else:
        # RFC 9309 §2.3.1.4: "unreachable" (5xx, 429, network errors, or a
        # redirect loop) means crawlers must assume everything is disallowed.
        info.outcome, info.parsed = "unreachable", DISALLOW_ALL
    return info


async def fetch_text(fetcher: Fetcher, url: str, max_bytes: int = 1024 * 1024) -> TextResource:
    fetched = await fetcher.fetch(url, max_bytes=max_bytes)
    resource = TextResource(url=url, status=fetched.status, content_type=fetched.content_type, error=fetched.error)
    if fetched.ok:
        resource.text = fetched.text()
    return resource


async def load_sitemaps(
    fetcher: Fetcher,
    origin: str,
    robots: RobotsInfo | None,
    root_host: str,
    max_sitemaps: int = 25,
) -> tuple[list[SitemapDoc], list[str]]:
    """Discover sitemaps (robots.txt, else /sitemap.xml), follow indexes, collect same-site URLs."""
    pending: list[tuple[str, str]] = []
    if robots and robots.parsed.sitemaps:
        for loc in robots.parsed.sitemaps:
            url = normalize_url(loc)
            if url:
                pending.append((url, "robots"))
    if not pending:
        pending.append((f"{origin}/sitemap.xml", "default"))

    docs: list[SitemapDoc] = []
    seen: set[str] = set()
    collected: list[str] = []
    collected_set: set[str] = set()
    while pending and len(docs) < max_sitemaps:
        url, source = pending.pop(0)
        if url in seen:
            continue
        seen.add(url)
        doc = SitemapDoc(url=url, source=source)
        docs.append(doc)
        fetched = await fetcher.fetch(url, max_bytes=MAX_SITEMAP_BYTES)
        doc.status = fetched.status
        if not fetched.ok:
            doc.error = fetched.error or f"HTTP {fetched.status}"
            continue
        parsed = parse_sitemap(fetched.body)
        doc.kind, doc.error = parsed.kind, parsed.error
        if fetched.truncated or parsed.decompressed_too_large:
            doc.error = "sitemap exceeds the 50 MB protocol limit and was only partly read"
        if parsed.kind == "sitemapindex":
            for loc in parsed.locs:
                child = normalize_url(loc)
                if child and child not in seen:
                    doc.child_sitemaps.append(child)
                    pending.append((child, "index"))
            continue
        doc.url_count = len(parsed.locs)
        for loc in parsed.locs:
            page_url = normalize_url(loc)
            if not page_url:
                continue
            if not same_site(page_url, root_host):
                if len(doc.foreign_urls) < 20:
                    doc.foreign_urls.append(page_url)
                continue
            if page_url not in collected_set and len(collected) < MAX_URLS_PER_SITEMAP:
                collected_set.add(page_url)
                collected.append(page_url)
    return docs, collected


def _link_header_canonicals(header: str, base: str) -> list[str]:
    """Extract rel=canonical targets from an HTTP ``Link`` header."""
    out = []
    for part in header.split(","):
        if "rel" not in part.lower() or "canonical" not in part.lower():
            continue
        start, end = part.find("<"), part.find(">")
        if start != -1 and end > start:
            params = part[end + 1 :].lower().replace(" ", "")
            if 'rel="canonical"' in params or "rel=canonical" in params:
                url = normalize_url(part[start + 1 : end], base)
                if url:
                    out.append(url)
    return out


async def crawl_site(
    url: str,
    limits: CrawlLimits | None = None,
    policy: SafetyPolicy | None = None,
    *,
    transport=None,
    resolver=None,
    progress=None,
) -> CrawlResult:
    limits = limits or CrawlLimits()
    policy = policy or SafetyPolicy()
    fetcher = Fetcher(
        policy,
        user_agent=limits.user_agent,
        timeout=limits.timeout,
        concurrency=limits.concurrency,
        transport=transport,
        resolver=resolver,
    )
    async with fetcher:
        crawler = Crawler(limits, policy, fetcher)
        crawler.progress = progress
        return await crawler.crawl(url)
