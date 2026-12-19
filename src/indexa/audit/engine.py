"""Runs registered rules against a crawl and collects findings."""

from __future__ import annotations

from dataclasses import dataclass, field

from indexa.audit.context import AuditContext
from indexa.audit.models import Finding, Rule
from indexa.audit.registry import all_rules


@dataclass
class AuditOutcome:
    findings: list[Finding] = field(default_factory=list)
    rules_run: list[str] = field(default_factory=list)
    rules_skipped: list[str] = field(default_factory=list)
    rule_errors: dict[str, str] = field(default_factory=dict)


def run_rules(ctx: AuditContext, rules: list[Rule] | None = None) -> AuditOutcome:
    outcome = AuditOutcome()
    for rule in rules if rules is not None else all_rules():
        if rule.requires == "pagespeed" and not ctx.pagespeed:
            outcome.rules_skipped.append(rule.id)
            continue
        try:
            issues = list(rule.check(ctx))
        except Exception as exc:  # a broken rule must not sink the whole audit
            outcome.rule_errors[rule.id] = f"{exc.__class__.__name__}: {exc}"
            continue
        outcome.rules_run.append(rule.id)
        for issue in issues:
            outcome.findings.append(
                Finding(
                    rule_id=rule.id,
                    severity=issue.severity or rule.severity,
                    category=rule.category,
                    title=rule.title,
                    message=issue.message,
                    url=issue.url,
                    evidence=issue.evidence,
                    recommendation=rule.recommendation,
                )
            )
    outcome.findings.sort(key=lambda f: (-f.severity.rank, f.rule_id, f.url or ""))
    return outcome
