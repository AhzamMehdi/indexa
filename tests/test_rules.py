"""Each rule is checked against a site built to trigger (or not trigger) it."""

import json

import pytest

from indexa.audit.registry import all_rules
from conftest import BASE, FakeSite, clean_site, findings, page, sitemap, urls

def test_clean_site_has_no_findings():
    report = clean_site().audit()
    assert report["findings"] == [], json.dumps(report["findings"], indent=2)
    assert report["summary"]["indexable_pages"] == 2


@pytest.mark.parametrize(
    "rule_id, expected",
    [
        ("links.broken_internal", {"/gone"}),
        ("sitemaps.url_error", {"/gone"}),
        ("links.internal_redirect", {"/redirect-me", "http://example.test/insecure"}),
        ("sitemaps.url_redirect", {"/redirect-me"}),
        ("indexability.noindex", {"/noindex"}),
        ("sitemaps.url_noindex", {"/noindex"}),
        ("sitemaps.url_non_canonical", {"/dup-canonical"}),
        ("canonical.non_self", {"/dup-canonical"}),
        ("metadata.title.duplicate", {"/about", "/contact"}),
        ("metadata.description.missing", {"/about", "/app"}),
        ("headings.h1.missing", {"/contact", "/app"}),
        ("metadata.viewport.missing", {"/contact", "/app"}),
        ("metadata.lang.missing", {"/contact"}),
        ("structured-data.required_property", {"/product"}),
        ("structured-data.jsonld.invalid", {"/product"}),
        ("ai-readiness.js_dependent", {"/app"}),
        ("headings.skipped_level", {"/headings"}),
        ("headings.h1.multiple", {"/headings"}),
        ("content.images_missing_alt", {"/headings"}),
        ("links.nofollow_internal", {"/headings"}),
        ("links.orphan", {"/orphan"}),
        ("sitemaps.url_blocked", {"/private/page"}),
        ("sitemaps.foreign_urls", {"/sitemap.xml"}),
        ("links.insecure_internal", {"/"}),
        ("ai-readiness.llms_txt.invalid", {"/llms.txt"}),
    ],
)
def test_rule_flags_expected_urls(messy, rule_id, expected):
    assert urls(messy, rule_id) == {p if p.startswith("http") else BASE + p for p in expected}


def test_ai_crawler_severity_depends_on_purpose(messy):
    by_agent = {f["evidence"]["agent"]: f["severity"] for f in findings(messy, "ai-readiness.crawlers_blocked")}
    assert by_agent["GPTBot"] == "notice"  # training
    assert by_agent["PerplexityBot"] == "warning"  # search
    assert "ClaudeBot" not in by_agent


def test_required_property_names_the_missing_group(messy):
    (finding,) = findings(messy, "structured-data.required_property")
    assert finding["evidence"] == {"type": "Product", "property": "offers or review or aggregateRating"}


def test_broken_link_evidence_lists_sources(messy):
    (finding,) = findings(messy, "links.broken_internal")
    assert finding["evidence"]["status"] == 404
    assert finding["evidence"]["linked_from"] == [f"{BASE}/"]


def test_home_noindex_is_an_error(site):
    site.add("/", page(head='<meta name="robots" content="noindex">'))
    (finding,) = findings(site.audit(), "indexability.noindex")
    assert finding["severity"] == "error"


def test_x_robots_tag_header_noindex(site):
    site.add("/", page(links=("/a",)))
    site.add("/a", page(), headers={"X-Robots-Tag": "noindex"})
    (finding,) = findings(site.audit(), "indexability.noindex")
    assert finding["evidence"]["source"] == ["x-robots-tag"]


def test_robots_rules(site):
    site.add("/robots.txt", "boom", status=500, content_type="text/plain")
    site.add("/", page())
    report = site.audit()
    assert findings(report, "crawlability.robots_unreachable")
    assert not findings(report, "crawlability.robots_missing")


def test_robots_blocking_googlebot_is_an_error(site):
    site.add("/robots.txt", "User-agent: Googlebot\nDisallow: /\n", content_type="text/plain")
    site.add("/", page())
    (finding,) = findings(site.audit(), "crawlability.robots_blocks_search")
    assert finding["evidence"]["agent"] == "Googlebot" and finding["severity"] == "error"


