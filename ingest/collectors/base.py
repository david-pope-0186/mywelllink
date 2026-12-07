"""What every collector shares: the RawItem it produces, the client wrapper that
records each request for the FetchLog, and the Collector interface."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.schema.content import Source

from ..http import Fetched, PoliteClient
from ..text import content_hash, redact_url


class CollectError(Exception):
    """The source could not be collected this time (counts as a failed day)."""


@dataclass
class RawItem:
    """One item exactly as the source described it, before de-duplication and
    enrichment. `summary` is the publisher's own abstract/description (cleaned)."""

    source_id: str
    title: str
    url: str
    published_at: datetime | None = None
    summary: str | None = None
    author: str | None = None
    type_hint: str | None = None          # e.g. "Regulation - final rule", "Advisory / alert"
    extra: dict[str, Any] = field(default_factory=dict)  # docket, deadlines, agency...
    collection_method: str = "rss"
    fetched_url: str | None = None        # redacted URL of the request that found it
    retrieved_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc).replace(microsecond=0))

    @property
    def content_hash(self) -> str:
        return content_hash(self.title, self.url, self.summary)

    def to_json(self) -> dict[str, Any]:
        d = asdict(self)
        for k in ("published_at", "retrieved_at"):
            d[k] = d[k].isoformat() if d[k] else None
        d["content_hash"] = self.content_hash
        return d


@dataclass
class FetchInfo:
    url: str
    started_at: datetime
    status: int
    bytes: int
    error: str


class RecordingClient:
    """Wraps the shared PoliteClient for one source and remembers every request."""

    def __init__(self, client: PoliteClient):
        self.client = client
        self.fetches: list[FetchInfo] = []

    def get(self, url: str) -> Fetched:
        started = datetime.now(timezone.utc).replace(microsecond=0)
        resp = self.client.get(url)
        self.fetches.append(FetchInfo(redact_url(url), started, resp.status, len(resp.content),
                                      resp.error or ("" if resp.ok else f"HTTP {resp.status}")))
        return resp

    def allowed(self, url: str) -> bool:
        return self.client.allowed(url)

    def sitemaps(self, url: str) -> list[str]:
        return self.client.sitemaps(url)


class Collector:
    """Subclasses implement collect(). `since` is the cut-off: only items published
    (or changed) at or after it are returned when the source gives dates. `state` is a
    small per-source dict the runner saves between runs (e.g. links already seen)."""

    method = "rss"

    def collect(self, source: Source, since: datetime, client: RecordingClient,
                state: dict[str, Any]) -> list[RawItem]:
        raise NotImplementedError

    def item(self, source: Source, **kw: Any) -> RawItem:
        kw.setdefault("collection_method", self.method)
        return RawItem(source_id=source.source_id, **kw)

    @staticmethod
    def require_ok(resp: Fetched, what: str, ok_statuses: tuple[int, ...] = ()) -> None:
        if not (resp.ok or resp.status in ok_statuses):
            raise CollectError(f"{what}: {resp.error or f'HTTP {resp.status}'}")
