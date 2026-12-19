"""URL normalisation and same-site checks used throughout the crawler."""

from __future__ import annotations

from urllib.parse import urljoin, urlsplit, urlunsplit

_SKIP_SCHEMES = ("mailto:", "tel:", "javascript:", "data:", "sms:", "ftp:", "file:", "blob:")


def normalize_url(href: str, base: str | None = None) -> str | None:
    """Resolve ``href`` against ``base`` and return a canonical http(s) URL.

    Lower-cases the scheme and host, drops default ports and fragments, and
    turns an empty path into ``/``. Returns None for links the crawler cannot
    follow (mailto:, javascript:, fragment-only links and so on).
    """
    if href is None:
        return None
    href = href.strip()
    if not href or href.startswith("#") or href.lower().startswith(_SKIP_SCHEMES):
        return None
    absolute = urljoin(base, href) if base else href
    try:
        parts = urlsplit(absolute)
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname.lower().rstrip(".")
    if ":" in host:
        host = f"[{host}]"
    default_port = 443 if scheme == "https" else 80
    netloc = host if port in (None, default_port) else f"{host}:{port}"
    return urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))


def host_of(url: str) -> str:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return host if parts.port in (None, 80, 443) else f"{host}:{parts.port}"


def strip_www(host: str) -> str:
    return host[4:] if host.startswith("www.") else host


def same_site(url: str, root_host: str) -> bool:
    """True when ``url`` is on the crawled host, treating www/non-www as one site."""
    return strip_www(host_of(url)) == strip_www(root_host)


def origin_of(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, "", "", ""))


def path_and_query(url: str) -> str:
    parts = urlsplit(url)
    return (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
