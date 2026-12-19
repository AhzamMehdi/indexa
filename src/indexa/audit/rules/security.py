from indexa.audit.models import Issue
from indexa.audit.registry import rule


@rule(
    id="security.no_https",
    title="Site is served over HTTP",
    category="security",
    severity="warning",
    description="The audited URL ends on http:// rather than https://. Browsers mark HTTP pages as not secure, "
    "and HTTPS is a confirmed (if light) Google ranking signal.",
    recommendation="Serve the site over HTTPS and redirect every http:// URL to its https:// equivalent with a "
    "301.",
    references=("https://developers.google.com/search/docs/crawling-indexing/http-https",),
)
def _(ctx):
    home = ctx.home
    if home is not None and home.url.startswith("http://") and home.status and home.status < 400:
        yield Issue("The start URL is served without HTTPS.", url=home.url)
