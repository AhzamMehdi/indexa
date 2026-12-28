from __future__ import annotations

import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from indexa.ai.providers import PROVIDERS
from indexa.api import audit
from indexa.crawler.crawler import CrawlLimits

BASE = "https://example.test"


class MemoryKeyring(KeyringBackend):
    """Stands in for the OS credential store so tests never touch the real one."""

    priority = 1

    def __init__(self) -> None:
        super().__init__()
        self.items: dict[tuple[str, str], str] = {}

    def get_password(self, service, username):
        return self.items.get((service, username))

    def set_password(self, service, username, password):
        self.items[(service, username)] = password

    def delete_password(self, service, username):
        if (service, username) not in self.items:
            raise PasswordDeleteError("not found")
        del self.items[(service, username)]


class FakeScheduler:
    """Stands in for schtasks, launchctl and crontab: records each command and answers "nothing there"."""

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], str | None]] = []
        self.answers: list[subprocess.CompletedProcess] = []

    def __call__(self, args, input=None):
        self.calls.append((list(args), input))
        if self.answers:
            return self.answers.pop(0)
        return subprocess.CompletedProcess(args, 1, "", "not found")


@pytest.fixture(autouse=True)
def isolated_credentials(monkeypatch, tmp_path) -> MemoryKeyring:
    """Every test: an empty in-memory keyring, a temporary settings folder, and
    none of the user's provider environment variables or Ollama."""
    store = MemoryKeyring()
    previous = keyring.get_keyring()
    keyring.set_keyring(store)
    monkeypatch.setenv("INDEXA_HOME", str(tmp_path / "indexa-home"))
    for provider in PROVIDERS.values():
        for var in provider.env_vars:
            monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:9")  # discard port: never a real Ollama
    # Never read or change the real Claude Code, Codex, Cursor or Gemini settings.
    from indexa.ai import links

    monkeypatch.setattr(links, "_home", lambda: tmp_path / "home")
    monkeypatch.setattr(links, "_which", lambda name: None)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    # AI visibility: no live price lookups, and an empty price cache per test.
    from indexa.visibility import costs

    async def no_live_prices(**_):
        return False

    monkeypatch.setattr(costs, "refresh_openrouter_rates", no_live_prices)
    monkeypatch.setattr(costs, "_live_cache", {"at": 0.0, "rates": {}})
    # Scheduled runs: never read or change the real Task Scheduler, launchd agents or crontab.
    from indexa.visibility import schedule

    monkeypatch.setattr(schedule, "_run", FakeScheduler())
    monkeypatch.setattr(schedule, "_home", lambda: tmp_path / "home")
    yield store
    keyring.set_keyring(previous)
FILLER = (
    "This page explains our services in plain language so that visitors, search engines and AI systems can "
    "understand what we offer, who it is for, where we operate and how to get in touch with the team today."
)


def page(
    title: str = "Example page title for tests",
    *,
    body: str = "",
    h1: str | None = "Main heading",
    description: str | None = "A clear description of this page that is comfortably within the recommended length.",
    canonical: str | None = None,
    lang: str | None = "en",
    viewport: bool = True,
    og: bool = True,
    head: str = "",
    links: tuple[str, ...] = ("/",),
    filler: bool = True,
) -> str:
    parts = ["<!doctype html>", f"<html{f' lang={lang!r}' if lang else ''}><head>", '<meta charset="utf-8">']
    if title is not None:
        parts.append(f"<title>{title}</title>")
    if description is not None:
        parts.append(f'<meta name="description" content="{description}">')
    if viewport:
        parts.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    if canonical:
        parts.append(f'<link rel="canonical" href="{canonical}">')
    if og:
        parts.append(
            '<meta property="og:title" content="t"><meta property="og:description" content="d">'
            '<meta property="og:image" content="https://example.test/i.png">'
        )
    parts.append(head)
    parts.append("</head><body>")
    if h1 is not None:
        parts.append(f"<h1>{h1}</h1>")
    if filler:
        parts.append(f"<p>{FILLER}</p>")
    parts.append(body)
    parts.extend(f'<a href="{href}">link</a>' for href in links)
    parts.append("</body></html>")
    return "\n".join(parts)


ORG_JSONLD = (
    '<script type="application/ld+json">'
    + json.dumps({"@context": "https://schema.org", "@type": "Organization", "name": "Example", "url": BASE})
    + "</script>"
)


