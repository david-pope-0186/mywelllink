"""Polite HTTP client used by every collector.

* identifies itself honestly with the user agent from config/settings.toml
* obeys robots.txt (RFC 9309: a missing or 4xx robots.txt means allowed, 5xx means not)
* waits `delay` seconds between requests to the same host (one request at a time per host)
* caps downloads at `max_bytes`
* never tries to get around blocks, log-ins or paywalls: a 401/403/429 is recorded as is
"""

from __future__ import annotations

import ssl
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
import truststore


@dataclass
class Fetched:
    url: str              # final URL after redirects
    status: int           # HTTP status, or 0 for a network error
    content: bytes = b""
    content_type: str = ""
    error: str = ""
    truncated: bool = False

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


@dataclass
class _Host:
    lock: threading.Lock = field(default_factory=threading.Lock)
    last: float = 0.0
    robots: RobotFileParser | None = None
    robots_loaded: bool = False
    robots_disallow_all: bool = False
    sitemaps: list[str] = field(default_factory=list)


class PoliteClient:
    def __init__(self, user_agent: str, delay: float = 3.0, *, timeout: float = 20.0,
                 max_bytes: int = 5_000_000, transport: httpx.BaseTransport | None = None):
        self.user_agent = user_agent
        self.agent_token = user_agent.split("/")[0]
        self.delay = delay
        self.max_bytes = max_bytes
        # Use the operating system's certificate store (like a browser does), so sites
        # whose certificate chain certifi doesn't know still verify properly.
        verify: ssl.SSLContext | bool = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self._client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept": "*/*"},
            follow_redirects=True, timeout=timeout, transport=transport, verify=verify)
        self._hosts: dict[str, _Host] = {}
        self._hosts_lock = threading.Lock()

    def close(self) -> None:
        self._client.close()

    def _host(self, url: str) -> _Host:
        key = urlsplit(url).netloc.lower()
        with self._hosts_lock:
            return self._hosts.setdefault(key, _Host())

    def _raw_get(self, url: str, host: _Host) -> Fetched:
        with host.lock:
            wait = host.last + self.delay - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                with self._client.stream("GET", url) as resp:
                    chunks, size, truncated = [], 0, False
                    for chunk in resp.iter_bytes():
                        chunks.append(chunk)
                        size += len(chunk)
                        if size > self.max_bytes:
                            truncated = True
                            break
                    return Fetched(str(resp.url), resp.status_code, b"".join(chunks),
                                   resp.headers.get("content-type", ""), truncated=truncated)
            except httpx.HTTPError as e:
                return Fetched(url, 0, error=f"{type(e).__name__}: {e}"[:200])
            finally:
                host.last = time.monotonic()

    def _load_robots(self, url: str, host: _Host) -> None:
        if host.robots_loaded:
            return
        parts = urlsplit(url)
        resp = self._raw_get(f"{parts.scheme}://{parts.netloc}/robots.txt", host)
        host.robots_loaded = True
        if resp.ok:
            rp = RobotFileParser()
            lines = resp.text.splitlines()
            rp.parse(lines)
            host.robots = rp
            host.sitemaps = [ln.split(":", 1)[1].strip() for ln in lines
                             if ln.lower().startswith("sitemap:")]
        elif resp.status >= 500:
            host.robots_disallow_all = True

    def allowed(self, url: str) -> bool:
        host = self._host(url)
        self._load_robots(url, host)
        if host.robots_disallow_all:
            return False
        return host.robots.can_fetch(self.agent_token, url) if host.robots else True

    def sitemaps(self, url: str) -> list[str]:
        host = self._host(url)
        self._load_robots(url, host)
        return list(host.sitemaps)

    def get(self, url: str) -> Fetched:
        """GET a URL if robots.txt allows it. A network error (timeout, reset) is retried
        once; HTTP refusals such as 403 or 429 are never retried."""
        if not self.allowed(url):
            return Fetched(url, 0, error="robots.txt disallows")
        resp = self._raw_get(url, self._host(url))
        if resp.status == 0:
            resp = self._raw_get(url, self._host(url))
        return resp
