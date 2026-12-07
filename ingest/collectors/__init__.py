"""Pick the right collector for a source."""

from __future__ import annotations

from urllib.parse import urlsplit

from app.schema.content import Source

from .apis import (
    CisaKevCollector, CmsProviderDataCollector, CongressCollector, FederalRegisterCollector,
    FemaCollector, OpenFdaCollector, RegulationsGovCollector,
)
from .base import CollectError, Collector, RawItem, RecordingClient
from .web import PageCollector, RssCollector, SitemapCollector

API_COLLECTORS: dict[str, type[Collector]] = {
    "www.federalregister.gov": FederalRegisterCollector,
    "api.regulations.gov": RegulationsGovCollector,
    "api.congress.gov": CongressCollector,
    "api.fda.gov": OpenFdaCollector,
    "www.cisa.gov": CisaKevCollector,
    "www.fema.gov": FemaCollector,
    "data.cms.gov": CmsProviderDataCollector,
}

METHOD_COLLECTORS: dict[str, type[Collector]] = {
    "rss": RssCollector,
    "sitemap": SitemapCollector,
    "page": PageCollector,
}


def collector_for(source: Source) -> Collector | None:
    """None means the source is collected by hand (manual, newsletter, unknown API)."""
    if source.collection_method == "api" and source.api_endpoint:
        cls = API_COLLECTORS.get(urlsplit(source.api_endpoint).netloc.lower())
        return cls() if cls else None
    cls = METHOD_COLLECTORS.get(source.collection_method or "")
    return cls() if cls else None


__all__ = ["CollectError", "Collector", "RawItem", "RecordingClient", "collector_for"]
