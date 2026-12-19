from indexa.crawler.page import parse_html, robots_directives

URL = "https://example.test/blog/post"
HOST = "example.test"

HTML = """<!doctype html><html lang="hi"><head>
<title>  Post   title </title>
<base href="https://example.test/blog/">
<meta name="description" content="Desc">
<meta name="robots" content="noindex, follow">
<meta property="og:title" content="OG">
<link rel="canonical" href="post">
<link rel="alternate" hreflang="en" href="https://example.test/en/post">
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"Organization","name":"X"},{"@type":["Article","NewsArticle"],"headline":"H"}]}</script>
<script type="application/ld+json">{"@type": "Product",}</script>
<script>var hidden = "these words must not count";</script>
</head><body>
<svg><title>icon</title></svg>
<h1>Heading <span>one</span></h1><h3>Skipped</h3><h2></h2>
<p>नमस्ते one two three</p>
<a href="other">Relative</a>
<a href="/about" rel="nofollow">About</a>
<a href="https://www.example.test/x">www variant</a>
<a href="https://elsewhere.test/">External</a>
<a href="mailto:a@b.c">Mail</a>
<a href="#top">Top</a>
<a href="other">Duplicate</a>
<img src="a.png"><img src="b.png" alt=""><img src="c.png" alt="C">
<div id="root"></div>
<noscript>Please enable JavaScript</noscript>
</body></html>"""


def test_extracts_head_metadata():
    data = parse_html(HTML.encode(), URL, HOST)
    assert data.titles == ["Post title"]  # the <svg><title> is not a page title
    assert data.meta_descriptions == ["Desc"]
    assert data.noindex and not data.nofollow
    assert data.lang == "hi"
    assert data.canonical_urls == ["https://example.test/blog/post"]
    assert data.hreflang == [("en", "https://example.test/en/post")]
    assert data.open_graph == {"og:title": "OG"}


def test_headings_in_document_order():
    data = parse_html(HTML.encode(), URL, HOST)
    assert [(h.level, h.text) for h in data.headings] == [(1, "Heading one"), (3, "Skipped"), (2, "")]


def test_links_are_resolved_against_base_and_classified():
    data = parse_html(HTML.encode(), URL, HOST)
    by_url = {link.url: link for link in data.links}
    assert set(by_url) == {
        "https://example.test/blog/other",
        "https://example.test/about",
        "https://www.example.test/x",
        "https://elsewhere.test/",
    }
    assert by_url["https://example.test/about"].nofollow
    assert by_url["https://www.example.test/x"].internal
    assert not by_url["https://elsewhere.test/"].internal


def test_images_without_alt_attribute():
    data = parse_html(HTML.encode(), URL, HOST)
    assert data.images_total == 3
    assert data.images_missing_alt == ["a.png"]  # alt="" is valid for decorative images


def test_jsonld_parsed_with_graph_types_and_errors():
    data = parse_html(HTML.encode(), URL, HOST)
    assert len(data.jsonld) == 2
    assert data.jsonld[0].types == ["Article", "NewsArticle", "Organization"]
    assert data.jsonld[1].error is not None
    assert data.schema_types == ["Article", "NewsArticle", "Organization"]


def test_word_count_ignores_scripts_and_counts_unicode():
    data = parse_html(HTML.encode(), URL, HOST)
    words = "Heading one Skipped नमस्ते one two three Relative About www variant External Mail Top Duplicate"
    assert data.word_count == len(words.split())


def test_app_shell_signals():
    data = parse_html(HTML.encode(), URL, HOST)
    assert "empty #root element" in data.app_shell_signals
    assert any("JavaScript" in s for s in data.app_shell_signals)


def test_charset_from_header_is_used():
    body = "<html><head><title>Café</title></head></html>".encode("cp1252")
    assert parse_html(body, URL, HOST, charset="windows-1252").titles == ["Café"]


def test_robots_directives():
    assert robots_directives("NOINDEX, NoFollow") == ["noindex", "nofollow"]
    assert robots_directives("googlebot: noindex") == ["noindex"]
    assert robots_directives("otherbot: noindex") == []
    assert robots_directives("max-snippet:50, noarchive") == ["max-snippet:50", "noarchive"]


def test_meta_refresh_target():
    def refresh(content):
        body = f'<html><head><meta http-equiv="refresh" content="{content}"></head></html>'
        return parse_html(body.encode(), "https://example.test/", HOST).meta_refresh_url

    assert refresh("0;url=/en/start/") == "https://example.test/en/start/"
    assert refresh("5; URL='https://example.test/next'") == "https://example.test/next"
    assert refresh("300") is None  # a timed self-reload, not a redirect
    assert refresh("0; url=https://example.test/") is None  # refreshes itself
