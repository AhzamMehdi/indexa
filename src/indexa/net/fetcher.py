"""HTTP fetching with SSRF protection, redirect re-validation and size limits."""

from __future__ import annotations

import asyncio
import socket
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import urljoin

import httpcore
import httpx

from indexa.net.safety import (
    InvalidURLError,
    SafetyPolicy,
    UnsafeTargetError,
    parse_ip,
    validate_url,
)

Resolver = Callable[[str, int], Awaitable[list[str]]]

REDIRECT_STATUSES = {301, 302, 303, 307, 308}
DEFAULT_MAX_BYTES = 5 * 1024 * 1024


async def system_resolver(host: str, port: int) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    seen: list[str] = []
    for info in infos:
        address = str(info[4][0])
        if address not in seen:
            seen.append(address)
    return seen


class GuardedNetworkBackend(httpcore.AsyncNetworkBackend):
    """Resolves host names itself and only connects to permitted addresses.

    Every resolved address must pass the policy: a host that resolves to a
    mix of public and private addresses is rejected outright. The socket is
    then opened to the checked IP, so the answer that was validated is the one
    that is used. TLS still verifies the certificate against the original host
    name, because httpcore passes it separately as ``server_hostname``.
    """

    def __init__(self, policy: SafetyPolicy, resolver: Resolver | None = None, dns_timeout: float = 10.0):
        from httpcore._backends.auto import AutoBackend

        self._inner = AutoBackend()
        self._policy = policy
        self._resolver = resolver or system_resolver
        self._dns_timeout = dns_timeout

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        self._policy.check_port(port)
        literal = parse_ip(host)
        if literal is not None:
            addresses = [str(literal)]
        else:
            try:
                addresses = await asyncio.wait_for(self._resolver(host, port), self._dns_timeout)
            except (OSError, asyncio.TimeoutError) as exc:
                raise httpcore.ConnectError(f"could not resolve {host}: {exc}") from exc
        if not addresses:
            raise httpcore.ConnectError(f"could not resolve {host}")
        for address in addresses:
            ip = parse_ip(address)
            if ip is None:
                raise UnsafeTargetError(f"{host} resolved to an unparseable address {address!r}")
            self._policy.check_ip(ip)

        last_error: Exception | None = None
        for address in addresses:
            try:
                return await self._inner.connect_tcp(
                    address, port, timeout=timeout, local_address=local_address, socket_options=socket_options
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                last_error = exc
        assert last_error is not None
        raise last_error

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise UnsafeTargetError("unix sockets are not allowed")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class GuardedTransport(httpx.AsyncHTTPTransport):
    """httpx transport whose connection pool uses :class:`GuardedNetworkBackend`.

    httpx does not expose the network backend, so the pool is rebuilt with it.
    ``tests/test_safety.py`` checks that the guard is reached through a real
    client, which catches a future httpx release that changes this internal.
    """

    def __init__(self, policy: SafetyPolicy, resolver: Resolver | None = None, max_connections: int = 10):
        super().__init__(trust_env=False, retries=0)
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=httpx.create_ssl_context(trust_env=False),
            max_connections=max_connections,
            max_keepalive_connections=max_connections,
            keepalive_expiry=5.0,
            http1=True,
            http2=False,
            network_backend=GuardedNetworkBackend(policy, resolver),
        )


@dataclass
class RedirectHop:
    url: str
    status: int


