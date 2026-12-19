"""Finding and rule types shared by the audit engine and report writers."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from indexa.audit.context import AuditContext


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    NOTICE = "notice"

    @property
    def rank(self) -> int:
        return {"error": 3, "warning": 2, "notice": 1}[self.value]


CATEGORIES: dict[str, str] = {
    # rule category -> user-facing label (PRD §3.2 vocabulary)
    "crawlability": "Crawlability",
    "indexability": "Indexability",
    "sitemaps": "Sitemaps",
    "metadata": "Page metadata",
    "headings": "Headings",
    "canonical": "Canonical URLs",
    "structured-data": "Structured information",
    "links": "Links",
    "content": "Content",
    "ai-readiness": "AI readiness",
    "performance": "Performance",
    "security": "Security",
}


@dataclass
class Issue:
    """What a rule's check yields: one occurrence of a problem."""

    message: str
    url: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)
    severity: Severity | None = None  # override the rule's default when needed


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    category: str
    severity: Severity
    description: str
    recommendation: str
    check: Callable[["AuditContext"], Iterable[Issue]]
    references: tuple[str, ...] = ()
    requires: str | None = None  # e.g. "pagespeed": only runs when that data exists


@dataclass
class Finding:
    rule_id: str
    severity: Severity
    category: str
    title: str
    message: str
    url: str | None
    evidence: dict[str, Any]
    recommendation: str

    @property
    def fingerprint(self) -> str:
        """Stable identity across runs, for diffing reports and importing them."""
        key = json.dumps([self.rule_id, self.url, _identity(self.evidence)], sort_keys=True, default=str)
        return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]

    def to_dict(self) -> dict[str, Any]:
        return {
            "fingerprint": self.fingerprint,
            "rule_id": self.rule_id,
            "severity": self.severity.value,
            "category": self.category,
            "title": self.title,
            "message": self.message,
            "url": self.url,
            "evidence": self.evidence,
            "recommendation": self.recommendation,
        }


def _identity(evidence: dict[str, Any]) -> dict[str, Any]:
    """Only evidence fields that identify the occurrence, not measurements."""
    keys = ("target", "link", "agent", "sitemap", "type", "property", "metric", "strategy", "block")
    return {k: evidence[k] for k in keys if k in evidence}
