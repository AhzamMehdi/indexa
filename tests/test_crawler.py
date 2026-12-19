import asyncio

import httpx
import pytest

from indexa.crawler.crawler import CrawlError, CrawlLimits, crawl_site
from conftest import BASE, FakeSite, page


def crawl(site: FakeSite, path: str = "/", **limits):
    limits.setdefault("concurrency", 2)
    return asyncio.run(crawl_site(BASE + path, CrawlLimits(**limits), transport=site.transport()))


def test_follows_internal_links_only(site):
    site.add("/", page(links=("/a", "https://elsewhere.test/x")))
    site.add("/a", page(links=("/",)))
    result = crawl(site)
    assert set(result.pages) == {f"{BASE}/", f"{BASE}/a"}
    assert not any("elsewhere" in r for r in site.requests)


def test_max_pages_truncates(site):
    site.add("/", page(links=tuple(f"/p{i}" for i in range(10))))
    for i in range(10):
        site.add(f"/p{i}", page())
    result = crawl(site, max_pages=4)
    fetched = [r for r in result.pages.values() if not r.blocked_by_robots]
    assert len(fetched) == 4
    assert result.truncated


def test_max_depth(site):
    site.add("/", page(links=("/1",)))
    site.add("/1", page(links=("/2",)))
    site.add("/2", page(links=("/3",)))
    site.add("/3", page())
    result = crawl(site, max_depth=2)
    assert f"{BASE}/2" in result.pages and f"{BASE}/3" not in result.pages


def test_respects_robots_for_own_agent(site):
    site.add("/robots.txt", "User-agent: *\nDisallow: /private\n", content_type="text/plain")
    site.add("/", page(links=("/private/x", "/public")))
    site.add("/public", page())
    result = crawl(site)
    assert result.pages[f"{BASE}/private/x"].blocked_by_robots
    assert f"{BASE}/private/x" not in site.requests


def test_ignore_robots(site):
    site.add("/robots.txt", "User-agent: *\nDisallow: /private\n", content_type="text/plain")
    site.add("/", page(links=("/private/x",)))
    site.add("/private/x", page())
    result = crawl(site, respect_robots=False)
    assert result.pages[f"{BASE}/private/x"].status == 200


def test_unreachable_robots_limits_crawl_to_start_url(site):
    site.add("/robots.txt", "oops", status=503, content_type="text/plain")
    site.add("/", page(links=("/a",)))
    site.add("/a", page())
    result = crawl(site)
    assert result.robots.outcome == "unreachable"
    assert result.pages[f"{BASE}/"].status == 200
    assert result.pages[f"{BASE}/a"].blocked_by_robots


def test_redirects_are_recorded_and_target_crawled_once(site):
    site.add("/", page(links=("/old",)))
    site.redirect("/old", "/new")
    site.add("/new", page(links=("/", "/new")))  # links back to itself: must not be refetched
    result = crawl(site)
    old = result.pages[f"{BASE}/old"]
    assert old.is_redirect and old.redirect_target == f"{BASE}/new" and old.status == 301
    assert result.pages[f"{BASE}/new"].status == 200
    assert site.requests.count(f"{BASE}/new") == 1


def test_start_url_redirect_to_www_sets_root_host():
    site = FakeSite("https://www.example.test")
    # FakeSite only answers its own host, so serve the apex redirect separately.
    original = site.handler

    def handler(request):
        if request.url.host == "example.test":
            return httpx.Response(301, headers={"location": "https://www.example.test/"})
        return original(request)

    site.handler = handler
    site.add("/", page(links=("/a",)))
    site.add("/a", page())
    result = asyncio.run(crawl_site("https://example.test/", CrawlLimits(), transport=site.transport()))
    assert result.root_host == "www.example.test"
    assert result.pages["https://www.example.test/a"].status == 200


def test_offsite_start_redirect_is_an_error(site):
    site.redirect("/", "https://elsewhere.test/")
    with pytest.raises(CrawlError) as exc:
        crawl(site)
    assert exc.value.kind == "offsite_redirect"


def test_sitemap_urls_seed_the_crawl(site):
    site.add("/robots.txt", f"Sitemap: {BASE}/sm.xml\n", content_type="text/plain")
    site.add(
        "/sm.xml",
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{BASE}/orphan</loc></url></urlset>',
        content_type="application/xml",
    )
    site.add("/", page(links=()))
    site.add("/orphan", page())
    result = crawl(site)
    assert result.pages[f"{BASE}/orphan"].in_sitemap
    assert result.sitemaps[0].source == "robots" and result.sitemaps[0].url_count == 1


def test_canonical_targets_are_fetched(site):
    site.add("/", page(links=("/dup",)))
    site.add("/dup", page(canonical=f"{BASE}/canonical", links=()))
    result = crawl(site)
    assert result.pages[f"{BASE}/canonical"].status == 404


def test_non_html_responses_are_not_parsed(site):
    site.add("/", page(links=("/file.pdf",)))
    site.add("/file.pdf", b"%PDF-1.4", content_type="application/pdf")
    result = crawl(site)
    record = result.pages[f"{BASE}/file.pdf"]
    assert record.status == 200 and record.data is None and record.size_bytes == 0


def test_unreachable_start_url_raises():
    def handler(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(CrawlError):
        asyncio.run(crawl_site(BASE, CrawlLimits(), transport=httpx.MockTransport(handler)))
