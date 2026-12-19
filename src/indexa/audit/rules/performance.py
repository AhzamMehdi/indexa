from indexa.audit.models import Issue
from indexa.audit.registry import rule
from indexa.integrations.pagespeed import CORE_WEB_VITALS

CWV = "https://web.dev/articles/vitals"
LAB_SCORE_THRESHOLD = 50
LABELS = {"lcp": "Largest Contentful Paint", "inp": "Interaction to Next Paint", "cls": "Cumulative Layout Shift"}


def _format(metric: dict) -> str:
    if metric["unit"] == "score":
        return f"{metric['p75']:.2f}"
    if metric["p75"] >= 1000:
        return f"{metric['p75'] / 1000:.2f} s"
    return f"{metric['p75']:.0f} ms"


def _field_issues(ctx, category: str):
    for result in ctx.pagespeed or []:
        field = result.get("field")
        if not field:
            continue
        for name in CORE_WEB_VITALS:
            metric = field["metrics"].get(name)
            if metric and metric["category"] == category:
                yield Issue(
                    f"{LABELS[name]} p75 is {_format(metric)} for real {result['strategy']} users "
                    f"({field['source']}-level data).",
                    url=result["url"],
                    evidence={
                        "metric": name,
                        "p75": metric["p75"],
                        "category": category,
                        "strategy": result["strategy"],
                        "source": field["source"],
                    },
                )


@rule(
    id="performance.field.poor",
    title="Core Web Vital is poor for real users",
    category="performance",
    severity="warning",
    description="Chrome UX Report field data (real Chrome users, 28-day window) rates this Core Web Vital as "
    "poor at the 75th percentile.",
    recommendation="Use the Lighthouse diagnostics in PageSpeed Insights to find the main causes, fix them, "
    "then re-measure; field data takes up to 28 days to reflect changes.",
    references=(CWV,),
    requires="pagespeed",
)
def _(ctx):
    yield from _field_issues(ctx, "poor")


@rule(
    id="performance.field.needs_improvement",
    title="Core Web Vital needs improvement for real users",
    category="performance",
    severity="notice",
    description="Chrome UX Report field data rates this Core Web Vital as 'needs improvement' at the 75th "
    "percentile.",
    recommendation="Investigate with the Lighthouse diagnostics in PageSpeed Insights.",
    references=(CWV,),
    requires="pagespeed",
)
def _(ctx):
    yield from _field_issues(ctx, "needs_improvement")


@rule(
    id="performance.field.unavailable",
    title="No real-user performance data",
    category="performance",
    severity="notice",
    description="The Chrome UX Report has no field data for this URL or its origin, usually because it has "
    "too little Chrome traffic. Only lab measurements are available.",
    recommendation="Rely on lab data for now, or measure real users with your own analytics (for example the "
    "web-vitals library).",
    requires="pagespeed",
)
def _(ctx):
    for result in ctx.pagespeed or []:
        if not result.get("error") and not result.get("field"):
            yield Issue(
                f"No CrUX field data ({result['strategy']}).",
                url=result["url"],
                evidence={"strategy": result["strategy"]},
            )


@rule(
    id="performance.lab.score_low",
    title="Low Lighthouse performance score",
    category="performance",
    severity="notice",
    description=f"The Lighthouse lab performance score is below {LAB_SCORE_THRESHOLD}/100. Lab scores come "
    "from one simulated load on throttled hardware and vary between runs; field data reflects real users.",
    recommendation="Review the Lighthouse opportunities and diagnostics for this URL in PageSpeed Insights.",
    requires="pagespeed",
)
def _(ctx):
    for result in ctx.pagespeed or []:
        lab = result.get("lab") or {}
        score = lab.get("performance_score")
        if score is not None and score < LAB_SCORE_THRESHOLD:
            yield Issue(
                f"Lighthouse performance score {score}/100 ({result['strategy']}, lab).",
                url=result["url"],
                evidence={"strategy": result["strategy"], "score": score},
            )


@rule(
    id="performance.unavailable",
    title="PageSpeed Insights could not measure the page",
    category="performance",
    severity="notice",
    description="The PageSpeed Insights request failed, so no performance data is available.",
    recommendation="Retry later or set PAGESPEED_API_KEY to avoid the shared anonymous quota.",
    requires="pagespeed",
)
def _(ctx):
    for result in ctx.pagespeed or []:
        if result.get("error"):
            yield Issue(result["error"], url=result["url"], evidence={"strategy": result["strategy"]})
