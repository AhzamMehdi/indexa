from indexa.audit.models import Issue
from indexa.audit.registry import rule


@rule(
    id="headings.h1.missing",
    title="Page has no H1",
    category="headings",
    severity="warning",
    description="The page has no non-empty <h1>. The main heading tells readers, search engines and AI "
    "systems what the page is about.",
    recommendation="Add one <h1> that states the page's main topic.",
)
def _(ctx):
    for page in ctx.html_pages():
        if not any(page.data.h1s):
            yield Issue("No non-empty <h1>.", url=page.url)


@rule(
    id="headings.h1.multiple",
    title="Page has several H1 headings",
    category="headings",
    severity="notice",
    description="Several <h1> elements are valid HTML, but a single main heading gives a clearer outline of "
    "the page.",
    recommendation="Use one <h1> for the page topic and <h2>-<h6> for sections.",
)
def _(ctx):
    for page in ctx.html_pages():
        h1s = [h for h in page.data.h1s if h]
        if len(h1s) > 1:
            yield Issue(f"{len(h1s)} <h1> elements.", url=page.url, evidence={"h1": h1s[:5]})


@rule(
    id="headings.skipped_level",
    title="Heading levels are skipped",
    category="headings",
    severity="notice",
    description="The outline jumps more than one level (for example <h2> straight to <h4>), which makes the "
    "page structure harder to follow for assistive technology and parsers.",
    recommendation="Nest headings one level at a time.",
)
def _(ctx):
    for page in ctx.html_pages():
        previous = None
        for heading in page.data.headings:
            if previous is not None and heading.level > previous.level + 1:
                yield Issue(
                    f"<h{previous.level}> is followed by <h{heading.level}>.",
                    url=page.url,
                    evidence={"from": f"h{previous.level}", "to": f"h{heading.level}", "heading": heading.text[:120]},
                )
                break
            previous = heading


@rule(
    id="headings.empty",
    title="Page has empty headings",
    category="headings",
    severity="notice",
    description="Heading elements with no text add noise to the page outline.",
    recommendation="Remove empty headings or give them text (images inside headings need alt text).",
)
def _(ctx):
    for page in ctx.html_pages():
        empty = [h for h in page.data.headings if not h.text]
        if empty:
            yield Issue(
                f"{len(empty)} empty heading(s).",
                url=page.url,
                evidence={"levels": sorted({f"h{h.level}" for h in empty})},
            )
