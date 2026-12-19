from indexa.audit.context import sample
from indexa.audit.models import Issue
from indexa.audit.registry import rule
from indexa.data.ai_crawlers import SEARCH_CRAWLERS

RFC9309 = "https://www.rfc-editor.org/rfc/rfc9309"


@rule(
    id="crawlability.start_url_error",
    title="Start URL did not return a page",
    category="crawlability",
    severity="error",
    description="The URL being audited returned an error status or could not be loaded.",
    recommendation="Make sure the URL returns HTTP 200 with HTML content for anonymous visitors and crawlers.",
)
def _(ctx):
    home = ctx.home
    if home is None:
        return
    if home.error or home.status is None or not 200 <= home.status < 300:
        yield Issue(
            f"Start URL returned {home.status or 'no response'}" + (f" ({home.error})" if home.error else "") + ".",
            url=home.url,
            evidence={"status": home.status, "error": home.error},
        )


@rule(
    id="crawlability.robots_unreachable",
    title="robots.txt could not be fetched",
    category="crawlability",
    severity="error",
    description="robots.txt returned a server error, rate limit or network failure. RFC 9309 tells crawlers to "
    "treat an unreachable robots.txt as disallowing the whole site, and search engines may stop crawling it.",
    recommendation="Serve robots.txt with HTTP 200 (or 404 if you do not want one). Check server and CDN errors "
    "for /robots.txt.",
    references=(RFC9309,),
)
def _(ctx):
    robots = ctx.crawl.robots
    if robots and robots.outcome == "unreachable":
        reason = robots.error or f"HTTP {robots.status}"
        yield Issue(
            f"robots.txt is unreachable ({reason}). Following RFC 9309, the crawl did not go beyond the start "
            "URL unless robots.txt was ignored.",
            url=robots.url,
            evidence={"status": robots.status, "error": robots.error},
        )


@rule(
    id="crawlability.robots_missing",
    title="No robots.txt",
    category="crawlability",
    severity="notice",
    description="The site has no robots.txt. Crawlers treat this as permission to crawl everything, which is "
    "fine, but a robots.txt is also where crawlers look for your sitemap.",
    recommendation="Add a robots.txt that at least lists your sitemap with a 'Sitemap:' line.",
    references=(RFC9309,),
)
def _(ctx):
    robots = ctx.crawl.robots
    if robots and robots.outcome == "missing":
        yield Issue(f"robots.txt returned HTTP {robots.status}.", url=robots.url, evidence={"status": robots.status})


@rule(
    id="crawlability.robots_blocks_search",
    title="robots.txt blocks a search engine from the start URL",
    category="crawlability",
    severity="error",
    description="robots.txt disallows a major search engine crawler from the audited URL. Those search "
    "engines, and AI answers built on their indexes, cannot crawl the page.",
    recommendation="Remove or narrow the Disallow rule that matches this URL for the listed crawler.",
    references=(RFC9309,),
)
def _(ctx):
    for crawler in SEARCH_CRAWLERS:
        decision = ctx.robots_decision(crawler.token, ctx.crawl.start_url)
        if decision is not None and not decision.allowed:
            yield Issue(
                f"robots.txt disallows {crawler.token} ({crawler.note}) from {ctx.crawl.start_url}.",
                url=ctx.crawl.robots.url,
                evidence={
                    "agent": crawler.token,
                    "matched_rule": decision.rule.directive if decision.rule else None,
                    "line": decision.rule.line if decision.rule else None,
                    "group": decision.group_agent,
                },
            )


@rule(
    id="crawlability.robots_invalid_lines",
    title="robots.txt has lines crawlers cannot parse",
    category="crawlability",
    severity="notice",
    description="Some robots.txt lines are not 'field: value' pairs, or rules appear before any User-agent "
    "line. Crawlers ignore them, which may not be what you intended.",
    recommendation="Fix or remove the listed lines.",
    references=(RFC9309,),
)
def _(ctx):
    robots = ctx.crawl.robots
    if robots and robots.outcome == "ok" and robots.parsed.invalid_lines:
        yield Issue(
            f"{len(robots.parsed.invalid_lines)} line(s) in robots.txt could not be parsed.",
            url=robots.url,
            evidence={"lines": sample(robots.parsed.invalid_lines, 20)},
        )


@rule(
    id="crawlability.robots_too_large",
    title="robots.txt is larger than 500 KiB",
    category="crawlability",
    severity="warning",
    description="Google reads only the first 500 KiB of robots.txt; rules after that are ignored.",
    recommendation="Consolidate rules so the file stays well under 500 KiB.",
)
def _(ctx):
    robots = ctx.crawl.robots
    if robots and robots.truncated:
        yield Issue("robots.txt exceeds 500 KiB and was truncated.", url=robots.url)


@rule(
    id="crawlability.redirect_chain",
    title="Redirect chain",
    category="crawlability",
    severity="warning",
    description="The URL passes through more than one redirect before reaching content. Each hop adds latency "
    "and crawlers stop following after a limited number of hops.",
    recommendation="Redirect directly to the final URL and update links to point at it.",
)
def _(ctx):
    for record in ctx.crawl.pages.values():
        if len(record.redirects) >= 2 and not record.error:
            chain = [f"{hop.status} {hop.url}" for hop in record.redirects] + [str(record.redirect_target)]
            yield Issue(
                f"{len(record.redirects)} redirects before reaching {record.redirect_target}.",
                url=record.url,
                evidence={"chain": chain, "target": record.redirect_target},
            )


@rule(
    id="crawlability.redirect_loop",
    title="Redirect loop or too many redirects",
    category="crawlability",
    severity="error",
    description="The URL never resolves to content: its redirects loop or exceed the redirect limit.",
    recommendation="Fix the redirect rules so the URL reaches a page that returns HTTP 200.",
)
def _(ctx):
    for record in ctx.crawl.pages.values():
        if record.error_kind in ("redirect_loop", "too_many_redirects"):
            yield Issue(
                record.error or "redirect loop",
                url=record.url,
                evidence={"chain": [f"{h.status} {h.url}" for h in record.redirects]},
            )


@rule(
    id="crawlability.temporary_redirect",
    title="Internal URL uses a temporary redirect",
    category="crawlability",
    severity="notice",
    description="The URL redirects with 302 or 307, which signals a temporary move. Search engines may keep "
    "the old URL indexed.",
    recommendation="If the move is permanent, use a 301 or 308 redirect.",
)
def _(ctx):
    for record in ctx.crawl.pages.values():
        if record.redirects and record.redirects[0].status in (302, 307) and not record.error:
            yield Issue(
                f"{record.redirects[0].status} redirect to {record.redirect_target}.",
                url=record.url,
                evidence={"status": record.redirects[0].status, "target": record.redirect_target},
            )


@rule(
    id="crawlability.crawl_limit_reached",
    title="Crawl stopped at the page limit",
    category="crawlability",
    severity="notice",
    description="The crawl reached its page limit before visiting every discovered URL, so site-wide checks "
    "(duplicates, orphan pages, broken links) cover only the pages that were crawled.",
    recommendation="Re-run with a higher --max-pages to audit the whole site.",
)
def _(ctx):
    if ctx.crawl.truncated:
        yield Issue(
            f"Stopped after {ctx.crawl.limits.max_pages} pages.",
            url=ctx.crawl.start_url,
            evidence={"max_pages": ctx.crawl.limits.max_pages},
        )
