"""Rule registry. Rules register themselves with the :func:`rule` decorator.

Adding a rule::

    @rule(
        id="metadata.title.missing",
        title="Page has no title",
        category="metadata",
        severity="error",
        description="What the rule checks and why it matters.",
        recommendation="What to change.",
    )
    def _(ctx):
        for page in ctx.html_pages():
            if not page.data.titles:
                yield Issue("Page has no <title> element.", url=page.url)

Rule IDs are part of the public report format: never rename or reuse one.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable

from indexa.audit.models import CATEGORIES, Issue, Rule, Severity

_RULES: dict[str, Rule] = {}
_ID_PATTERN = re.compile(r"^[a-z0-9-]+(\.[a-z0-9_-]+)+$")


def rule(
    *,
    id: str,
    title: str,
    category: str,
    severity: str,
    description: str,
    recommendation: str,
    references: Iterable[str] = (),
    requires: str | None = None,
) -> Callable:
    if not _ID_PATTERN.match(id):
        raise ValueError(f"invalid rule id {id!r}: use dotted lower-case segments")
    if category not in CATEGORIES:
        raise ValueError(f"rule {id}: unknown category {category!r}")
    if id in _RULES:
        raise ValueError(f"duplicate rule id {id!r}")

    def register(check: Callable[..., Iterable[Issue]]) -> Callable:
        _RULES[id] = Rule(
            id=id,
            title=title,
            category=category,
            severity=Severity(severity),
            description=" ".join(description.split()),
            recommendation=" ".join(recommendation.split()),
            check=check,
            references=tuple(references),
            requires=requires,
        )
        return check

    return register


def all_rules() -> list[Rule]:
    import indexa.audit.rules  # noqa: F401  (registers the built-in rules)

    return sorted(_RULES.values(), key=lambda r: (list(CATEGORIES).index(r.category), r.id))


def get_rule(rule_id: str) -> Rule:
    all_rules()
    return _RULES[rule_id]
