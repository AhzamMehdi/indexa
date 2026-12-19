import asyncio
import ipaddress

import httpx
import pytest

from indexa.net.fetcher import Fetcher, GuardedNetworkBackend
from indexa.net.safety import (
    InvalidURLError,
    SafetyPolicy,
    UnsafeTargetError,
    ip_block_reason,
    validate_url,
)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",  # cloud metadata
        "100.64.0.1",  # carrier-grade NAT
        "0.0.0.0",
        "224.0.0.1",
        "::1",
        "fe80::1",
        "fc00::1",
        "::ffff:127.0.0.1",  # IPv4-mapped loopback
        "64:ff9b::a00:1",  # NAT64 of 10.0.0.1
        "2002:7f00:1::",  # 6to4 of 127.0.0.1
    ],
)
def test_non_public_addresses_are_blocked(address):
    assert ip_block_reason(ipaddress.ip_address(address)) is not None


@pytest.mark.parametrize("address", ["93.184.215.14", "8.8.8.8", "2606:4700::1111", "64:ff9b::808:808"])
def test_public_addresses_are_allowed(address):
    assert ip_block_reason(ipaddress.ip_address(address)) is None


def test_validate_url_normalises_input():
    assert validate_url("Example.COM", assume_scheme=True) == "https://example.com/"
    assert validate_url("https://example.com:443/a?b=1#frag") == "https://example.com/a?b=1"
    assert validate_url("http://example.com:8080/") == "http://example.com:8080/"
    assert validate_url("https://bücher.example/") == "https://xn--bcher-kva.example/"


@pytest.mark.parametrize(
    "url, error",
    [
        ("ftp://example.com/", InvalidURLError),
        ("javascript:alert(1)", InvalidURLError),
        ("https://user:pass@example.com/", InvalidURLError),
        ("https://example.com@evil.test/", InvalidURLError),
        ("https://example.com:99999/", InvalidURLError),
        ("", InvalidURLError),
        ("https://exa\nmple.com/", InvalidURLError),
        ("http://127.0.0.1/", UnsafeTargetError),
        ("http://[::1]/", UnsafeTargetError),
        ("http://169.254.169.254/latest/meta-data/", UnsafeTargetError),
        ("http://localhost/", UnsafeTargetError),
        ("http://metadata.google.internal/", UnsafeTargetError),
        ("http://printer.local/", UnsafeTargetError),
        ("http://intranet/", UnsafeTargetError),
        ("https://example.com:22/", UnsafeTargetError),
    ],
)
def test_validate_url_rejects(url, error):
    with pytest.raises(error):
        validate_url(url)


def test_allow_private_permits_local_targets():
    policy = SafetyPolicy(allow_private=True)
    assert validate_url("http://localhost:3000/", policy) == "http://localhost:3000/"
    assert validate_url("http://127.0.0.1:5000/x", policy) == "http://127.0.0.1:5000/x"


def _resolver(mapping):
    async def resolve(host, port):
        return mapping[host]

    return resolve


@pytest.mark.parametrize(
    "addresses",
    [["10.0.0.5"], ["93.184.215.14", "127.0.0.1"], ["169.254.169.254"]],
    ids=["private", "mixed public and loopback", "metadata"],
)
def test_guarded_backend_checks_resolved_addresses(addresses):
    backend = GuardedNetworkBackend(SafetyPolicy(), _resolver({"rebind.test": addresses}))
    with pytest.raises(UnsafeTargetError):
        asyncio.run(backend.connect_tcp("rebind.test", 443))


def test_guarded_backend_rejects_literal_private_ip():
    backend = GuardedNetworkBackend(SafetyPolicy())
    with pytest.raises(UnsafeTargetError):
        asyncio.run(backend.connect_tcp("127.0.0.1", 80))


def test_dns_rebinding_is_blocked_through_the_real_client_stack():
    """A host name that passes validation but resolves to loopback must not be fetched.

    This exercises Fetcher -> httpx -> GuardedTransport -> GuardedNetworkBackend,
    so it fails if a future httpx release stops using the replaced pool.
    """

    async def run():
        async with Fetcher(SafetyPolicy(), user_agent="test", resolver=_resolver({"rebind.test": ["127.0.0.1"]})) as f:
            return await f.fetch("http://rebind.test/")

    result = asyncio.run(run())
    assert result.error_kind == "unsafe_target"
    assert result.status is None


def test_redirect_to_internal_address_is_revalidated():
    def handler(request):
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})

    async def run():
        async with Fetcher(SafetyPolicy(), user_agent="test", transport=httpx.MockTransport(handler)) as f:
            return await f.fetch("https://example.test/")

    result = asyncio.run(run())
    assert result.error_kind == "unsafe_target"
    assert [hop.status for hop in result.redirects] == [302]


def test_redirect_loop_is_detected():
    def handler(request):
        target = "/b" if request.url.path == "/a" else "/a"
        return httpx.Response(301, headers={"location": target})

    async def run():
        async with Fetcher(SafetyPolicy(), user_agent="test", transport=httpx.MockTransport(handler)) as f:
            return await f.fetch("https://example.test/a")

    assert asyncio.run(run()).error_kind == "redirect_loop"


def test_body_is_truncated_at_limit():
    def handler(request):
        return httpx.Response(200, headers={"content-type": "text/html"}, content=b"x" * 5000)

    async def run():
        async with Fetcher(SafetyPolicy(), user_agent="test", transport=httpx.MockTransport(handler)) as f:
            return await f.fetch("https://example.test/", max_bytes=1000)

    result = asyncio.run(run())
    assert result.truncated and len(result.body) == 1000