def test_missing_robots_and_sitemap(site):
    site.add("/", page())
    report = site.audit()
    assert findings(report, "crawlability.robots_missing")
    assert findings(report, "sitemaps.missing")
    assert findings(report, "ai-readiness.llms_txt.missing")


def test_sitemap_at_default_location_not_in_robots(site):
    site.add("/sitemap.xml", sitemap("/"), content_type="application/xml")
    site.add("/", page())
    report = site.audit()
    assert urls(report, "sitemaps.not_in_robots") == {f"{BASE}/sitemap.xml"}
    assert not findings(report, "sitemaps.missing")


def test_sitemap_listed_in_robots_but_missing(site):
    site.add("/robots.txt", f"Sitemap: {BASE}/gone.xml\n", content_type="text/plain")
    site.add("/", page())
    report = site.audit()
    assert urls(report, "sitemaps.fetch_error") == {f"{BASE}/gone.xml"}


def test_invalid_sitemap(site):
    site.add("/sitemap.xml", "<urlset><url>", content_type="application/xml")
    site.add("/", page())
    assert findings(site.audit(), "sitemaps.parse_error")


def test_redirect_chain_and_temporary_redirect(site):
    site.add("/", page(links=("/a",)))
    site.redirect("/a", "/b", status=302)
    site.redirect("/b", "/c")
    site.add("/c", page())
    report = site.audit()
    assert urls(report, "crawlability.redirect_chain") == {f"{BASE}/a"}
    assert urls(report, "crawlability.temporary_redirect") == {f"{BASE}/a"}


def test_canonical_problems(site):
    site.add("/", page(links=("/multi", "/to-404", "/cross", "/http")))
    site.add("/multi", page(head=f'<link rel="canonical" href="{BASE}/a"><link rel="canonical" href="{BASE}/b">'))
    site.add("/to-404", page(canonical=f"{BASE}/missing"))
    site.add("/cross", page(canonical="https://elsewhere.test/page"))
    site.add("/http", page(canonical="http://example.test/http"))
    report = site.audit()
    assert urls(report, "canonical.multiple") == {f"{BASE}/multi"}
    assert urls(report, "canonical.target_error") >= {f"{BASE}/to-404"}
    assert urls(report, "canonical.cross_domain") == {f"{BASE}/cross"}
    assert urls(report, "canonical.insecure") == {f"{BASE}/http"}


def test_crawl_limit_notice(site):
    site.add("/", page(links=("/a", "/b", "/c")))
    for path in ("/a", "/b", "/c"):
        site.add(path, page())
    report = site.audit(max_pages=2)
    assert findings(report, "crawlability.crawl_limit_reached")
    assert not findings(report, "links.orphan")  # cannot be judged on a partial crawl


def test_start_url_error(site):
    site.add("/", "server error", status=500, content_type="text/plain")
    assert findings(site.audit(), "crawlability.start_url_error")


def test_http_site_is_flagged():
    site = FakeSite("http://plain.test")
    site.add("/", page())
    assert findings(site.audit(), "security.no_https")


def test_metadata_length_rules(site):
    site.add("/", page("Short", description="Too short."))
    report = site.audit()
    assert findings(report, "metadata.title.length")[0]["evidence"]["length"] == 5
    assert findings(report, "metadata.description.length")


def test_every_rule_is_documented():
    for rule in all_rules():
        assert rule.title and rule.description and rule.recommendation, rule.id
        assert not rule.title.endswith("."), rule.id


def test_meta_refresh_is_treated_as_a_redirect(site):
    site.add("/", '<!DOCTYPE html><meta http-equiv="refresh" content="0;url=/en/">')
    site.add("/en/", page("English start page title", links=("/en/",)))
    report = site.audit()
    assert urls(report, "indexability.meta_refresh") == {f"{BASE}/"}
    # The stub is a redirect, so content rules ignore it; the target is the effective home page.
    assert not findings(report, "metadata.title.missing")
    assert not findings(report, "headings.h1.missing")
    assert report["summary"]["html_pages"] == 1
