from collections import defaultdict

from indexa.audit.context import sample
from indexa.audit.models import Issue
from indexa.audit.registry import rule

TITLE_LINKS = "https://developers.google.com/search/docs/appearance/title-link"
SNIPPETS = "https://developers.google.com/search/docs/appearance/snippet"

TITLE_MIN, TITLE_MAX = 15, 60
DESCRIPTION_MIN, DESCRIPTION_MAX = 50, 160


def _key(text: str) -> str:
    return " ".join(text.lower().split())


def _duplicates(pages, value_of):
    groups = defaultdict(list)
    for page in pages:
        value = value_of(page)
        if value:
            groups[_key(value)].append(page)
    for group in groups.values():
        if len(group) > 1:
            for page in group:
                others = [p.url for p in group if p is not page]
                yield page, others, len(group)


@rule(
    id="metadata.title.missing",
    title="Page has no title",
    category="metadata",
    severity="error",
    description="The page has no <title>, or an empty one. Search engines and AI systems use the title as a "
    "primary description of the page.",
    recommendation="Add a unique, descriptive <title> inside <head>.",
    references=(TITLE_LINKS,),
)
def _(ctx):
    for page in ctx.html_pages():
        if not any(page.data.titles):
            yield Issue("No non-empty <title> element.", url=page.url)


@rule(
    id="metadata.title.multiple",
    title="Page has more than one title",
    category="metadata",
    severity="warning",
    description="Multiple <title> elements make it ambiguous which one applies.",
    recommendation="Keep a single <title> element in <head>.",
)
def _(ctx):
    for page in ctx.html_pages():
        if len(page.data.titles) > 1:
            yield Issue(
                f"{len(page.data.titles)} <title> elements.", url=page.url, evidence={"titles": page.data.titles[:5]}
            )


@rule(
    id="metadata.title.duplicate",
    title="Title is shared with other pages",
    category="metadata",
    severity="warning",
    description="Several indexable pages use the same title, which makes it harder for search engines and "
    "users to tell them apart.",
    recommendation="Give each page a title that describes its specific content.",
    references=(TITLE_LINKS,),
)
def _(ctx):
    for page, others, size in _duplicates(ctx.indexable_pages(), lambda p: p.data.titles[0] if p.data.titles else ""):
        yield Issue(
            f"Title is shared by {size} pages.",
            url=page.url,
            evidence={"title": page.data.titles[0], "also_on": sample(others, 5), "group_size": size},
        )


@rule(
    id="metadata.title.length",
    title="Title is very short or long",
    category="metadata",
    severity="notice",
    description=f"Titles shorter than {TITLE_MIN} characters are often too vague; titles longer than "
    f"{TITLE_MAX} characters are often truncated in search results (truncation depends on pixel width, so "
    "this is a guide rather than a rule).",
    recommendation="Aim for a concise title that names the page's topic and your brand.",
    references=(TITLE_LINKS,),
)
def _(ctx):
    for page in ctx.html_pages():
        if not page.data.titles or not page.data.titles[0]:
            continue
        length = len(page.data.titles[0])
        if length < TITLE_MIN or length > TITLE_MAX:
            yield Issue(
                f"Title is {length} characters.",
                url=page.url,
                evidence={"title": page.data.titles[0], "length": length, "range": [TITLE_MIN, TITLE_MAX]},
            )


@rule(
    id="metadata.description.missing",
    title="Page has no meta description",
    category="metadata",
    severity="warning",
    description="Without a meta description, search engines generate a snippet from page text, which may not "
    "summarise the page well.",
    recommendation="Add a <meta name=\"description\"> that summarises the page in one or two sentences.",
    references=(SNIPPETS,),
)
def _(ctx):
    for page in ctx.html_pages():
        if not any(page.data.meta_descriptions):
            yield Issue("No non-empty meta description.", url=page.url)


@rule(
    id="metadata.description.multiple",
    title="Page has more than one meta description",
    category="metadata",
    severity="notice",
    description="Multiple description tags make it ambiguous which one applies.",
    recommendation="Keep a single meta description.",
)
def _(ctx):
    for page in ctx.html_pages():
        if len(page.data.meta_descriptions) > 1:
            yield Issue(f"{len(page.data.meta_descriptions)} meta descriptions.", url=page.url)


@rule(
    id="metadata.description.duplicate",
    title="Meta description is shared with other pages",
    category="metadata",
    severity="notice",
    description="Several indexable pages use the same meta description.",
    recommendation="Write a description specific to each page.",
    references=(SNIPPETS,),
)
def _(ctx):
    pages = ctx.indexable_pages()
    for page, others, size in _duplicates(
        pages, lambda p: p.data.meta_descriptions[0] if p.data.meta_descriptions else ""
    ):
        yield Issue(
            f"Description is shared by {size} pages.",
            url=page.url,
            evidence={"also_on": sample(others, 5), "group_size": size},
        )


@rule(
    id="metadata.description.length",
    title="Meta description is very short or long",
    category="metadata",
    severity="notice",
    description=f"Descriptions under {DESCRIPTION_MIN} characters rarely summarise a page; those over "
    f"{DESCRIPTION_MAX} are often truncated in search results.",
    recommendation="Summarise the page in roughly one to two sentences.",
    references=(SNIPPETS,),
)
def _(ctx):
    for page in ctx.html_pages():
        if not page.data.meta_descriptions or not page.data.meta_descriptions[0]:
            continue
        length = len(page.data.meta_descriptions[0])
        if length < DESCRIPTION_MIN or length > DESCRIPTION_MAX:
            yield Issue(
                f"Meta description is {length} characters.",
                url=page.url,
                evidence={"length": length, "range": [DESCRIPTION_MIN, DESCRIPTION_MAX]},
            )


@rule(
    id="metadata.viewport.missing",
    title="Page has no viewport meta tag",
    category="metadata",
    severity="warning",
    description="Without <meta name=\"viewport\">, mobile browsers render the page at desktop width. Google "
    "indexes the mobile version of pages.",
    recommendation="Add <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">.",
)
def _(ctx):
    for page in ctx.html_pages():
        if not page.data.has_viewport:
            yield Issue("No viewport meta tag.", url=page.url)


@rule(
    id="metadata.lang.missing",
    title="Page does not declare its language",
    category="metadata",
    severity="notice",
    description="The <html> element has no lang attribute. Declaring the language helps search engines, AI "
    "systems and screen readers, and matters most on sites that publish in more than one language.",
    recommendation="Add a lang attribute, for example <html lang=\"en\"> or <html lang=\"hi\">.",
)
def _(ctx):
    for page in ctx.html_pages():
        if not page.data.lang:
            yield Issue("No lang attribute on <html>.", url=page.url)


@rule(
    id="metadata.open_graph.missing",
    title="Open Graph tags are incomplete",
    category="metadata",
    severity="notice",
    description="og:title, og:description and og:image control how the page looks when shared in social apps "
    "and messaging, and some AI tools read them as a page summary.",
    recommendation="Add the missing Open Graph meta tags.",
    references=("https://ogp.me/",),
)
def _(ctx):
    for page in ctx.indexable_pages():
        missing = [tag for tag in ("og:title", "og:description", "og:image") if tag not in page.data.open_graph]
        if missing:
            yield Issue(f"Missing {', '.join(missing)}.", url=page.url, evidence={"missing": missing})
