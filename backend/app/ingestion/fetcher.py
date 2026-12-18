"""SSRF-safe HTTP fetcher with DNS pre-validation, redirect checks, robots.txt, and size caps."""

from __future__ import annotations

import ipaddress
import socket
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpcore
import httpx

DnsResolverFn = Callable[[str, int], list[str]]
SleepFn = Callable[[float], None]

_BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata.google.internal",
        "metadata",
    }
)
_BLOCKED_HOSTNAME_SUFFIXES = (".localhost", ".local", ".internal", ".arpa")
_ALLOWED_HTTP_PORTS = frozenset({80, 443, 8080, 8443})
_CGNAT_NETWORK = ipaddress.IPv4Network("100.64.0.0/10")
_THIS_NETWORK = ipaddress.IPv4Network("0.0.0.0/8")
_TEST_NET_1 = ipaddress.IPv4Network("192.0.2.0/24")
_BENCHMARK_NET = ipaddress.IPv4Network("198.18.0.0/15")


class IngestionFetchError(Exception):
    """Base error raised by the SSRF-safe ingestion fetcher."""

    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        http_status: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.http_status = http_status
        self.retry_after_seconds = retry_after_seconds


class SSRFBlockedError(IngestionFetchError):
    """Raised when a URL, resolved IP, or redirect target violates SSRF rules."""


class FetchRobotsBlockedError(IngestionFetchError):
    """Raised when robots.txt disallows fetching the target URL."""


class FetchOversizedError(IngestionFetchError):
    """Raised when response payload exceeds configured byte limit."""


class FetchTimeoutError(IngestionFetchError):
    """Raised when HTTP connection or read times out."""


class FetchHttpError(IngestionFetchError):
    """Raised when remote server returns a non-success HTTP status."""


def is_public_ip(raw_ip: str) -> bool:
    """Return True strictly if raw_ip is a globally routable public IPv4/IPv6 address."""
    try:
        addr = ipaddress.ip_address(raw_ip.strip())
    except ValueError:
        return False

    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return is_public_ip(str(addr.ipv4_mapped))

    if (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    ):
        return False

    if isinstance(addr, ipaddress.IPv4Address):
        if (
            addr in _CGNAT_NETWORK
            or addr in _THIS_NETWORK
            or addr in _TEST_NET_1
            or addr in _BENCHMARK_NET
        ):
            return False

    return bool(addr.is_global)


def default_dns_resolver(hostname: str, port: int) -> list[str]:
    """Resolve hostname A/AAAA records using the system resolver."""
    infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if isinstance(sockaddr, tuple) and sockaddr:
            ip_val = str(sockaddr[0])
            # Strip IPv6 scope ID if present (e.g. fe80::1%eth0)
            ip_val = ip_val.split("%", 1)[0]
            if ip_val not in ips:
                ips.append(ip_val)
    return ips


def _host_matches_allowlist(hostname: str, allowed_domains: list[str]) -> bool:
    clean_host = hostname.rstrip(".").lower()
    for pattern in allowed_domains:
        clean_pattern = pattern.strip().lstrip("*.").rstrip(".").lower()
        if not clean_pattern:
            continue
        if clean_host == clean_pattern or clean_host.endswith(f".{clean_pattern}"):
            return True
    return False


def _validate_host_and_resolve_ips(
    *,
    hostname: str,
    port: int,
    allowed_domains: list[str] | None = None,
    resolver: DnsResolverFn | None = None,
) -> list[str]:
    clean_host = hostname.strip().lower().rstrip(".")
    if not clean_host:
        raise SSRFBlockedError("URL is missing a valid hostname", retryable=False)

    if clean_host in _BLOCKED_HOSTNAMES or clean_host.endswith(_BLOCKED_HOSTNAME_SUFFIXES):
        raise SSRFBlockedError(f"Blocked internal hostname: {clean_host}", retryable=False)

    if allowed_domains and not _host_matches_allowlist(clean_host, allowed_domains):
        raise SSRFBlockedError(
            f"Hostname '{clean_host}' is not in the configured domain allowlist",
            retryable=False,
        )

    try:
        ipaddress.ip_address(clean_host)
    except ValueError:
        pass
    else:
        if not is_public_ip(clean_host):
            raise SSRFBlockedError(f"Blocked non-public IP literal: {clean_host}", retryable=False)
        return [clean_host]

    dns_fn = resolver or default_dns_resolver
    try:
        resolved_ips = dns_fn(clean_host, port)
    except OSError as exc:
        raise SSRFBlockedError(
            f"DNS resolution failed for host '{clean_host}': {exc}",
            retryable=False,
        ) from exc

    if not resolved_ips:
        raise SSRFBlockedError(f"DNS returned no addresses for '{clean_host}'", retryable=False)

    for ip_str in resolved_ips:
        if not is_public_ip(ip_str):
            raise SSRFBlockedError(
                f"Resolved address '{ip_str}' for '{clean_host}' is private or prohibited",
                retryable=False,
            )

    return resolved_ips