class FakeSite:
    """An in-memory website served through httpx.MockTransport."""

    def __init__(self, base: str = BASE):
        self.base = base
        self.routes: dict[str, tuple[int, dict[str, str], bytes]] = {}
        self.requests: list[str] = []

    def add(self, path: str, body: str | bytes = "", *, status: int = 200, content_type: str = "text/html; charset=utf-8", headers=None):
        payload = body.encode("utf-8") if isinstance(body, str) else body
        self.routes[path] = (status, {"content-type": content_type, **(headers or {})}, payload)
        return self

    def redirect(self, path: str, location: str, status: int = 301):
        self.routes[path] = (status, {"location": location}, b"")
        return self

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        path = request.url.raw_path.decode("ascii")
        base = httpx.URL(self.base)
        if request.url.host != base.host:
            return httpx.Response(404, text="other host")
        if request.url.scheme != base.scheme:
            # Like most real sites, redirect the other scheme to the canonical one.
            return httpx.Response(301, headers={"location": f"{self.base}{path}"})
        status, headers, body = self.routes.get(path, (404, {"content-type": "text/html"}, b"<h1>Not found</h1>"))
        return httpx.Response(status, headers=headers, content=body)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def audit(self, path: str = "/", **limits) -> dict:
        limits.setdefault("concurrency", 2)
        return audit(self.base + path, limits=CrawlLimits(**limits), transport=self.transport())


def findings(report: dict, rule_id: str) -> list[dict]:
    return [f for f in report["findings"] if f["rule_id"] == rule_id]


def urls(report: dict, rule_id: str) -> set[str]:
    return {f["url"] for f in findings(report, rule_id)}


SITEMAP_XML = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{}</urlset>'


def sitemap(*paths: str) -> str:
    return SITEMAP_XML.format("".join(f"<url><loc>{p if p.startswith('http') else BASE + p}</loc></url>" for p in paths))


def clean_site() -> FakeSite:
    site = FakeSite()
    site.add("/robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {BASE}/sitemap.xml\n", content_type="text/plain")
    site.add("/sitemap.xml", sitemap("/", "/about"), content_type="application/xml")
    site.add("/llms.txt", "# Example\n\n> Example sells widgets.\n\n## Docs\n\n- [About](https://example.test/about)\n",
             content_type="text/plain")
    site.add("/", page("Home page title for Example", canonical=f"{BASE}/", head=ORG_JSONLD, links=("/about",),
                       description="Home page description that is long enough to be a useful summary."))
    site.add("/about", page("About page title for Example", canonical=f"{BASE}/about", head=ORG_JSONLD, links=("/",),
                            description="About page description that is long enough to be a useful summary."))
    return site


@pytest.fixture(scope="session")
def messy():
    site = FakeSite()
    site.add(
        "/robots.txt",
        "User-agent: *\nDisallow: /private\n\nUser-agent: GPTBot\nDisallow: /\n\n"
        "User-agent: PerplexityBot\nDisallow: /\n\n" f"Sitemap: {BASE}/sitemap.xml\n",
        content_type="text/plain",
    )
    site.add(
        "/sitemap.xml",
        sitemap("/", "/noindex", "/redirect-me", "/gone", "/orphan", "/dup-canonical", "/private/page",
                "https://other.test/x"),
        content_type="application/xml",
    )
    site.add("/llms.txt", "<html>catch-all page</html>", content_type="text/html")
    site.add("/", page("Home page title for Example", head=ORG_JSONLD, canonical=f"{BASE}/", links=(
        "/about", "/contact", "/gone", "/redirect-me", "/noindex", "/dup-canonical", "/product", "/app", "/headings",
        "/private/page", "http://example.test/insecure")))
    site.add("/about", page("Same title", description=None))
    site.add("/contact", page("Same title", h1=None, lang=None, viewport=False))
    site.redirect("/redirect-me", "/about")
    site.add("/noindex", page("Noindex page title here", head='<meta name="robots" content="noindex">'))
    site.add("/dup-canonical", page("Canonical elsewhere title", canonical=f"{BASE}/about"))
    site.add("/product", page("Product page title example", head=(
        '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product","name":"Widget"}'
        '</script><script type="application/ld+json">{bad json}</script>')))
    site.add("/app", '<!doctype html><html lang="en"><head><title>App shell page title</title></head>'
                     '<body><div id="root"></div><script src="/app.js"></script></body></html>')
    site.add("/headings", page("Headings page title here", body=(
        '<h2>A</h2><h4>B</h4><h1>Second</h1><img src="x.png"><a href="/about" rel="nofollow">about</a>')))
    site.add("/orphan", page("Orphan page title example"))
    site.add("/insecure", page("Insecure page title here"))
    return site.audit()


@pytest.fixture
def site() -> FakeSite:
    return FakeSite()


class _Handler(BaseHTTPRequestHandler):
    routes: dict[str, tuple[int, str, bytes]] = {}

    def do_GET(self):  # noqa: N802
        status, content_type, body = self.routes.get(self.path, (404, "text/plain", b"not found"))
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def local_server():
    """A real HTTP server on 127.0.0.1, for end-to-end tests over sockets."""
    routes: dict[str, tuple[int, str, bytes]] = {}
    handler = type("Handler", (_Handler,), {"routes": routes})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, routes
    finally:
        server.shutdown()
        server.server_close()
