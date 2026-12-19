from indexa.audit.context import sample
from indexa.audit.models import Issue
from indexa.audit.registry import rule


@rule(
    id="content.images_missing_alt",
    title="Images have no alt attribute",
    category="content",
    severity="notice",
    description="Images without an alt attribute give screen readers, search engines and AI systems nothing "
    "to go on. (alt=\"\" is correct for decorative images and is not flagged.)",
    recommendation="Add alt text that describes what each meaningful image shows.",
    references=("https://developers.google.com/search/docs/appearance/google-images",),
)
def _(ctx):
    for page in ctx.html_pages():
        missing = page.data.images_missing_alt
        if missing:
            yield Issue(
                f"{len(missing)} of {page.data.images_total} image(s) have no alt attribute.",
                url=page.url,
                evidence={"count": len(missing), "total": page.data.images_total, "examples": sample(missing, 5)},
            )
