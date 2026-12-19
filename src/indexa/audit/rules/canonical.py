from urllib.parse import urlsplit

from indexa.audit.models import Issue
from indexa.audit.registry import rule
from indexa.crawler.urls import same_site

CANONICAL_DOCS = "https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls"


def _declared(page) -> list[str]:
    return list(dict.fromkeys(page.data.canonical_urls + page.header_canonicals))


@rule(
    id="canonical.missing",
    title="Page has no canonical URL",
    category="canonical",
    severity="notice",
    description="Without rel=canonical, search engines pick the canonical version themselves when the same "
    "content is reachable at several URLs (tracking parameters, trailing slashes, http/https).",
    recommendation="Add <link rel=\"canonical\" href=\"<absolute URL of this page>\"> to <head>.",
    references=(CANONICAL_DOCS,),
)
def _(ctx):
    for page in ctx.html_pages():
        if not page.noindex and not page.data.canonicals and not page.header_canonicals:
            yield Issue("No rel=canonical in HTML or HTTP headers.", url=page.url)


@rule(
    id="canonical.multiple",
    title="Page declares conflicting canonical URLs",
    category="canonical",
    severity="error",
    description="The page declares more than one different canonical URL (in HTML, the Link header, or both). "
    "Search engines may ignore all of them.",
    recommendation="Declare exactly one canonical URL.",
    references=(CANONICAL_DOCS,),
)
def _(ctx):
    for page in ctx.html_pages():
        declared = _declared(page)
        if len(declared) > 1:
            yield Issue(f"{len(declared)} different canonical URLs.", url=page.url, evidence={"canonicals": declared})


@rule(
    id="canonical.invalid",
    title="Canonical URL cannot be used",
    category="canonical",
    severity="error",
    description="A rel=canonical element is present but its href is empty or is not an http(s) URL.",
    recommendation="Set the canonical href to the absolute http(s) URL of the preferred page.",
    references=(CANONICAL_DOCS,),
)
def _(ctx):
    for page in ctx.html_pages():
        if page.data.canonicals and not page.data.canonical_urls:
            yield Issue("Canonical href is not a usable URL.", url=page.url, evidence={"href": page.data.canonicals[:3]})


@rule(
    id="canonical.target_error",
    title="Canonical URL points to a page that is not indexable",
    category="canonical",
    severity="error",
    description="The declared canonical returns an error, redirects, or is itself noindex. Search engines "
    "will likely ignore a canonical that does not resolve to an indexable page.",
    recommendation="Point the canonical at the final, indexable URL that returns HTTP 200.",
    references=(CANONICAL_DOCS,),
)
def _(ctx):
    for page in ctx.html_pages():
        target = ctx.canonical_target(page)
        if target is None or target == page.url:
            continue
        record = ctx.status_of(target)
        if record is None or record.blocked_by_robots:
            continue
        if record.is_redirect:
            problem = f"redirects to {record.redirect_target}"
        elif record.error or record.status is None or record.status >= 400:
            problem = f"returns {record.status or record.error}"
        elif record.noindex:
            problem = "is marked noindex"
        else:
            continue
        yield Issue(
            f"Canonical {target} {problem}.", url=page.url, evidence={"target": target, "target_status": record.status}
        )


@rule(
    id="canonical.non_self",
    title="Page names another URL as canonical",
    category="canonical",
    severity="notice",
    description="The page asks search engines to index a different URL instead. This is correct for "
    "duplicates (filters, tracking parameters, print versions); check that it is intended.",
    recommendation="Confirm the canonical target is the version you want indexed.",
    references=(CANONICAL_DOCS,),
)
def _(ctx):
    for page in ctx.html_pages():
        target = ctx.canonical_target(page)
        if target and target != page.url and same_site(target, ctx.crawl.root_host):
            yield Issue(f"Canonical is {target}.", url=page.url, evidence={"target": target})


@rule(
    id="canonical.cross_domain",
    title="Canonical URL is on another site",
    category="canonical",
    severity="warning",
    description="The page names a URL on a different host as canonical, which asks search engines to credit "
    "that site instead. This is sometimes intended (syndicated content) and often a template mistake.",
    recommendation="Confirm the cross-domain canonical is intended; otherwise point it at this site.",
    references=(CANONICAL_DOCS,),
)
def _(ctx):
    for page in ctx.html_pages():
        target = ctx.canonical_target(page)
        if target and not same_site(target, ctx.crawl.root_host):
            yield Issue(f"Canonical is on another site: {target}.", url=page.url, evidence={"target": target})


@rule(
    id="canonical.insecure",
    title="HTTPS page has an HTTP canonical",
    category="canonical",
    severity="warning",
    description="An HTTPS page names the insecure http:// version as its canonical URL.",
    recommendation="Use the https:// URL as the canonical.",
)
def _(ctx):
    for page in ctx.html_pages():
        target = ctx.canonical_target(page)
        if target and page.url.startswith("https://") and urlsplit(target).scheme == "http":
            yield Issue(f"Canonical uses http: {target}.", url=page.url, evidence={"target": target})
