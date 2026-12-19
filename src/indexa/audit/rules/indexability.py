from indexa.audit.models import Issue, Severity
from indexa.audit.registry import rule


@rule(
    id="indexability.noindex",
    title="Page is excluded from search with noindex",
    category="indexability",
    severity="notice",
    description="A robots meta tag or X-Robots-Tag header tells search engines not to index the page. This is "
    "correct for private or utility pages, and a serious problem when applied by mistake. Raised to an error "
    "on the start URL.",
    recommendation="Confirm the page should be excluded. If not, remove 'noindex' from the robots meta tag "
    "and the X-Robots-Tag header.",
    references=("https://developers.google.com/search/docs/crawling-indexing/block-indexing",),
)
def _(ctx):
    home = ctx.home
    for page in ctx.html_pages():
        if not page.noindex:
            continue
        sources = []
        if page.data and page.data.noindex:
            sources.append("meta")
        if "noindex" in page.x_robots or "none" in page.x_robots:
            sources.append("x-robots-tag")
        is_home = home is not None and page.url == home.url
        yield Issue(
            "The start URL is marked noindex." if is_home else "Page is marked noindex.",
            url=page.url,
            evidence={"source": sources},
            severity=Severity.ERROR if is_home else None,
        )


@rule(
    id="indexability.nofollow_page",
    title="Page tells crawlers not to follow its links",
    category="indexability",
    severity="notice",
    description="A page-level nofollow directive asks search engines to ignore every link on the page, which "
    "can stop them discovering the pages it links to.",
    recommendation="Remove 'nofollow' from the robots meta tag unless you deliberately want this.",
)
def _(ctx):
    for page in ctx.html_pages():
        if page.data.nofollow or "nofollow" in page.x_robots:
            yield Issue("Page-level nofollow directive.", url=page.url)


@rule(
    id="indexability.meta_refresh",
    title="Page redirects with a meta refresh",
    category="indexability",
    severity="notice",
    description="A <meta http-equiv='refresh'> redirect is slower and less reliably understood than an HTTP "
    "redirect.",
    recommendation="Replace the meta refresh with a server-side 301 or 308 redirect.",
)
def _(ctx):
    for page in ctx.crawl.pages.values():
        if page.is_html_ok and page.data.meta_refresh_url:
            yield Issue(
                f"Page redirects to {page.data.meta_refresh_url} with a meta refresh.",
                url=page.url,
                evidence={"target": page.data.meta_refresh_url, "content": page.data.meta_refresh[:200]},
            )
