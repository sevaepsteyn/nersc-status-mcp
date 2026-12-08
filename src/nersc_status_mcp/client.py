"""GET-only HTTP client for public facility status APIs, with a small TTL cache.

Read-only is enforced here: there is no method that sends anything but GET, and each facility
only accepts paths matching its own allowlist, so the server cannot be used as a general proxy.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable

import httpx

from . import __version__

USER_AGENT = f"nersc-status-mcp/{__version__} (+https://modelcontextprotocol.io)"
MAX_BYTES = 5_000_000


class UpstreamError(Exception):
    """A facility API failed, phrased so a model (or person) can act on it."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class NotFound(UpstreamError):
    pass


@dataclass
class _Entry:
    at: float
    data: Any


@dataclass
class Fetched:
    data: Any
    age_s: float  # seconds since fetched from upstream
    stale: bool  # served from cache because upstream failed


class GetClient:
    def __init__(self, base_url: str, allowed: re.Pattern, label: str, *, ttl: float, stale_max: float,
                 timeout: float, transport: httpx.AsyncBaseTransport | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.base_url = base_url
        self.label = label
        self._allowed = allowed
        self._ttl = ttl
        self._stale_max = stale_max
        self._clock = clock
        self._cache: dict[str, _Entry] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._http = httpx.AsyncClient(base_url=base_url, timeout=timeout, transport=transport,
                                       headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                                       follow_redirects=False)

    async def aclose(self) -> None:
        await self._http.aclose()

    def allowed(self, path: str) -> bool:
        return bool(self._allowed.fullmatch(path)) and ".." not in path and "//" not in path

    async def get(self, path: str) -> Fetched:
        if not self.allowed(path):
            raise UpstreamError(f"Path {path!r} is not an allowed {self.label} status path.")
        lock = self._locks.setdefault(path, asyncio.Lock())
        async with lock:  # one upstream request per path at a time; others wait for the cache
            now = self._clock()
            hit = self._cache.get(path)
            if hit and now - hit.at < self._ttl:
                return Fetched(hit.data, now - hit.at, False)
            try:
                data = await self._fetch(path)
            except NotFound:
                raise
            except UpstreamError:
                if hit and now - hit.at < self._stale_max:
                    return Fetched(hit.data, now - hit.at, True)
                raise
            self._cache[path] = _Entry(now, data)
            return Fetched(data, 0.0, False)

    async def _fetch(self, path: str) -> Any:
        body = bytearray()
        try:
            async with self._http.stream("GET", path) as r:
                status = r.status_code
                async for chunk in r.aiter_bytes():  # decoded bytes
                    body += chunk
                    if len(body) > MAX_BYTES:  # stop reading; never buffer an unbounded body
                        raise UpstreamError(f"{self.label} sent more than {MAX_BYTES} bytes for {path}; refusing.")
        except httpx.HTTPError as e:
            raise UpstreamError(f"Cannot reach {self.label} at {self.base_url}: {e.__class__.__name__}: {e}") from e
        try:
            data = json.loads(body)
        except ValueError:
            data = None
        if status == 404:
            raise NotFound(f"{self.label}: {path} not found ({_detail(data, body)})", status=404)
        if status >= 400:
            raise UpstreamError(f"{self.label} returned HTTP {status} for {path}: {_detail(data, body)}", status=status)
        if data is None:
            raise UpstreamError(f"{self.label} returned a non-JSON body for {path} (HTTP {status}).", status=status)
        return data


def _detail(data: Any, body: bytes) -> str:
    if isinstance(data, dict):
        return str(data.get("detail") or data.get("message") or data)[:200]
    if data is not None:
        return str(data)[:200]
    return body[:200].decode("utf-8", "replace")
