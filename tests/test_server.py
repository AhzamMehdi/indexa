import json

import httpx
import pytest
from fastapi.testclient import TestClient

from indexa.server.app import ServerSettings, create_app, hostname
from conftest import BASE, ORG_JSONLD, FakeSite, page, sitemap


def settings(**overrides) -> ServerSettings:
    base = ServerSettings(default_max_pages=5, max_pages_limit=5, static_dir=None)
    for key, value in overrides.items():
        setattr(base, key, value)
    return base


def local(app) -> TestClient:
    """A client that behaves like Indexa's own interface: localhost, with the X-Indexa header."""
    return TestClient(app, base_url="http://localhost:8484", headers={"X-Indexa": "1"})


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
    return local(create_app(settings(), transport=fake.transport()))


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
    data = local(app).post("/api/tools/robots-test", json=body).json()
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
    response = local(app).post("/api/audit", json={"url": BASE})
    assert response.status_code == 422


def test_catalog_endpoints(client):
    assert len(client.get("/api/rules").json()) > 50
    agents = {c["agent"] for c in client.get("/api/crawlers").json()}
    assert {"Googlebot", "GPTBot", "PerplexityBot"} <= agents
    status = client.get("/api/status").json()
    assert status["max_pages_limit"] == 5 and status["allow_private"] is False


# -- local-only protections --------------------------------------------------------


@pytest.mark.parametrize(
    "header, expected",
    [("localhost:8484", "localhost"), ("127.0.0.1", "127.0.0.1"), ("[::1]:8484", "[::1]"), ("Evil.Example:80", "evil.example")],
)
def test_hostname(header, expected):
    assert hostname(header) == expected


def test_requests_for_other_hosts_are_refused(fake):
    """A page on attacker.example that re-points its DNS at 127.0.0.1 (DNS
    rebinding) still sends Host: attacker.example, so it gets nothing."""
    app = create_app(settings(), transport=fake.transport())
    rebinding = TestClient(app, base_url="http://attacker.example:8484", headers={"X-Indexa": "1"})
    assert rebinding.get("/api/status").status_code == 403
    assert rebinding.post("/api/tools/robots", json={"url": BASE}).status_code == 403


def test_changes_need_the_indexa_header(fake):
    """Cross-site pages can't add custom headers without a preflight the server never approves."""
    app = create_app(settings(), transport=fake.transport())
    no_header = TestClient(app, base_url="http://localhost:8484")
    assert no_header.get("/api/status").status_code == 200
    assert no_header.post("/api/tools/robots", json={"url": BASE}).status_code == 403
    assert no_header.delete("/api/connections/openai").status_code == 403


def test_private_targets_only_with_allow_private(fake):
    strict = local(create_app(settings(), transport=fake.transport()))
    response = strict.post("/api/tools/robots", json={"url": "http://localhost:3000/"})
    assert response.status_code == 400 and "--allow-private" in response.json()["detail"]

    def local_site(request):
        return httpx.Response(404)

    relaxed = local(create_app(settings(allow_private=True), transport=httpx.MockTransport(local_site)))
    assert relaxed.post("/api/tools/robots", json={"url": "http://localhost:3000/"}).json()["outcome"] == "missing"


# -- the interface -------------------------------------------------------------------


def test_serves_the_built_interface(tmp_path, fake):
    (tmp_path / "tools" / "robots-checker").mkdir(parents=True)
    (tmp_path / "index.html").write_text("<h1>home</h1>")
    (tmp_path / "tools" / "robots-checker" / "index.html").write_text("<h1>robots</h1>")
    (tmp_path / "404.html").write_text("<h1>missing</h1>")
    client = local(create_app(settings(static_dir=tmp_path), transport=fake.transport()))
    assert client.get("/").text == "<h1>home</h1>"
    assert client.get("/tools/robots-checker/").text == "<h1>robots</h1>"
    missing = client.get("/tools/nope/")
    assert missing.status_code == 404 and missing.text == "<h1>missing</h1>"
    assert client.get("/api/health").json()["status"] == "ok"  # API routes still win


def test_explains_when_interface_is_not_built(client):
    page = client.get("/")
    assert page.status_code == 200 and "npm run build" in page.text


# -- connections ---------------------------------------------------------------------


def providers_transport(seen: list[httpx.Request]):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "api.openai.com":
            ok = request.headers.get("authorization") == "Bearer sk-good-key-123"
            return httpx.Response(200 if ok else 401, json={})
        if request.url.path == "/api/v1/auth/keys":
            body = json.loads(request.content)
            return httpx.Response(200, json={"key": "sk-or-from-oauth"}) if body["code"] == "good-code" else httpx.Response(403)
        return httpx.Response(404)

    return httpx.MockTransport(handler)


