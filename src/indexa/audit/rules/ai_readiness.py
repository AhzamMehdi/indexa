import re

from indexa.audit.models import Issue, Severity
from indexa.audit.registry import rule
from indexa.data.ai_crawlers import AI_CRAWLERS

LLMS_TXT = "https://llmstxt.org/"
JS_TEXT_THRESHOLD = 50
HEAVY_SCRIPT_COUNT = 5
_MD_LINK = re.compile(r"\[[^\]]+\]\([^)]+\)")


@rule(
    id="ai-readiness.crawlers_blocked",
    title="robots.txt blocks an AI crawler",
    category="ai-readiness",
    severity="notice",
    description="robots.txt disallows an AI crawler from the start URL. Blocking search and user-request "
    "crawlers (warning) stops those assistants from reading or citing your pages; blocking training crawlers "
    "(notice) only affects model training. Either can be a deliberate choice.",
    recommendation="If you want to appear in AI answers, allow the search and user-request crawlers for "
    "your public pages. Keep or remove training blocks according to your content policy.",
)
def _(ctx):
    for crawler in AI_CRAWLERS:
        decision = ctx.robots_decision(crawler.token, ctx.crawl.start_url)
        if decision is None or decision.allowed:
            continue
        yield Issue(
            f"{crawler.token} ({crawler.operator}, {crawler.purpose}) is disallowed.",
            url=ctx.crawl.robots.url,
            evidence={
                "agent": crawler.token,
                "operator": crawler.operator,
                "purpose": crawler.purpose,
                "matched_rule": decision.rule.directive if decision.rule else None,
                "group": decision.group_agent,
            },
            severity=Severity.NOTICE if crawler.purpose == "training" else Severity.WARNING,
        )


@rule(
    id="ai-readiness.llms_txt.missing",
    title="No llms.txt",
    category="ai-readiness",
    severity="notice",
    description="llms.txt is a proposed convention (not a standard) for a Markdown file that points language "
    "models at a site's most useful content. Support by AI providers is not established, so treat it as a "
    "low-cost experiment rather than a requirement.",
    recommendation="Optionally publish /llms.txt: an H1 with the site name, a one-line summary in a "
    "blockquote, and H2 sections listing your key pages as Markdown links.",
    references=(LLMS_TXT,),
)
def _(ctx):
    resource = ctx.crawl.llms_txt
    if resource is not None and not resource.found:
        yield Issue(
            f"/llms.txt returned {resource.status or resource.error}.",
            url=resource.url,
            evidence={"status": resource.status},
        )


def llms_txt_problems(text: str, content_type: str = "") -> list[str]:
    """Structural problems with an llms.txt file, per the llmstxt.org proposal."""
    if content_type in ("text/html", "application/xhtml+xml") or text.lstrip().startswith("<"):
        return ["served as HTML"]
    problems = []
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or not lines[0].startswith("# "):
        problems.append("does not start with an H1 ('# Name')")
    if not _MD_LINK.search(text):
        problems.append("contains no Markdown links")
    return problems


@rule(
    id="ai-readiness.llms_txt.invalid",
    title="llms.txt does not follow the proposed format",
    category="ai-readiness",
    severity="warning",
    description="/llms.txt exists but is HTML (often a catch-all page served for unknown URLs) or lacks the "
    "structure the proposal describes: a leading H1 and Markdown links.",
    recommendation="Serve llms.txt as text/plain or text/markdown, starting with '# Site name' and listing key "
    "pages as Markdown links.",
    references=(LLMS_TXT,),
)
def _(ctx):
    resource = ctx.crawl.llms_txt
    if resource is None or not resource.found:
        return
    problems = llms_txt_problems(resource.text, resource.content_type)
    if problems:
        yield Issue(
            f"llms.txt {'; '.join(problems)}.",
            url=resource.url,
            evidence={"problems": problems, "content_type": resource.content_type},
        )


@rule(
    id="ai-readiness.js_dependent",
    title="Page has little text without JavaScript",
    category="ai-readiness",
    severity="notice",
    description=f"The HTML served to crawlers has fewer than {JS_TEXT_THRESHOLD} words of visible text and "
    f"looks like a client-side app shell (an empty framework mount point, a noscript 'enable JavaScript' "
    f"message, or {HEAVY_SCRIPT_COUNT}+ scripts). Many AI crawlers do not run JavaScript, so they may see "
    "little or none of the content. Raised to a warning on the home page.",
    recommendation="Render the main content on the server (server-side rendering or static generation) so it "
    "is present in the initial HTML.",
)
def _(ctx):
    home = ctx.home
    for page in ctx.html_pages():
        data = page.data
        if data.word_count >= JS_TEXT_THRESHOLD:
            continue
        signals = list(data.app_shell_signals)
        if data.script_count >= HEAVY_SCRIPT_COUNT:
            signals.append(f"{data.script_count} scripts")
        if not signals:
            continue
        is_home = home is not None and page.url == home.url
        yield Issue(
            f"{data.word_count} words of server-rendered text; {'; '.join(signals)}.",
            url=page.url,
            evidence={"word_count": data.word_count, "scripts": data.script_count, "signals": signals},
            severity=Severity.WARNING if is_home else None,
        )
