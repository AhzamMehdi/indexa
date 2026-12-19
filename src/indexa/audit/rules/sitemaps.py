from indexa.audit.context import sample
from indexa.audit.models import Issue
from indexa.audit.registry import rule

PROTOCOL = "https://www.sitemaps.org/protocol.html"


def _usable(doc) -> bool:
    return doc.status is not None and 200 <= doc.status < 300 and doc.kind != "invalid"


@rule(
    id="sitemaps.missing",
    title="No sitemap found",
    category="sitemaps",
    severity="warning",
    description="No sitemap was listed in robots.txt or found at /sitemap.xml. Sitemaps help crawlers find "
    "every page, especially new pages and pages with few internal links.",
    recommendation="Publish an XML sitemap of your canonical URLs and list it in robots.txt with a "
    "'Sitemap:' line.",
    references=(PROTOCOL,),
)
def _(ctx):
    if not ctx.crawl.limits.use_sitemaps:
        return
    if not any(_usable(doc) for doc in ctx.crawl.sitemaps):
        yield Issue(
            "No readable sitemap was found.",
            url=ctx.root_url,
            evidence={"tried": [doc.url for doc in ctx.crawl.sitemaps]},
        )


@rule(
    id="sitemaps.not_in_robots",
    title="Sitemap is not listed in robots.txt",
    category="sitemaps",
    severity="notice",
    description="A sitemap exists at /sitemap.xml but robots.txt does not reference it, so crawlers that rely "
    "on robots.txt for discovery may miss it.",
    recommendation="Add 'Sitemap: <absolute sitemap URL>' to robots.txt.",
    references=(PROTOCOL,),
)
def _(ctx):
    robots = ctx.crawl.robots
    listed = robots is not None and robots.outcome == "ok" and robots.parsed.sitemaps
    for doc in ctx.crawl.sitemaps:
        if doc.source == "default" and _usable(doc) and not listed:
            yield Issue("Sitemap found at the default location only.", url=doc.url, evidence={"sitemap": doc.url})


@rule(
    id="sitemaps.fetch_error",
    title="Sitemap could not be fetched",
    category="sitemaps",
    severity="error",
    description="A sitemap referenced by robots.txt or a sitemap index did not return HTTP 200.",
    recommendation="Fix the sitemap URL or remove the stale reference.",
    references=(PROTOCOL,),
)
def _(ctx):
    for doc in ctx.crawl.sitemaps:
        if doc.source == "default":
            continue
        if doc.status is None or not 200 <= doc.status < 300:
            yield Issue(
                f"Sitemap returned {doc.status or 'no response'}" + (f": {doc.error}" if doc.error else "") + ".",
                url=doc.url,
                evidence={"sitemap": doc.url, "status": doc.status, "source": doc.source},
            )


@rule(
    id="sitemaps.parse_error",
    title="Sitemap is not valid",
    category="sitemaps",
    severity="error",
    description="The sitemap was downloaded but is not a valid XML sitemap, sitemap index or text sitemap, or "
    "exceeds the protocol's size limit.",
    recommendation="Validate the sitemap against the sitemaps.org protocol and fix the reported error.",
    references=(PROTOCOL,),
)
def _(ctx):
    for doc in ctx.crawl.sitemaps:
        if doc.status is not None and 200 <= doc.status < 300 and doc.error:
            yield Issue(doc.error, url=doc.url, evidence={"sitemap": doc.url, "kind": doc.kind})


@rule(
    id="sitemaps.foreign_urls",
    title="Sitemap lists URLs on another host",
    category="sitemaps",
    severity="warning",
    description="A sitemap may only list URLs on its own host unless ownership of both hosts is verified "
    "with the search engine. These URLs are typically ignored.",
    recommendation="Move these URLs to a sitemap on their own host.",
    references=(PROTOCOL,),
)
def _(ctx):
    for doc in ctx.crawl.sitemaps:
        if doc.foreign_urls:
            yield Issue(
                f"Sitemap lists URLs on other hosts, e.g. {doc.foreign_urls[0]}.",
                url=doc.url,
                evidence={"sitemap": doc.url, "examples": sample(doc.foreign_urls)},
            )


def _sitemap_pages(ctx):
    for record in ctx.crawl.pages.values():
        if record.in_sitemap:
            yield record


@rule(
    id="sitemaps.url_error",
    title="Sitemap lists a URL that returns an error",
    category="sitemaps",
    severity="error",
    description="A sitemap should list only live, indexable pages. This URL returned an error or could not "
    "be fetched.",
    recommendation="Remove the URL from the sitemap or restore the page.",
)
def _(ctx):
    for record in _sitemap_pages(ctx):
        if record.blocked_by_robots or record.is_redirect:
            continue
        if record.error or record.status is None or record.status >= 400:
            yield Issue(
                f"Listed in the sitemap but returned {record.status or record.error}.",
                url=record.url,
                evidence={"status": record.status, "error": record.error},
            )


@rule(
    id="sitemaps.url_redirect",
    title="Sitemap lists a redirecting URL",
    category="sitemaps",
    severity="warning",
    description="Sitemaps should list final URLs. A redirecting URL wastes crawl requests and sends a mixed "
    "signal about which URL is canonical.",
    recommendation="Replace the URL in the sitemap with its redirect target.",
)
def _(ctx):
    for record in _sitemap_pages(ctx):
        if record.is_redirect:
            yield Issue(
                f"Redirects ({record.status}) to {record.redirect_target}.",
                url=record.url,
                evidence={"status": record.status, "target": record.redirect_target},
            )


@rule(
    id="sitemaps.url_noindex",
    title="Sitemap lists a noindex page",
    category="sitemaps",
    severity="warning",
    description="Listing a page in the sitemap asks search engines to index it, while noindex tells them not "
    "to. The signals conflict.",
    recommendation="Either remove noindex from the page or remove the page from the sitemap.",
)
def _(ctx):
    for record in _sitemap_pages(ctx):
        if record.is_html_ok and record.noindex:
            yield Issue("Listed in the sitemap but marked noindex.", url=record.url)


@rule(
    id="sitemaps.url_non_canonical",
    title="Sitemap lists a non-canonical URL",
    category="sitemaps",
    severity="warning",
    description="The page declares a different URL as canonical. Sitemaps should list canonical URLs only.",
    recommendation="List the canonical URL in the sitemap instead.",
)
def _(ctx):
    for record in _sitemap_pages(ctx):
        if record.is_html_ok and not ctx.is_canonical_self(record):
            target = ctx.canonical_target(record)
            yield Issue(f"Canonical URL is {target}.", url=record.url, evidence={"target": target})


@rule(
    id="sitemaps.url_blocked",
    title="Sitemap lists a URL blocked by robots.txt",
    category="sitemaps",
    severity="warning",
    description="robots.txt blocks Googlebot from a URL that the sitemap asks it to crawl.",
    recommendation="Remove the URL from the sitemap or allow it in robots.txt.",
)
def _(ctx):
    for url in ctx.crawl.sitemap_urls:
        decision = ctx.robots_decision("googlebot", url)
        if decision is not None and not decision.allowed:
            yield Issue(
                "Listed in the sitemap but disallowed for Googlebot.",
                url=url,
                evidence={"matched_rule": decision.rule.directive if decision.rule else None},
            )
