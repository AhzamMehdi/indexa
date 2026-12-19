from indexa.audit.context import sample
from indexa.audit.models import Issue
from indexa.audit.registry import rule


@rule(
    id="links.broken_internal",
    title="Internal link is broken",
    category="links",
    severity="error",
    description="Pages on the site link to a URL that returns an error or cannot be loaded.",
    recommendation="Update or remove the links, or restore the missing page (with a redirect if it moved).",
)
def _(ctx):
    for url, sources in ctx.crawl.inlinks.items():
        record = ctx.status_of(url)
        if record is None or record.blocked_by_robots or record.is_redirect:
            continue
        if record.error or record.status is None or record.status >= 400:
            status = record.status if record.status is not None else record.error_kind
            yield Issue(
                f"Returns {status}; linked from {len(sources)} page(s).",
                url=url,
                evidence={"status": record.status, "error": record.error, "linked_from": sample(sources)},
            )


@rule(
    id="links.internal_redirect",
    title="Internal links point to a redirect",
    category="links",
    severity="notice",
    description="Internal links go to a URL that redirects. Linking to the final URL saves a request for "
    "visitors and crawlers.",
    recommendation="Update the links to point directly at the redirect target.",
)
def _(ctx):
    for url, sources in ctx.crawl.inlinks.items():
        record = ctx.status_of(url)
        if record is not None and record.is_redirect and not record.error:
            yield Issue(
                f"Redirects to {record.redirect_target}; linked from {len(sources)} page(s).",
                url=url,
                evidence={"target": record.redirect_target, "linked_from": sample(sources)},
            )


@rule(
    id="links.orphan",
    title="Page is in the sitemap but not linked internally",
    category="links",
    severity="notice",
    description="No crawled page links to this URL; it was only found through the sitemap. Pages without "
    "internal links are harder for crawlers to find and are usually seen as less important.",
    recommendation="Link to the page from relevant pages or navigation.",
)
def _(ctx):
    if ctx.crawl.truncated:
        return  # an incomplete crawl cannot prove a page has no links
    home = ctx.home
    for page in ctx.html_pages():
        if page.in_sitemap and not ctx.inlinks(page.url) and (home is None or page.url != home.url):
            yield Issue("Only reachable through the sitemap.", url=page.url)


@rule(
    id="links.nofollow_internal",
    title="Page uses nofollow on internal links",
    category="links",
    severity="notice",
    description="rel=\"nofollow\" on links to your own pages asks search engines not to follow them, which "
    "can hide those pages from crawlers.",
    recommendation="Remove rel=\"nofollow\" from internal links.",
)
def _(ctx):
    for page in ctx.html_pages():
        links = [link.url for link in page.data.links if link.internal and link.nofollow]
        if links:
            yield Issue(f"{len(links)} internal nofollow link(s).", url=page.url, evidence={"links": sample(links)})


@rule(
    id="links.no_internal_outlinks",
    title="Page has no internal links",
    category="links",
    severity="notice",
    description="The page links to no other page on the site, so it is a dead end for visitors and crawlers.",
    recommendation="Link to related pages, or at least include site navigation.",
)
def _(ctx):
    for page in ctx.html_pages():
        if not any(link.internal for link in page.data.links):
            yield Issue("No links to other pages on this site.", url=page.url)


@rule(
    id="links.insecure_internal",
    title="Page links to the HTTP version of the site",
    category="links",
    severity="notice",
    description="An HTTPS page links to http:// URLs on the same site, which forces a redirect or serves an "
    "insecure page.",
    recommendation="Change internal links to https://.",
)
def _(ctx):
    for page in ctx.html_pages():
        if not page.url.startswith("https://"):
            continue
        links = [link.url for link in page.data.links if link.internal and link.url.startswith("http://")]
        if links:
            yield Issue(f"{len(links)} internal http:// link(s).", url=page.url, evidence={"links": sample(links)})
