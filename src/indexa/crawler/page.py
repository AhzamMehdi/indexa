"""Extract the SEO-relevant facts from an HTML document.

Page content is untrusted data. It is parsed, never executed, and only
extracted facts (not raw HTML) are kept in reports.
"""

from __future__ import annotations

import json
import re
import warnings
from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup, MarkupResemblesLocatorWarning, XMLParsedAsHTMLWarning

from indexa.crawler.urls import normalize_url, same_site

_WS = re.compile(r"\s+")
TEXT_EXCERPT_CHARS = 6000  # kept for AI skills (indexa.skills); never written to reports
_NON_CONTENT_TAGS = ("script", "style", "noscript", "template", "svg", "iframe")
# Mount points used by common client-side frameworks (React, Vue, Next.js, Nuxt, Gatsby, Angular, Svelte).
_MOUNT_IDS = ("root", "app", "__next", "__nuxt", "___gatsby", "svelte", "app-root")


def clean_text(value: str | None) -> str:
    return _WS.sub(" ", value or "").strip()


@dataclass
class Link:
    url: str
    text: str
    nofollow: bool
    internal: bool


@dataclass
class Heading:
    level: int
    text: str


@dataclass
class JsonLdBlock:
    data: Any = None
    error: str | None = None
    snippet: str = ""

    @property
    def types(self) -> list[str]:
        return sorted(set(iter_types(self.data))) if self.data is not None else []


@dataclass
class PageData:
    titles: list[str] = field(default_factory=list)
    meta_descriptions: list[str] = field(default_factory=list)
    meta_robots: list[str] = field(default_factory=list)
    canonicals: list[str] = field(default_factory=list)
    canonical_urls: list[str] = field(default_factory=list)
    lang: str | None = None
    has_viewport: bool = False
    meta_refresh: str | None = None
    meta_refresh_url: str | None = None  # resolved target, when the refresh redirects elsewhere
    headings: list[Heading] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    images_total: int = 0
    images_missing_alt: list[str] = field(default_factory=list)
    jsonld: list[JsonLdBlock] = field(default_factory=list)
    has_microdata: bool = False
    open_graph: dict[str, str] = field(default_factory=dict)
    hreflang: list[tuple[str, str]] = field(default_factory=list)
    word_count: int = 0
    text_excerpt: str = ""  # the start of the visible text, for AI skills only; not in reports
    script_count: int = 0
    app_shell_signals: list[str] = field(default_factory=list)

    @property
    def h1s(self) -> list[str]:
        return [h.text for h in self.headings if h.level == 1]

    @property
    def noindex(self) -> bool:
        return "noindex" in self.meta_robots or "none" in self.meta_robots

    @property
    def nofollow(self) -> bool:
        return "nofollow" in self.meta_robots or "none" in self.meta_robots

    @property
    def schema_types(self) -> list[str]:
        return sorted({t for block in self.jsonld for t in block.types})


def iter_types(node: Any):
    """Yield every schema.org @type in a JSON-LD value, including @graph members."""
    if isinstance(node, list):
        for item in node:
            yield from iter_types(item)
    elif isinstance(node, dict):
        value = node.get("@type")
        if isinstance(value, str):
            yield value
        elif isinstance(value, list):
            yield from (v for v in value if isinstance(v, str))
        for key, child in node.items():
            if key != "@type" and isinstance(child, (dict, list)):
                yield from iter_types(child)


def robots_directives(value: str) -> list[str]:
    """Split a robots meta/X-Robots-Tag value into lower-case directives.

    X-Robots-Tag may prefix directives with a crawler name
    (``googlebot: noindex``). Generic and Googlebot directives are kept;
    directives aimed at other named crawlers are dropped.
    """
    out = []
    agent: str | None = None
    for part in value.split(","):
        part = part.strip().lower()
        if ":" in part and not part.startswith(("max-", "unavailable_after")):
            agent, _, part = (p.strip() for p in part.partition(":"))
        if agent not in (None, "googlebot"):
            continue
        if part:
            out.append(part)
    return out


_REFRESH_URL = re.compile(r"^\s*[\d.]*\s*[;,]?\s*url\s*=\s*['\"]?([^'\"]+)", re.IGNORECASE)


def _refresh_target(content: str) -> str | None:
    """'0; url=/next' -> '/next'; a bare delay (a self-reload) has no target."""
    match = _REFRESH_URL.match(content or "")
    return match.group(1).strip() if match else None


