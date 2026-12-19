"""Sitemap parsing (XML urlset, sitemap index, gzip and plain-text sitemaps)."""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from xml.etree.ElementTree import ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

# Limits from the sitemaps.org protocol.
MAX_SITEMAP_BYTES = 50 * 1024 * 1024
MAX_URLS_PER_SITEMAP = 50_000


@dataclass
class ParsedSitemap:
    kind: str  # "urlset" | "sitemapindex" | "text" | "invalid"
    locs: list[str] = field(default_factory=list)
    error: str | None = None
    decompressed_too_large: bool = False


@dataclass
class SitemapDoc:
    url: str
    source: str  # "robots" | "default" | "index"
    status: int | None = None
    kind: str = "invalid"
    url_count: int = 0
    child_sitemaps: list[str] = field(default_factory=list)
    error: str | None = None
    foreign_urls: list[str] = field(default_factory=list)


def _localname(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _gunzip(data: bytes) -> tuple[bytes, bool]:
    decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = decompressor.decompress(data, MAX_SITEMAP_BYTES)
    return out, bool(decompressor.unconsumed_tail)


def parse_sitemap(body: bytes) -> ParsedSitemap:
    too_large = False
    if body[:2] == b"\x1f\x8b":
        try:
            body, too_large = _gunzip(body)
        except zlib.error as exc:
            return ParsedSitemap("invalid", error=f"could not decompress gzip sitemap: {exc}")

    stripped = body.lstrip(b"\xef\xbb\xbf \t\r\n")
    if not stripped:
        return ParsedSitemap("invalid", error="sitemap is empty")

    if not stripped.startswith(b"<"):
        lines = [line.strip() for line in stripped.decode("utf-8", errors="replace").splitlines()]
        locs = [line for line in lines if line.startswith(("http://", "https://"))]
        if not locs:
            return ParsedSitemap("invalid", error="not an XML sitemap and contains no URLs")
        return ParsedSitemap("text", locs=locs, decompressed_too_large=too_large)

    try:
        root = fromstring(stripped)
    except (ParseError, DefusedXmlException) as exc:
        return ParsedSitemap("invalid", error=f"XML could not be parsed: {exc}", decompressed_too_large=too_large)

    kind = _localname(root.tag)
    if kind not in ("urlset", "sitemapindex"):
        return ParsedSitemap("invalid", error=f"unexpected root element <{kind}> (expected <urlset> or <sitemapindex>)")
    child_name = "url" if kind == "urlset" else "sitemap"
    locs: list[str] = []
    for child in root:
        if _localname(child.tag) != child_name:
            continue
        for element in child:
            if _localname(element.tag) == "loc" and element.text and element.text.strip():
                locs.append(element.text.strip())
                break
    return ParsedSitemap(kind, locs=locs, decompressed_too_large=too_large)
