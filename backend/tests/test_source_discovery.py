"""Source checker against a fake web (no real network), plus saving and the report."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from app.schema import CONTENT_MODELS
from app.schema.content import Source, Topic
from app.storage import ExcelStore
from ingest.http import PoliteClient
from ingest.source_check import SeedSource, SourceChecker, dig, fill_keys, parse_date, rate_per_week
from ingest.source_registry import (
    GOV_LICENCE, OTHER_LICENCE, coverage_report, retire_missing, save_results,
)
from scripts import build_workbooks

NOW = datetime(2026, 11, 29, tzinfo=timezone.utc)

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Fake News</title>
<item><title>a</title><link>https://feeds.test/a</link><pubDate>Mon, 09 Nov 2026 10:00:00 GMT</pubDate></item>
<item><title>b</title><link>https://feeds.test/b</link><pubDate>Mon, 16 Nov 2026 10:00:00 GMT</pubDate></item>
<item><title>c</title><link>https://feeds.test/c</link><pubDate>Mon, 23 Nov 2026 10:00:00 GMT</pubDate></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Listed</title>
<entry><title>x</title><updated>2026-11-27T08:00:00Z</updated></entry></feed>"""

SITEMAP_INDEX = b"""<sitemapindex><sitemap><loc>https://map.test/pages-sitemap.xml</loc></sitemap>
<sitemap><loc>https://map.test/news-sitemap.xml</loc></sitemap></sitemapindex>"""

NEWS_SITEMAP = b"""<urlset>
<url><loc>https://map.test/section/one</loc><lastmod>2026-11-25</lastmod></url>
<url><loc>https://map.test/section/two</loc><lastmod>2026-11-10</lastmod></url>
<url><loc>https://map.test/other/three</loc><lastmod>2026-11-28</lastmod></url>
</urlset>"""

PAGES = {
    "https://feeds.test/": (200, b'<html><head><link rel="alternate" type="application/rss+xml" href="/news.rss"></head></html>'),
    "https://feeds.test/news.rss": (200, RSS),
    "https://listed.test/": (200, b"<html></html>"),
    "https://listed.test/feed.xml": (200, ATOM),
    "https://api.test/v1/docs?key=SECRET": (200, b'{"results":[{"publication_date":"2026-11-20"}]}'),
    "https://noindex.test/robots.txt": (200, b"User-agent: *\nDisallow: /\n"),
    "https://map.test/robots.txt": (200, b"User-agent: *\nAllow: /\nSitemap: https://map.test/sitemap.xml\n"),
    "https://map.test/section/": (200, b"<html>no feeds here</html>"),
    "https://map.test/sitemap.xml": (200, SITEMAP_INDEX),
    "https://map.test/news-sitemap.xml": (200, NEWS_SITEMAP),
    "https://plain.test/": (200, b"<html>plain</html>"),
}


@pytest.fixture
def web():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        assert request.headers["user-agent"].startswith("TestBot/")
        if request.url.host == "blocked.test":
            return httpx.Response(403, content=b"Forbidden")
        status, body = PAGES.get(url, (404, b"not here"))
        return httpx.Response(status, content=body)

    client = PoliteClient("TestBot/1.0", delay=0, transport=httpx.MockTransport(handler))
    yield SourceChecker(client, now=NOW), calls
    client.close()


def seed(name, home, **kw):
    return SeedSource(name=name, homepage_url=home, **kw)


def test_feed_found_on_home_page(web):
    checker, _ = web
    r = checker.check(seed("Feeds", "https://feeds.test/"))
    assert (r.status, r.method, r.feed_url) == ("ok", "rss", "https://feeds.test/news.rss")
    assert r.last_item_at == datetime(2026, 11, 23, 10, tzinfo=timezone.utc)
    assert r.items_per_week == 1.5  # 3 items over 14 days
    assert "home page" in r.detail


def test_listed_feed_used_first(web):
    checker, calls = web
    r = checker.check(seed("Listed", "https://listed.test/", feed_urls=["https://listed.test/feed.xml"]))
    assert (r.status, r.method) == ("ok", "rss")
    assert "https://listed.test/" not in calls  # no need to load the home page


def test_api_with_key_and_date_path(web, monkeypatch):
    checker, _ = web
    monkeypatch.setenv("FAKE_API_KEY", "SECRET")
    r = checker.check(seed("API", "https://api.test/", api_endpoint="https://api.test/v1/docs?key={FAKE_API_KEY}",
                           api_date_path="results.0.publication_date"))
    assert (r.status, r.method) == ("ok", "api")
    assert r.last_item_at == datetime(2026, 11, 20, tzinfo=timezone.utc)
    assert "SECRET" not in r.detail


def test_blocked_site_is_recorded_not_bypassed(web):
    checker, calls = web
    r = checker.check(seed("Blocked", "https://blocked.test/"))
    assert (r.status, r.method) == ("blocked", "manual")
    assert "403" in r.detail
    assert len([c for c in calls if "blocked.test" in c]) == 2  # robots.txt + home page, no retries


def test_robots_disallow_is_respected(web):
    checker, calls = web
    r = checker.check(seed("No", "https://noindex.test/", feed_urls=["https://noindex.test/feed"]))
    assert r.status == "robots_disallow" and r.robots_ok is False
    assert calls == ["https://noindex.test/robots.txt"]


