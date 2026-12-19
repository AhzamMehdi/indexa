"""Target validation: which URLs and IP addresses the crawler may contact.

Two layers protect against SSRF:

1. :func:`validate_url` runs before every request and every redirect hop. It
   rejects bad schemes, embedded credentials, disallowed ports, internal host
   names and literal non-public IP addresses.
2. :class:`indexa.net.fetcher.GuardedNetworkBackend` re-checks the resolved
   IP address at connect time, in the same step that opens the socket, so a
   DNS answer that changes between validation and connection (DNS rebinding)
   cannot reach an internal address.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address

DEFAULT_ALLOWED_PORTS: frozenset[int] = frozenset({80, 443, 8080, 8443})
MAX_URL_LENGTH = 2048

# Host names that always refer to private infrastructure. Anything else is
# checked after DNS resolution.
_INTERNAL_HOSTNAMES = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}
_INTERNAL_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa", ".localdomain")

_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_SIXTOFOUR = ipaddress.ip_network("2002::/16")
_TEREDO = ipaddress.ip_network("2001::/32")


class InvalidURLError(ValueError):
    """The input is not a usable http(s) URL."""


class UnsafeTargetError(ValueError):
    """The URL or address points somewhere the crawler must not connect to."""


@dataclass(frozen=True)
class SafetyPolicy:
    """Network safety settings.

    ``allow_private`` exists for local development (auditing
    ``http://localhost:3000``) from the CLI. Hosted deployments must leave it
    off.
    """

    allow_private: bool = False
    allowed_ports: frozenset[int] | None = DEFAULT_ALLOWED_PORTS

    def check_port(self, port: int) -> None:
        if self.allow_private or self.allowed_ports is None:
            return
        if port not in self.allowed_ports:
            allowed = ", ".join(str(p) for p in sorted(self.allowed_ports))
            raise UnsafeTargetError(f"port {port} is not allowed (allowed: {allowed})")

    def check_ip(self, ip: IPAddress) -> None:
        if self.allow_private:
            return
        reason = ip_block_reason(ip)
        if reason:
            raise UnsafeTargetError(f"address {ip} is {reason}")


def ip_block_reason(ip: IPAddress) -> str | None:
    """Return why ``ip`` is not a public internet address, or None if it is."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return ip_block_reason(ip.ipv4_mapped)
        if ip in _NAT64:
            # DNS64 resolvers synthesise these for IPv4-only hosts; judge the
            # embedded IPv4 address.
            return ip_block_reason(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
        if ip in _SIXTOFOUR or ip in _TEREDO:
            return "a tunnelling address (6to4/Teredo)"
    if ip.is_unspecified:
        return "unspecified"
    if ip.is_loopback:
        return "a loopback address"
    if ip.is_link_local:
        return "a link-local address (includes cloud metadata endpoints)"
    if ip.is_multicast:
        return "a multicast address"
    if ip.is_private:
        return "a private-network address"
    if ip.is_reserved:
        return "a reserved address"
    if not ip.is_global:
        return "not a public internet address"
    return None


def parse_ip(host: str) -> IPAddress | None:
    try:
        return ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return None


def _normalise_host(host: str) -> str:
    host = host.strip().rstrip(".").lower()
    if not host:
        raise InvalidURLError("URL has no host")
    if parse_ip(host) is not None:
        return host
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise InvalidURLError(f"invalid host name {host!r}") from exc


def validate_url(url: str, policy: SafetyPolicy | None = None, *, assume_scheme: bool = False) -> str:
    """Validate ``url`` and return it in normalised form.

    With ``assume_scheme`` a bare host such as ``example.com`` becomes
    ``https://example.com/``; use it for user input only, never for links or
    redirects found on the web.
    """
    policy = policy or SafetyPolicy()
    if not isinstance(url, str) or not url.strip():
        raise InvalidURLError("URL is empty")
    url = url.strip()
    if len(url) > MAX_URL_LENGTH:
        raise InvalidURLError(f"URL is longer than {MAX_URL_LENGTH} characters")
    if any(ch in url for ch in "\r\n\t\x00"):
        raise InvalidURLError("URL contains control characters")
    if assume_scheme and "://" not in url:
        url = "https://" + url

    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        raise InvalidURLError(f"unsupported scheme {parts.scheme!r}: only http and https are allowed")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise InvalidURLError("URLs with embedded credentials are not allowed")
    if not parts.hostname:
        raise InvalidURLError("URL has no host")
    try:
        port = parts.port
    except ValueError as exc:
        raise InvalidURLError(f"invalid port in {url!r}") from exc

    host = _normalise_host(parts.hostname)
    effective_port = port or (443 if scheme == "https" else 80)
    policy.check_port(effective_port)

    ip = parse_ip(host)
    if ip is not None:
        policy.check_ip(ip)
    elif not policy.allow_private and (host in _INTERNAL_HOSTNAMES or host.endswith(_INTERNAL_SUFFIXES)):
        raise UnsafeTargetError(f"host {host!r} refers to an internal network")
    elif "." not in host and not policy.allow_private:
        raise UnsafeTargetError(f"host {host!r} is not a fully qualified domain name")

    netloc_host = f"[{host}]" if ip is not None and ip.version == 6 else host
    default_port = 443 if scheme == "https" else 80
    netloc = netloc_host if port in (None, default_port) else f"{netloc_host}:{port}"
    return urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))
