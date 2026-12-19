import asyncio

import httpx

from indexa.api import audit
from indexa.integrations.pagespeed import run_pagespeed, summarise
from conftest import BASE, FakeSite, findings, page

PAYLOAD = {
    "loadingExperience": {
        "metrics": {
            "LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 4600, "category": "SLOW"},
            "INTERACTION_TO_NEXT_PAINT": {"percentile": 250, "category": "AVERAGE"},
            "CUMULATIVE_LAYOUT_SHIFT_SCORE": {"percentile": 5, "category": "FAST"},
        },
        "overall_category": "SLOW",
    },
    "lighthouseResult": {
        "lighthouseVersion": "12.0.0",
        "categories": {"performance": {"score": 0.42}},
        "audits": {
            "largest-contentful-paint": {"numericValue": 5123.4},
            "cumulative-layout-shift": {"numericValue": 0.08},
            "total-blocking-time": {"numericValue": 640},
        },
    },
}


def test_summarise_separates_lab_and_field():
    result = summarise(PAYLOAD, "https://example.test/", "mobile")
    assert result["lab"]["performance_score"] == 42
    assert result["lab"]["lcp_ms"] == 5123.4
    assert result["field"]["source"] == "url"
    assert result["field"]["metrics"]["lcp"] == {"p75": 4600, "unit": "ms", "category": "poor"}
    assert result["field"]["metrics"]["cls"]["p75"] == 0.05


def test_origin_fallback_is_labelled():
    payload = {
        "loadingExperience": {"origin_fallback": True, "metrics": PAYLOAD["loadingExperience"]["metrics"]},
        "originLoadingExperience": PAYLOAD["loadingExperience"],
    }
    assert summarise(payload, "u", "mobile")["field"]["source"] == "origin"


def test_no_field_data():
    assert summarise({"lighthouseResult": PAYLOAD["lighthouseResult"]}, "u", "desktop")["field"] is None


def test_errors_never_leak_the_api_key():
    def handler(request):
        assert request.url.params["key"] == "SECRET123"
        return httpx.Response(429, json={"error": {"message": "Quota exceeded for key SECRET123"}})

    result = asyncio.run(run_pagespeed("https://example.test/", "mobile", "SECRET123", transport=httpx.MockTransport(handler)))
    assert "SECRET123" not in result["error"]
    assert "429" in result["error"]


def test_pagespeed_rules_run_only_when_requested():
    site = FakeSite()
    site.add("/", page())
    psi = httpx.MockTransport(lambda request: httpx.Response(200, json=PAYLOAD))

    without = site.audit()
    assert "performance.field.poor" in without["summary"]["rules_skipped"]
    assert without["performance"] is None

    report = audit(BASE, transport=site.transport(), pagespeed=["mobile"], pagespeed_transport=psi)
    assert [f["evidence"]["metric"] for f in findings(report, "performance.field.poor")] == ["lcp"]
    assert [f["evidence"]["metric"] for f in findings(report, "performance.field.needs_improvement")] == ["inp"]
    assert findings(report, "performance.lab.score_low")
    assert report["provenance"]["settings"]["pagespeed"] == ["mobile"]
