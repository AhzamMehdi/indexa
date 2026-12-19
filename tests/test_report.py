import json
from importlib import resources

import jsonschema
import pytest

from indexa.report.render import to_markdown, to_text
from conftest import FILLER, clean_site

SCHEMA = json.loads(resources.files("indexa").joinpath("schemas/audit-report.v1.json").read_text("utf-8"))


@pytest.fixture(scope="module")
def messy_report(messy):
    return messy


def test_reports_match_schema(messy_report):
    jsonschema.validate(messy_report, SCHEMA)
    jsonschema.validate(clean_site().audit(), SCHEMA)


def test_report_round_trips_through_json(messy_report):
    assert json.loads(json.dumps(messy_report)) == messy_report


def test_fingerprints_are_unique_and_stable(messy_report):
    fingerprints = [f["fingerprint"] for f in messy_report["findings"]]
    assert len(fingerprints) == len(set(fingerprints))
    again = clean_site().audit()
    assert [f["fingerprint"] for f in again["findings"]] == [f["fingerprint"] for f in clean_site().audit()["findings"]]


def test_findings_are_sorted_by_severity(messy_report):
    ranks = {"error": 0, "warning": 1, "notice": 2}
    order = [ranks[f["severity"]] for f in messy_report["findings"]]
    assert order == sorted(order)


def test_summary_counts_match_findings(messy_report):
    counts = messy_report["summary"]["findings"]
    assert counts["total"] == len(messy_report["findings"])
    assert counts["error"] + counts["warning"] + counts["notice"] == counts["total"]
    assert sum(messy_report["summary"]["by_rule"].values()) == counts["total"]
    assert messy_report["summary"]["rule_errors"] == {}


def test_report_contains_no_page_content(messy_report):
    text = json.dumps(messy_report, ensure_ascii=False)
    assert FILLER[:60] not in text  # body copy from every test page
    assert "catch-all page" not in text  # body of the HTML llms.txt


def test_markdown(messy_report):
    md = to_markdown(messy_report)
    assert md.startswith("# Website audit: example.test")
    for heading in ("## Summary", "### Errors", "### Warnings", "### Notices", "## Crawler access", "## Sitemaps"):
        assert heading in md
    assert "`links.broken_internal`" in md
    assert "| GPTBot | OpenAI | training | **no** | `Disallow: /` |" in md


def test_text_output(messy_report):
    text = to_text(messy_report)
    assert "ERRORS" in text and "links.broken_internal" in text
    assert "Crawlers blocked from the start URL: GPTBot, PerplexityBot" in text
    assert "\033[" not in text  # no colour codes unless asked


def test_clean_report_rendering():
    report = clean_site().audit()
    assert "No issues found" in to_markdown(report)
    assert "0 findings" in to_text(report)
