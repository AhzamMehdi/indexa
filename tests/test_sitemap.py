import gzip

from indexa.crawler.sitemap import parse_sitemap

URLSET = b"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://example.test/</loc><lastmod>2026-01-01</lastmod></url>
  <url><loc> https://example.test/about </loc></url>
</urlset>"""

INDEX = b"""<?xml version="1.0"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://example.test/a.xml</loc></sitemap>
  <sitemap><loc>https://example.test/b.xml.gz</loc></sitemap>
</sitemapindex>"""


def test_urlset():
    parsed = parse_sitemap(URLSET)
    assert parsed.kind == "urlset"
    assert parsed.locs == ["https://example.test/", "https://example.test/about"]


def test_index():
    parsed = parse_sitemap(INDEX)
    assert parsed.kind == "sitemapindex"
    assert parsed.locs == ["https://example.test/a.xml", "https://example.test/b.xml.gz"]


def test_gzip():
    assert parse_sitemap(gzip.compress(URLSET)).locs[0] == "https://example.test/"


def test_text_sitemap():
    parsed = parse_sitemap(b"https://example.test/\nhttps://example.test/x\n")
    assert parsed.kind == "text" and len(parsed.locs) == 2


def test_invalid_xml():
    parsed = parse_sitemap(b"<urlset><url><loc>https://example.test/</url>")
    assert parsed.kind == "invalid" and "could not be parsed" in parsed.error


def test_wrong_root_element():
    parsed = parse_sitemap(b"<html><body>Not found</body></html>")
    assert parsed.kind == "invalid" and "<html>" in parsed.error


def test_entity_expansion_is_refused():
    bomb = b"""<?xml version="1.0"?>
<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;">]>
<urlset><url><loc>&lol2;</loc></url></urlset>"""
    assert parse_sitemap(bomb).kind == "invalid"


def test_empty_body():
    assert parse_sitemap(b"  ").kind == "invalid"
