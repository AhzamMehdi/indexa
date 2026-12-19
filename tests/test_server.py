import json

import httpx
import pytest
from fastapi.testclient import TestClient

from indexa.server.app import ServerSettings, client_address, create_app
from indexa.server.ratelimit import RateLimiter
from conftest import BASE, ORG_JSONLD, FakeSite, page, sitemap


def settings(**overrides) -> ServerSettings:
    base = ServerSettings(max_pages=5, audits_per_hour=100, tools_per_hour=100, cors_origins=[], pagespeed_api_key=None)
    for key, value in overrides.items():
        setattr(base, key, value)
    return base


@pytest.fixture
def fake() -> FakeSite:
    site = FakeSite()
    site.add(
        "/robots.txt",
        f"User-agent: *\nDisallow: /private\n\nUser-agent: GPTBot\nDisallow: /\n\nSitemap: {BASE}/sitemap.xml\n",
        content_type="text/plain",
    )
    site.add("/sitemap.xml", sitemap("/", "/a"), content_type="application/xml")
    site.add("/llms.txt", "# Example\n\n- [A](https://example.test/a)\n", content_type="text/plain")
    site.add("/", page(head=ORG_JSONLD, links=tuple(f"/p{i}" for i in range(10))))
    for i in range(10):
        site.add(f"/p{i}", page(f"Page number {i} title here"))
    return site


@pytest.fixture
def client(fake) -> TestClient:
    return TestClient(create_app(settings(), transport=fake.transport()))


def test_audit_is_capped_at_server_limit(client):
    response = client.post("/api/audit", json={"url": "example.test", "max_pages": 500})
    assert response.status_code == 200
    report = response.json()
    assert report["provenance"]["interface"] == "web"
    assert report["provenance"]["settings"]["max_pages"] == 5
    assert report["summary"]["truncated"]


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost:3000/", "http://169.254.169.254/", "ftp://x.test/"])
def test_unsafe_targets_are_rejected(client, url):
    for endpoint in ("/api/audit", "/api/tools/page", "/api/tools/robots", "/api/tools/sitemap", "/api/tools/llms-txt"):
        response = client.post(endpoint, json={"url": url})
        assert response.status_code == 400, endpoint


def test_page_check_audits_one_page(client):
    report = client.post("/api/tools/page", json={"url": f"{BASE}/"}).json()
    assert report["summary"]["pages_crawled"] == 1
    assert report["sitemaps"] == []


def test_robots_tool(client):
    data = client.post("/api/tools/robots", json={"url": BASE}).json()
    assert data["outcome"] == "ok"
    assert data["sitemaps"] == [f"{BASE}/sitemap.xml"]
    rows = {row["agent"]: row for row in data["crawlers"]}
    assert rows["GPTBot"]["allowed"] is False and rows["GPTBot"]["matched_rule"] == "Disallow: /"
    assert rows["Googlebot"]["allowed"] is True
    assert "User-agent: GPTBot" in data["text"]


def test_robots_tester_needs_no_network(fake):
    app = create_app(settings(), transport=httpx.MockTransport(lambda r: pytest.fail("network used")))
    body = {"robots_txt": "User-agent: *\nDisallow: /cart\n", "url": f"{BASE}/cart/1", "agent": "MyBot"}
    data = TestClient(app).post("/api/tools/robots-test", json=body).json()
    assert data["crawlers"][0] == {
        "agent": "MyBot", "operator": "custom", "purpose": None, "note": "",
        "allowed": False, "matched_rule": "Disallow: /cart", "line": 2,
    }


def test_robots_tester_accepts_local_urls_but_checks_syntax(client):
    # No request is made, so local addresses are fine to test rules against...
    body = {"robots_txt": "User-agent: *\nDisallow: /admin\n", "url": "http://localhost:3000/admin"}
    data = client.post("/api/tools/robots-test", json=body).json()
    assert data["checked_url"] == "http://localhost:3000/admin"
    assert all(row["allowed"] is False for row in data["crawlers"])
    # ...but the URL still has to be a URL.
    assert client.post("/api/tools/robots-test", json={**body, "url": "ftp://x.test/"}).status_code == 400