def test_sitemap_limited_to_section(web):
    checker, _ = web
    r = checker.check(seed("Map", "https://map.test/section/"))
    assert (r.status, r.method) == ("ok", "sitemap")
    assert r.feed_url == "https://map.test/news-sitemap.xml"   # picked the news child sitemap
    assert r.last_item_at == datetime(2026, 11, 25, tzinfo=timezone.utc)  # /other/ ignored
    assert "2 pages" in r.detail


def test_page_only_and_not_found(web):
    checker, _ = web
    assert checker.check(seed("Plain", "https://plain.test/")).status == "page_only"
    assert checker.check(seed("Gone", "https://gone.test/x")).status == "not_found"


def test_newsletters_and_paywalls_are_not_fetched(web):
    checker, calls = web
    assert checker.check(seed("Letter", "https://letter.test/", method_hint="newsletter")).method == "newsletter"
    assert checker.check(seed("Pay", "https://pay.test/", access="paywall")).status == "manual"
    assert calls == []


def test_helpers(monkeypatch):
    assert parse_date("20261112") == datetime(2026, 11, 12, tzinfo=timezone.utc)
    assert parse_date("2026-11-12T08:00:00Z").hour == 8
    assert parse_date("October") is None
    assert dig({"a": [{"b": "x"}]}, "a.0.b") == "x" and dig({"a": []}, "a.0.b") is None
    assert rate_per_week([NOW]) is None
    monkeypatch.delenv("REGULATIONS_GOV_API_KEY", raising=False)
    assert fill_keys("https://api.regulations.gov/v4/x?api_key={REGULATIONS_GOV_API_KEY}").endswith("DEMO_KEY")
    assert fill_keys("https://other.test/?k={MISSING_KEY}").endswith("k=")


def test_save_results_and_report(tmp_path, web):
    checker, _ = web
    build_workbooks.main(["--out-dir", str(tmp_path), "--docs", str(tmp_path / "dd.md")])
    seeds = [
        seed("Feeds", "https://feeds.test/", publisher_type="trade", topics_hint="T03;T08"),
        seed("Gov API", "https://api.test/", api_endpoint="https://api.test/v1/docs?key=SECRET",
             api_date_path="results.0.publication_date", publisher_type="gov",
             authority_score=5, topics_hint="T03"),
        seed("Blocked", "https://blocked.test/", topics_hint="T03"),
        seed("Plain", "https://plain.test/", topics_hint="T03"),
    ]
    results = [checker.check(s) for s in seeds]
    with ExcelStore(tmp_path / "content.xlsx", CONTENT_MODELS, autoflush_seconds=None) as store:
        repo = store.repo(Source)
        assert save_results(results, repo) == (4, 0)
        first_ids = {s.name: s.source_id for s in repo.list()}
        assert save_results(results, repo) == (0, 4)        # re-run updates, same IDs
        assert {s.name: s.source_id for s in repo.list()} == first_ids
        feeds = repo.first({"name": "Feeds"})
        assert feeds.active and feeds.collection_method == "rss" and feeds.licence == OTHER_LICENCE
        blocked = repo.first({"name": "Blocked"})
        assert not blocked.active and blocked.check_status == "blocked"
        # .test is not .gov, so a "gov" publisher on a non-.gov host is not assumed public domain
        assert repo.first({"name": "Gov API"}).licence == OTHER_LICENCE != GOV_LICENCE
        report = coverage_report(repo.list(), store.repo(Topic).list(), now=NOW, target_per_topic=2)
    assert "**4** sources in the registry" in report
    assert "**2** collectable automatically" in report
    assert "| T03 Finance & Revenue Cycle | 2 | 3 | 1 | yes |" in report
    assert "## Blocked by the site (1)" in report and "## Needs a page collector (1)" in report


def test_retired_sources_are_switched_off_not_deleted(tmp_path, web):
    checker, _ = web
    build_workbooks.main(["--out-dir", str(tmp_path), "--docs", str(tmp_path / "dd.md")])
    with ExcelStore(tmp_path / "content.xlsx", CONTENT_MODELS, autoflush_seconds=None) as store:
        repo = store.repo(Source)
        save_results([checker.check(seed("Old name", "https://feeds.test/")),
                      checker.check(seed("Kept", "https://listed.test/",
                                         feed_urls=["https://listed.test/feed.xml"]))], repo)
        assert retire_missing({"Kept"}, repo) == ["Old name"]
        assert retire_missing({"Kept"}, repo) == []          # only reported once
        old = repo.first({"name": "Old name"})
        assert old is not None and not old.active and old.check_status == "manual"
        assert repo.first({"name": "Kept"}).active


def test_report_flags_shared_feeds_and_sitemap_rates(web):
    checker, _ = web
    a = Source(source_id="SRC-0001", name="Site", homepage_url="https://x.test/", check_status="ok",
               collection_method="rss", feed_url="https://x.test/feed", topics_hint="T01")
    b = a.model_copy(update={"source_id": "SRC-0002", "name": "Site events",
                             "homepage_url": "https://x.test/events"})
    c = Source(source_id="SRC-0003", name="Mapped", homepage_url="https://m.test/", check_status="ok",
               collection_method="sitemap", feed_url="https://m.test/s.xml", items_per_week=12.5)
    report = coverage_report([a, b, c], [], now=NOW)
    assert "## Sources sharing one feed (1)" in report
    assert "https://x.test/feed: Site, Site events" in report
    assert "| sitemap | ~12.5 |" in report