def validate_public_http_url(
    url: str,
    *,
    allowed_domains: list[str] | None = None,
    resolver: DnsResolverFn | None = None,
    allowed_ports: frozenset[int] = _ALLOWED_HTTP_PORTS,
) -> tuple[str, str, int, list[str]]:
    """Validate URL scheme, port, host, optional allowlist, and resolved DNS IPs (fail-closed)."""
    if not url or not isinstance(url, str):
        raise SSRFBlockedError("URL must be a non-empty string", retryable=False)

    cleaned = url.strip()
    if len(cleaned) > 2048:
        raise SSRFBlockedError("URL exceeds maximum length", retryable=False)

    parts = urlsplit(cleaned)
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise SSRFBlockedError(f"Disallowed URL scheme: {scheme or 'missing'}", retryable=False)

    if parts.username or parts.password:
        raise SSRFBlockedError("Embedded URL credentials are prohibited", retryable=False)

    hostname = (parts.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise SSRFBlockedError("URL is missing a valid hostname", retryable=False)

    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise SSRFBlockedError("Invalid URL port", retryable=False) from exc

    if allowed_ports and port not in allowed_ports:
        raise SSRFBlockedError(f"Disallowed target port: {port}", retryable=False)

    resolved_ips = _validate_host_and_resolve_ips(
        hostname=hostname,
        port=port,
        allowed_domains=allowed_domains,
        resolver=resolver,
    )
    return cleaned, hostname, port, resolved_ips


class _SSRFPinnedNetworkBackend(httpcore.SyncBackend):
    """Connects strictly to SSRF-validated IP literals while preserving TLS SNI hostnames."""

    def __init__(
        self,
        *,
        allowed_domains: list[str] | None = None,
        resolver: DnsResolverFn | None = None,
    ) -> None:
        self._allowed_domains = allowed_domains or []
        self._resolver = resolver

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.NetworkStream:
        if port not in _ALLOWED_HTTP_PORTS:
            raise SSRFBlockedError(f"Disallowed target port: {port}", retryable=False)

        resolved_ips = _validate_host_and_resolve_ips(
            hostname=host,
            port=port,
            allowed_domains=self._allowed_domains,
            resolver=self._resolver,
        )
        last_exc: Exception | None = None
        for target_ip in resolved_ips:
            try:
                return super().connect_tcp(
                    host=target_ip,
                    port=port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout, OSError) as exc:
                last_exc = exc
        assert last_exc is not None
        raise last_exc


class _SSRFPinnedHTTPTransport(httpx.HTTPTransport):
    """HTTPTransport bound at construction to an SSRF-pinned httpcore ConnectionPool."""

    def __init__(
        self,
        *,
        allowed_domains: list[str] | None = None,
        resolver: DnsResolverFn | None = None,
    ) -> None:
        super().__init__(trust_env=False)
        default_pool = getattr(self, "_pool", None)
        ssl_context = getattr(default_pool, "_ssl_context", None)
        max_connections = getattr(default_pool, "_max_connections", 100)
        max_keepalive_connections = getattr(default_pool, "_max_keepalive_connections", 20)
        keepalive_expiry = getattr(default_pool, "_keepalive_expiry", 5.0)
        if default_pool is not None:
            default_pool.close()

        pinned_backend = _SSRFPinnedNetworkBackend(
            allowed_domains=allowed_domains,
            resolver=resolver,
        )
        self._pool = httpcore.ConnectionPool(
            ssl_context=ssl_context,
            max_connections=max_connections,
            max_keepalive_connections=max_keepalive_connections,
            keepalive_expiry=keepalive_expiry,
            network_backend=pinned_backend,
        )
        if not isinstance(getattr(self._pool, "_network_backend", None), _SSRFPinnedNetworkBackend):
            raise RuntimeError(
                "Failed to install _SSRFPinnedNetworkBackend on httpcore ConnectionPool"
            )


@dataclass(frozen=True, slots=True)
class FetchResult:
    """Validated HTTP response payload returned by SafeFetcher."""

    final_url: str
    status_code: int
    content_type: str | None
    body_text: str
    etag: str | None
    last_modified: str | None
    not_modified: bool = False
    retry_count: int = 0


class SafeFetcher:
    """SSRF-safe HTTP fetcher enforcing IP pinning, redirects, byte caps, and robots.txt.

    Connect-time IP pinning validates resolved DNS records immediately inside the custom
    httpcore SyncBackend before opening a socket (while preserving TLS SNI hostnames and
    disabling ambient proxy inheritance via trust_env=False). Production deployments should
    still pair this with OS/network-layer egress rules and `allowed_domains`.
    """

    def __init__(
        self,
        *,
        user_agent: str = "DeadlineXBot/0.1 (+https://deadlinex.local)",
        connect_timeout: float = 5.0,
        read_timeout: float = 10.0,
        max_redirects: int = 3,
        max_response_bytes: int = 4_000_000,
        max_retries: int = 2,
        allowed_domains: list[str] | None = None,
        resolver: DnsResolverFn | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: SleepFn | None = None,
    ) -> None:
        self.user_agent = user_agent
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.max_redirects = max_redirects
        self.max_response_bytes = max_response_bytes
        self.max_retries = max_retries
        self.allowed_domains = allowed_domains or []
        self.resolver = resolver
        self.transport = transport
        self._sleep = sleep_fn or time.sleep
        self._robots_cache: dict[str, tuple[float, RobotFileParser | None]] = {}

    def _build_client(self) -> httpx.Client:
        timeout = httpx.Timeout(
            timeout=self.connect_timeout + self.read_timeout,
            connect=self.connect_timeout,
            read=self.read_timeout,
        )
        transport = self.transport
        if transport is None:
            transport = _SSRFPinnedHTTPTransport(
                allowed_domains=self.allowed_domains,
                resolver=self.resolver,
            )
            pool = getattr(transport, "_pool", None)
            if not isinstance(getattr(pool, "_network_backend", None), _SSRFPinnedNetworkBackend):
                raise RuntimeError(
                    "SafeFetcher real transport failed to install _SSRFPinnedNetworkBackend"
                )
        return httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            transport=transport,
            trust_env=False,
            headers={"User-Agent": self.user_agent},
        )

    def _single_get_with_redirects(
        self,
        client: httpx.Client,
        url: str,
        *,
        extra_headers: dict[str, str] | None = None,
        respect_robots: bool = False,
    ) -> FetchResult:
        current_url = url
        visited: set[str] = set()

        for hop in range(self.max_redirects + 1):
            validated_url, _host, _port, _ips = validate_public_http_url(
                current_url,
                allowed_domains=self.allowed_domains,
                resolver=self.resolver,
            )
            if validated_url in visited:
                raise SSRFBlockedError("Redirect loop detected", retryable=False)
            visited.add(validated_url)

            if respect_robots and not self.check_robots_allowed(validated_url):
                raise FetchRobotsBlockedError(f"Fetch disallowed by robots.txt for {validated_url}")

            req_headers = {"User-Agent": self.user_agent}
            if extra_headers and hop == 0:
                req_headers.update(extra_headers)

            with client.stream("GET", validated_url, headers=req_headers) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("Location")
                    if not location:
                        raise FetchHttpError(
                            f"Redirect response {response.status_code} missing Location header",
                            retryable=False,
                            http_status=response.status_code,
                        )
                    if hop >= self.max_redirects:
                        raise FetchHttpError(
                            f"Exceeded maximum redirects ({self.max_redirects})",
                            retryable=False,
                            http_status=response.status_code,
                        )
                    current_url = urljoin(validated_url, location.strip())
                    continue

                if response.status_code == 304:
                    return FetchResult(
                        final_url=validated_url,
                        status_code=304,
                        content_type=response.headers.get("Content-Type"),
                        body_text="",
                        etag=response.headers.get("ETag"),
                        last_modified=response.headers.get("Last-Modified"),
                        not_modified=True,
                    )

                if response.status_code == 429 or 500 <= response.status_code <= 599:
                    raw_retry_after = (response.headers.get("Retry-After") or "").strip()
                    retry_after_val: float | None = None
                    if raw_retry_after.isdigit():
                        retry_after_val = float(min(max(int(raw_retry_after), 1), 10))
                    raise FetchHttpError(
                        f"Upstream returned transient HTTP {response.status_code}",
                        retryable=True,
                        http_status=response.status_code,
                        retry_after_seconds=retry_after_val,
                    )
                if response.status_code >= 400:
                    raise FetchHttpError(
                        f"Upstream returned HTTP {response.status_code}",
                        retryable=False,
                        http_status=response.status_code,
                    )

                raw_length = response.headers.get("Content-Length")
                if raw_length is not None:
                    try:
                        if int(raw_length) > self.max_response_bytes:
                            raise FetchOversizedError(
                                f"Response Content-Length {raw_length} exceeds limit "
                                f"{self.max_response_bytes}",
                                retryable=False,
                                http_status=response.status_code,
                            )
                    except ValueError:
                        pass

                chunks: list[bytes] = []
                total_bytes = 0
                for chunk in response.iter_bytes():
                    total_bytes += len(chunk)
                    if total_bytes > self.max_response_bytes:
                        raise FetchOversizedError(
                            f"Response body exceeded maximum {self.max_response_bytes} bytes",
                            retryable=False,
                            http_status=response.status_code,
                        )
                    chunks.append(chunk)

                encoding = response.encoding or "utf-8"
                body_text = b"".join(chunks).decode(encoding, errors="replace")
                return FetchResult(
                    final_url=validated_url,
                    status_code=response.status_code,
                    content_type=response.headers.get("Content-Type"),
                    body_text=body_text,
                    etag=response.headers.get("ETag"),
                    last_modified=response.headers.get("Last-Modified"),
                )

        raise FetchHttpError("Exceeded maximum redirects", retryable=False)

    def check_robots_allowed(self, url: str) -> bool:
        """Check robots.txt for the target URL with 24-hour per-origin caching."""
        validated_url, _host, _port, _ips = validate_public_http_url(
            url,
            allowed_domains=self.allowed_domains,
            resolver=self.resolver,
        )
        parts = urlsplit(validated_url)
        origin = f"{parts.scheme}://{parts.netloc}"
        now = time.monotonic()
        cached = self._robots_cache.get(origin)
        if cached is not None and (now - cached[0]) < 86400:
            parser = cached[1]
            return True if parser is None else parser.can_fetch(self.user_agent, validated_url)

        robots_url = f"{origin}/robots.txt"
        parser_obj: RobotFileParser | None = None
        try:
            with self._build_client() as client:
                robots_res = self._single_get_with_redirects(
                    client,
                    robots_url,
                    respect_robots=False,
                )
            if robots_res.status_code < 400 and robots_res.body_text.strip():
                rp = RobotFileParser()
                try:
                    rp.parse(robots_res.body_text.splitlines())
                    parser_obj = rp
                except Exception:
                    # Unparseable-but-200 robots.txt defaults to allow-all and caches safely.
                    parser_obj = None
        except SSRFBlockedError:
            raise
        except IngestionFetchError as exc:
            if exc.http_status in {404, 410}:
                self._robots_cache[origin] = (now, None)
                return True
            # 401/403 and transient 5xx/429/timeout failures fail closed without allow-all caching.
            return False
        except httpx.HTTPError:
            return False

        self._robots_cache[origin] = (now, parser_obj)
        return True if parser_obj is None else parser_obj.can_fetch(self.user_agent, validated_url)

    def fetch(
        self,
        url: str,
        *,
        respect_robots: bool = True,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> FetchResult:
        """Fetch URL safely with SSRF checks, optional robots.txt enforcement, and retries."""
        extra_headers: dict[str, str] = {}
        if etag:
            extra_headers["If-None-Match"] = etag
        if last_modified:
            extra_headers["If-Modified-Since"] = last_modified

        attempt = 0
        while True:
            try:
                with self._build_client() as client:
                    result = self._single_get_with_redirects(
                        client,
                        url,
                        extra_headers=extra_headers or None,
                        respect_robots=respect_robots,
                    )
                    return FetchResult(
                        final_url=result.final_url,
                        status_code=result.status_code,
                        content_type=result.content_type,
                        body_text=result.body_text,
                        etag=result.etag,
                        last_modified=result.last_modified,
                        not_modified=result.not_modified,
                        retry_count=attempt,
                    )
            except (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError) as exc:
                err: IngestionFetchError = FetchTimeoutError(
                    f"HTTP timeout or transport error fetching {url}: {exc}",
                    retryable=True,
                )
            except IngestionFetchError as exc:
                err = exc

            if not err.retryable or attempt >= self.max_retries:
                raise err

            attempt += 1
            delay = (
                err.retry_after_seconds
                if err.retry_after_seconds is not None
                else min(2.0**attempt, 8.0)
            )
            self._sleep(delay)