def test_sitemap_tool(client):
    data = client.post("/api/tools/sitemap", json={"url": BASE}).json()
    assert data["robots_lists_sitemaps"]
    assert data["sitemaps"][0]["kind"] == "urlset"
    assert data["total_urls"] == 2


def test_llms_txt_tool(client):
    data = client.post("/api/tools/llms-txt", json={"url": BASE}).json()
    assert data["found"] and data["problems"] == []


def test_schema_tool_with_pasted_jsonld(client):
    product = json.dumps({"@context": "https://schema.org", "@type": "Product", "name": "Widget"})
    (block,) = client.post("/api/tools/schema", json={"jsonld": product}).json()["blocks"]
    assert block["types"] == ["Product"]
    assert block["missing_required"] == [{"type": "Product", "property": "offers or review or aggregateRating"}]

    (bad,) = client.post("/api/tools/schema", json={"jsonld": "{oops"}).json()["blocks"]
    assert not bad["valid"] and "line 1" in bad["error"]


def test_schema_tool_with_url(client):
    data = client.post("/api/tools/schema", json={"url": BASE}).json()
    assert data["blocks"][0]["types"] == ["Organization"]


def test_markdown_rendering_uses_engine(client):
    report = client.post("/api/tools/page", json={"url": BASE}).json()
    response = client.post("/api/render/markdown", json=report)
    assert response.status_code == 200
    assert response.text.startswith("# Website audit: example.test")
    assert client.post("/api/render/markdown", json={"report_type": "other"}).status_code == 400


def test_unreachable_site_is_422():
    def refuse(request):
        raise httpx.ConnectError("refused")

    app = create_app(settings(), transport=httpx.MockTransport(refuse))
    response = TestClient(app).post("/api/audit", json={"url": BASE})
    assert response.status_code == 422


def test_rate_limit(fake):
    app = create_app(settings(audits_per_hour=2), transport=fake.transport())
    client = TestClient(app)
    codes = [client.post("/api/tools/pagespeed", json={"url": BASE}).status_code for _ in range(3)]
    assert codes[2] == 429


@pytest.mark.parametrize(
    "forwarded, proxies, expected",
    [
        ("198.51.100.7", 0, "10.0.0.1"),                 # proxies not trusted: header ignored
        ("198.51.100.7", 1, "198.51.100.7"),             # one proxy appended the client
        ("6.6.6.6, 198.51.100.7", 1, "198.51.100.7"),    # forged entry on the left is ignored
        ("6.6.6.6, 198.51.100.7, 10.0.0.9", 2, "198.51.100.7"),
        ("", 1, "10.0.0.1"),                             # request bypassed the proxy
        ("198.51.100.7", 2, "10.0.0.1"),                 # fewer hops than expected
    ],
)
def test_client_address(forwarded, proxies, expected):
    assert client_address(forwarded, "10.0.0.1", proxies) == expected


def test_forged_forwarded_for_does_not_reset_rate_limit():
    app = create_app(settings(tools_per_hour=2, trusted_proxies=1))
    client = TestClient(app)
    body = {"robots_txt": "", "url": "https://example.com/"}

    def attempt(forged: str) -> int:
        # The client forges the left entry; our proxy appends the real address.
        headers = {"x-forwarded-for": f"{forged}, 198.51.100.7"}
        return client.post("/api/tools/robots-test", json=body, headers=headers).status_code

    assert [attempt(f"203.0.113.{i}") for i in range(3)] == [200, 200, 429]


def test_rate_limiter_window():
    now = [0.0]
    limiter = RateLimiter({"x": (2, 60.0)}, clock=lambda: now[0])
    assert limiter.check("x", "a") is None and limiter.check("x", "a") is None
    assert limiter.check("x", "a") == 60.0
    assert limiter.check("x", "b") is None  # other clients are unaffected
    now[0] = 61.0
    assert limiter.check("x", "a") is None


def test_catalog_endpoints(client):
    assert len(client.get("/api/rules").json()) > 50
    agents = {c["agent"] for c in client.get("/api/crawlers").json()}
    assert {"Googlebot", "GPTBot", "PerplexityBot"} <= agents
    assert client.get("/api/limits").json()["max_pages"] == 5