@pytest.fixture
def connections_client(fake):
    seen: list[httpx.Request] = []
    app = create_app(settings(), transport=fake.transport(), provider_transport=providers_transport(seen))
    client = local(app)
    client.seen = seen
    return client


def test_connections_list_never_includes_keys(connections_client, isolated_credentials):
    isolated_credentials.set_password("indexa", "openai", "sk-secret-value")
    body = connections_client.get("/api/connections").text
    assert "sk-secret-value" not in body
    rows = {row["id"]: row for row in json.loads(body)}
    assert rows["openai"]["connected"] and rows["openai"]["source"] == "keychain"
    assert not rows["anthropic"]["connected"]
    assert rows["ollama"]["connected"] is False  # nothing listening in tests


def test_connect_checks_the_key_before_storing_it(connections_client, isolated_credentials):
    bad = connections_client.post("/api/connections/openai", json={"key": "sk-wrong-key-000"})
    assert bad.status_code == 400 and "rejected" in bad.json()["detail"]
    assert isolated_credentials.items == {}

    good = connections_client.post("/api/connections/openai", json={"key": "  sk-good-key-123  "})
    assert good.status_code == 200 and good.json()["connected"]
    assert isolated_credentials.items == {("indexa", "openai"): "sk-good-key-123"}
    assert "sk-good-key-123" not in good.text

    gone = connections_client.delete("/api/connections/openai").json()
    assert not gone["connected"] and isolated_credentials.items == {}


def test_environment_variable_wins_and_survives_disconnect(connections_client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-from-env")
    row = connections_client.delete("/api/connections/openai").json()
    assert row["connected"] and "OPENAI_API_KEY" in row["message"]


def test_keys_with_spaces_are_refused(connections_client):
    response = connections_client.post("/api/connections/openai", json={"key": "sk-one two three"})
    assert response.status_code == 400


def test_openrouter_browser_sign_in(connections_client, isolated_credentials):
    start = connections_client.get("/api/connect/openrouter/start", follow_redirects=False)
    assert start.status_code == 307
    location = httpx.URL(start.headers["location"])
    assert location.host == "openrouter.ai" and location.path == "/auth"
    assert location.params["callback_url"] == "http://localhost:8484/api/connect/openrouter/callback"
    assert location.params["code_challenge_method"] == "S256"
    state = location.params["state"]

    # A callback with a state we never issued is refused.
    forged = connections_client.get(
        "/api/connect/openrouter/callback", params={"code": "good-code", "state": "forged"}, follow_redirects=False
    )
    assert "error=" in forged.headers["location"] and isolated_credentials.items == {}

    done = connections_client.get(
        "/api/connect/openrouter/callback", params={"code": "good-code", "state": state}, follow_redirects=False
    )
    assert done.headers["location"] == "/settings/?connected=openrouter"
    assert isolated_credentials.items == {("indexa", "openrouter"): "sk-or-from-oauth"}
    exchange = connections_client.seen[-1]
    assert json.loads(exchange.content)["code_verifier"]  # PKCE verifier sent, never the challenge alone

    # The same state can't be used twice.
    again = connections_client.get(
        "/api/connect/openrouter/callback", params={"code": "good-code", "state": state}, follow_redirects=False
    )
    assert "error=" in again.headers["location"]


def test_anthropic_sign_in_uses_the_sdk_credentials(connections_client, monkeypatch):
    from indexa.ai import verify

    monkeypatch.setattr(verify, "_check_anthropic", lambda key: verify.Check(key is None, "Connected to the Claude API."))
    row = connections_client.post("/api/connections/anthropic/sign-in").json()
    assert row["connected"] and row["source"] == "sign-in"
    assert connections_client.post("/api/connections/openai/sign-in").status_code == 400


def test_pagespeed_tool_uses_the_stored_key(fake, isolated_credentials):
    isolated_credentials.set_password("indexa", "pagespeed", "psi-key-123")
    seen = []

    def psi(request):
        seen.append(request)
        return httpx.Response(429, json={"error": {"message": "quota"}})

    client = local(create_app(settings(), transport=fake.transport(), pagespeed_transport=httpx.MockTransport(psi)))
    client.post("/api/tools/pagespeed", json={"url": BASE})
    assert seen and seen[0].url.params["key"] == "psi-key-123"
    assert client.get("/api/status").json()["pagespeed_connected"] is True