def _attr(tag, name: str) -> str:
    value = tag.get(name)
    if isinstance(value, list):
        return " ".join(value)
    return value or ""


def parse_html(body: bytes, page_url: str, root_host: str, charset: str | None = None) -> PageData:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        warnings.simplefilter("ignore", MarkupResemblesLocatorWarning)
        soup = BeautifulSoup(body, "html.parser", from_encoding=charset)

    data = PageData()
    base_tag = soup.find("base", href=True)
    base_url = normalize_url(_attr(base_tag, "href"), page_url) if base_tag else None
    base_url = base_url or page_url

    html = soup.find("html")
    if html is not None and html.get("lang"):
        data.lang = _attr(html, "lang").strip() or None

    for title in soup.find_all("title"):
        if title.find_parent("svg") is None:
            data.titles.append(clean_text(title.get_text()))

    for meta in soup.find_all("meta"):
        name = _attr(meta, "name").strip().lower()
        prop = _attr(meta, "property").strip().lower()
        content = _attr(meta, "content")
        if name == "description":
            data.meta_descriptions.append(clean_text(content))
        elif name in ("robots", "googlebot"):
            data.meta_robots.extend(robots_directives(content))
        elif name == "viewport":
            data.has_viewport = True
        if prop.startswith("og:") and content:
            data.open_graph.setdefault(prop, clean_text(content))
        if _attr(meta, "http-equiv").strip().lower() == "refresh" and data.meta_refresh is None:
            data.meta_refresh = content.strip()
            target = _refresh_target(content)
            resolved = normalize_url(target, base_url) if target else None
            if resolved and resolved != page_url:
                data.meta_refresh_url = resolved

    for link in soup.find_all("link", href=True):
        rels = [r.lower() for r in (link.get("rel") or [])]
        href = _attr(link, "href").strip()
        if "canonical" in rels:
            data.canonicals.append(href)
            resolved = normalize_url(href, base_url)
            if resolved:
                data.canonical_urls.append(resolved)
        if "alternate" in rels and link.get("hreflang"):
            data.hreflang.append((_attr(link, "hreflang"), href))

    for heading in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        data.headings.append(Heading(int(heading.name[1]), clean_text(heading.get_text(" "))))

    seen_links: set[tuple[str, bool]] = set()
    for anchor in soup.find_all("a", href=True):
        url = normalize_url(_attr(anchor, "href"), base_url)
        if not url:
            continue
        rels = [r.lower() for r in (anchor.get("rel") or [])]
        nofollow = "nofollow" in rels
        key = (url, nofollow)
        if key in seen_links:
            continue
        seen_links.add(key)
        text = clean_text(anchor.get_text(" ")) or _attr(anchor, "aria-label") or _attr(anchor, "title")
        data.links.append(Link(url=url, text=text[:200], nofollow=nofollow, internal=same_site(url, root_host)))

    for img in soup.find_all("img"):
        data.images_total += 1
        if img.get("alt") is None:
            data.images_missing_alt.append(_attr(img, "src")[:300])

    for script in soup.find_all("script"):
        data.script_count += 1
        script_type = _attr(script, "type").split(";")[0].strip().lower()
        if script_type != "application/ld+json":
            continue
        raw = script.string if script.string is not None else script.get_text()
        snippet = clean_text(raw)[:300]
        try:
            data.jsonld.append(JsonLdBlock(data=json.loads(raw), snippet=snippet))
        except (json.JSONDecodeError, TypeError) as exc:
            message = getattr(exc, "msg", str(exc))
            data.jsonld.append(JsonLdBlock(error=f"{message} (line {getattr(exc, 'lineno', '?')})", snippet=snippet))

    data.has_microdata = soup.find(attrs={"itemtype": True}) is not None

    # Signals that the HTML is a client-side app shell rather than content.
    for mount_id in _MOUNT_IDS:
        mount = soup.find(id=mount_id)
        if mount is not None and not clean_text(mount.get_text()):
            data.app_shell_signals.append(f"empty #{mount_id} element")
            break
    for noscript in soup.find_all("noscript"):
        if "javascript" in noscript.get_text().lower():
            data.app_shell_signals.append("noscript asks visitors to enable JavaScript")
            break

    body_tag = soup.find("body") or soup
    for tag in body_tag.find_all(_NON_CONTENT_TAGS):
        tag.decompose()
    visible = clean_text(body_tag.get_text(" "))
    data.word_count = len(visible.split())
    data.text_excerpt = visible[:TEXT_EXCERPT_CHARS]
    return data