@dataclass
class FetchResult:
    url: str
    final_url: str
    status: int | None = None
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    redirects: list[RedirectHop] = field(default_factory=list)
    elapsed_ms: int = 0
    truncated: bool = False
    error: str | None = None
    error_kind: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.status is not None and 200 <= self.status < 300

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "").split(";")[0].strip().lower()

    @property
    def charset(self) -> str | None:
        for part in self.headers.get("content-type", "").split(";")[1:]:
            key, _, value = part.partition("=")
            if key.strip().lower() == "charset" and value.strip():
                return value.strip().strip("'\"")
        return None

    @property
    def is_html(self) -> bool:
        return self.content_type in ("text/html", "application/xhtml+xml")

    def text(self) -> str:
        encoding = self.charset or "utf-8"
        try:
            return self.body.decode(encoding, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")


def _headers_dict(headers: httpx.Headers) -> dict[str, str]:
    merged: dict[str, str] = {}
    for key, value in headers.multi_items():
        key = key.lower()
        merged[key] = f"{merged[key]}, {value}" if key in merged else value
    return merged


class Fetcher:
    """Fetches URLs within a safety policy and a concurrency limit.

    Redirects are followed manually so that each hop is validated before it is
    requested. ``body_types`` limits which content types have their bodies
    downloaded; other responses keep only their status and headers.
    """

    def __init__(
        self,
        policy: SafetyPolicy,
        *,
        user_agent: str,
        timeout: float = 15.0,
        max_redirects: int = 5,
        concurrency: int = 4,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver | None = None,
    ):
        self.policy = policy
        self.max_redirects = max_redirects
        self._semaphore = asyncio.Semaphore(max(1, concurrency))
        self._client = httpx.AsyncClient(
            transport=transport or GuardedTransport(policy, resolver, max_connections=max(1, concurrency) * 2),
            timeout=httpx.Timeout(timeout),
            follow_redirects=False,
            trust_env=False,
            headers={
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,text/plain;q=0.8,*/*;q=0.5",
            },
        )

    async def __aenter__(self) -> "Fetcher":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def fetch(
        self,
        url: str,
        *,
        max_bytes: int = DEFAULT_MAX_BYTES,
        follow_redirects: bool = True,
        body_types: Callable[[str], bool] | None = None,
    ) -> FetchResult:
        started = time.perf_counter()
        result = FetchResult(url=url, final_url=url)
        current = url
        visited = {url}
        try:
            for _ in range(self.max_redirects + 1):
                current = validate_url(current, self.policy)
                result.final_url = current
                async with self._semaphore:
                    request = self._client.build_request("GET", current)
                    response = await self._client.send(request, stream=True)
                    try:
                        status = response.status_code
                        location = response.headers.get("location")
                        if follow_redirects and status in REDIRECT_STATUSES and location:
                            next_url = urljoin(current, location.strip()).split("#", 1)[0]
                            result.redirects.append(RedirectHop(current, status))
                            if next_url in visited:
                                result.status = status
                                result.headers = _headers_dict(response.headers)
                                result.error, result.error_kind = f"redirect loop at {next_url}", "redirect_loop"
                                return result
                            visited.add(next_url)
                            current = next_url
                            continue
                        result.status = status
                        result.headers = _headers_dict(response.headers)
                        wanted = body_types is None or body_types(result.content_type)
                        if wanted:
                            result.body, result.truncated = await _read_limited(response, max_bytes)
                        return result
                    finally:
                        await response.aclose()
            result.error = f"more than {self.max_redirects} redirects"
            result.error_kind = "too_many_redirects"
            return result
        except UnsafeTargetError as exc:
            result.error, result.error_kind = str(exc), "unsafe_target"
        except InvalidURLError as exc:
            result.error, result.error_kind = str(exc), "invalid_url"
        except httpx.TimeoutException:
            result.error, result.error_kind = "request timed out", "timeout"
        except httpx.ConnectError as exc:
            result.error, result.error_kind = f"connection failed: {exc}" if str(exc) else "connection failed", "connect_error"
        except httpx.HTTPError as exc:
            result.error, result.error_kind = f"HTTP error: {exc.__class__.__name__}", "http_error"
        finally:
            result.elapsed_ms = int((time.perf_counter() - started) * 1000)
        return result


async def _read_limited(response: httpx.Response, max_bytes: int) -> tuple[bytes, bool]:
    """Read a decoded body, stopping at ``max_bytes`` (also bounds decompression)."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in response.aiter_bytes():
        remaining = max_bytes - size
        if len(chunk) > remaining:
            chunks.append(chunk[:remaining])
            return b"".join(chunks), True
        chunks.append(chunk)
        size += len(chunk)
    return b"".join(chunks), False
