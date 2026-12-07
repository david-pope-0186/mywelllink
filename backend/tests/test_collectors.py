"""Collectors against recorded (hand-trimmed) responses. No real network."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.schema import CONTENT_MODELS
from app.schema.content import FetchLog, IngestRun, Source
from app.storage import ExcelStore
from app.storage.factory import Stores
from ingest.collect import run_collection
from ingest.collectors import CollectError, RecordingClient, collector_for
from ingest.collectors.apis import (
    CisaKevCollector, CmsProviderDataCollector, CongressCollector, FederalRegisterCollector,
    FemaCollector, OpenFdaCollector, RegulationsGovCollector, ordinal,
)
from ingest.collectors.manual import collect_manual
from ingest.collectors.web import (
    PageCollector, RssCollector, SitemapCollector, fix_link, listing_links, looks_like_article,
)
from ingest.http import PoliteClient
from ingest.raw_store import RawStore
from ingest.text import canonical_url, clean_text, page_meta, parse_any_date, redact_url
from scripts import build_workbooks

SINCE = datetime(2026, 11, 15, tzinfo=timezone.utc)


# ---- a tiny fake internet ---------------------------------------------------------------

class FakeWeb:
    def __init__(self):
        self.routes: dict[str, object] = {}
        self.requests: list[httpx.Request] = []

    def add(self, url: str, body, status: int = 200, ctype: str = "text/html"):
        self.routes[url] = (status, body, ctype)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        key = url if url in self.routes else url.split("?")[0]
        route = self.routes.get(key)
        if callable(route):
            return route(request)
        if route is None:
            return httpx.Response(404, content=b"nope")
        status, body, ctype = route
        if isinstance(body, (dict, list)):
            body, ctype = json.dumps(body).encode(), "application/json"
        if isinstance(body, str):
            body = body.encode()
        return httpx.Response(status, content=body, headers={"content-type": ctype})

    def client(self) -> RecordingClient:
        return RecordingClient(PoliteClient("TestBot/1.0", delay=0,
                                            transport=httpx.MockTransport(self.handler)))


@pytest.fixture
def web():
    return FakeWeb()


def src(**kw) -> Source:
    kw.setdefault("source_id", "SRC-0001")
    kw.setdefault("name", "Test source")
    return Source(**kw)


ARTICLE = """<html><head><title>Ignored | Site</title>
<meta property="og:title" content="Hospitals brace for site-neutral cuts">
<meta name="description" content="CMS finalizes &amp; expands site-neutral payment.">
<meta property="article:published_time" content="2026-11-20T14:00:00Z">
<link rel="canonical" href="/news/site-neutral"></head><body>x</body></html>"""


# ---- helpers ---------------------------------------------------------------------------

def test_text_helpers():
    assert clean_text("<p>Hello&nbsp;<b>world</b></p><script>x()</script>") == "Hello world"
    assert clean_text("<![CDATA[Piedmont to acquire <b>hospital</b>]]>") == "Piedmont to acquire hospital"
    assert clean_text("<![CDATA[Cut off title") == "Cut off title"
    assert canonical_url("HTTPS://Ex.org/a/?utm_source=x&id=3#top") == "https://ex.org/a?id=3"
    assert "REDACTED" in redact_url("https://api.x.gov/v1?api_key=SECRET&q=1")
    assert "SECRET" not in redact_url("https://api.x.gov/v1?api_key=SECRET&q=1")
    assert parse_any_date("11/05/2026") == datetime(2026, 11, 5, tzinfo=timezone.utc)
    assert parse_any_date("Mon, 23 Nov 2026 10:00:00 GMT").day == 23
    m = page_meta(ARTICLE, "https://news.test/x")
    assert m.title == "Hospitals brace for site-neutral cuts"
    assert m.description == "CMS finalizes & expands site-neutral payment."
    assert m.published == datetime(2026, 11, 20, 14, tzinfo=timezone.utc)
    assert m.canonical == "https://news.test/news/site-neutral"
    jsonld = '<script type="application/ld+json">{"@graph":[{"datePublished":"2026-11-18"}]}</script>'
    assert page_meta(jsonld, "https://x.test/").published.day == 18


# ---- web collectors --------------------------------------------------------------------

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>
<item><title>New rule &amp; you</title><link>https://feed.test/a?utm_source=rss</link>
 <description>&lt;p&gt;Big &lt;b&gt;news&lt;/b&gt;&lt;/p&gt;</description><category>Policy</category>
 <pubDate>Fri, 20 Nov 2026 10:00:00 GMT</pubDate></item>
<item><title>Old item</title><link>https://feed.test/old</link><pubDate>Mon, 02 Nov 2026 10:00:00 GMT</pubDate></item>
<item><title>Undated item</title><link>https://feed.test/undated</link></item>
</channel></rss>"""


def test_rss_collects_new_items_and_remembers_undated(web):
    web.add("https://feed.test/rss", RSS, ctype="application/rss+xml")
    s = src(feed_url="https://feed.test/rss", collection_method="rss")
    state: dict = {}
    items = RssCollector().collect(s, SINCE, web.client(), state)
    assert [i.title for i in items] == ["New rule & you", "Undated item"]
    assert items[0].summary == "Big news" and items[0].extra == {"feed_tags": ["Policy"]}
    again = RssCollector().collect(s, SINCE, web.client(), state)
    assert [i.title for i in again] == ["New rule & you"]   # undated one already seen


def test_rss_failure_raises(web):
    with pytest.raises(CollectError, match="404"):
        RssCollector().collect(src(feed_url="https://feed.test/missing"), SINCE, web.client(), {})


def test_sitemap_reads_new_pages_once(web):
    web.add("https://map.test/news-sitemap.xml", """<urlset>
      <url><loc>https://map.test/news/one</loc><lastmod>2026-11-20</lastmod></url>
      <url><loc>https://map.test/news/old</loc><lastmod>2026-10-01</lastmod></url>
      <url><loc>https://map.test/shop/item</loc><lastmod>2026-11-21</lastmod></url></urlset>""",
            ctype="application/xml")
    web.add("https://map.test/news/one", ARTICLE)
    s = src(homepage_url="https://map.test/news/", feed_url="https://map.test/news-sitemap.xml",
            collection_method="sitemap")
    state: dict = {}
    items = SitemapCollector().collect(s, SINCE, web.client(), state)
    assert len(items) == 1 and items[0].title.startswith("Hospitals brace")
    assert items[0].url == "https://map.test/news/site-neutral"
    assert SitemapCollector().collect(s, SINCE, web.client(), state) == []   # unchanged lastmod


LISTING = """<html><body><nav><a href="/news/">News</a><a href="/about">About us and our mission statement</a></nav>
<a href="/news/2026/hospital-margins-rise-for-third-month">Hospital margins rise for a third straight month</a>
<a href="/news/2026/new-cms-rule">CMS issues new rule on price transparency enforcement</a>
<a href="/news/report.pdf">Download the full annual workforce report (PDF)</a>
<a href="https://other.test/news/x">An external story that should be ignored here</a>
<a href="/news/tag/finance">Everything tagged finance and revenue cycle</a></body></html>"""


def test_feed_links_with_html_anchors_and_article_filter():
    base = "https://www.cms.gov/newsroom/rss"
    assert fix_link('<a href="/newsroom/press-releases/x">x</a>', base) == \
        "https://www.cms.gov/newsroom/press-releases/x"
    assert fix_link("https://www.cms.gov/%3Ca%20href%3D%22/newsroom/y%22%3E", base) == \
        "https://www.cms.gov/newsroom/y"
    assert fix_link("/plain/path", base) == "https://www.cms.gov/plain/path"
    assert looks_like_article("Hospitals brace for site-neutral cuts | Example", "https://x.test/news/a")
    assert not looks_like_article("News | CHAI", "https://x.test/news")
    assert not looks_like_article("Steve Meth", "https://x.test/about/steve")
    assert not looks_like_article("Meet our new chief medical officer today",
                                  "https://x.test/people/jane-doe")


def test_listing_links_keep_headlines_in_section():
    links = dict(listing_links(LISTING, "https://site.test/news/"))
    assert set(links) == {"https://site.test/news/2026/hospital-margins-rise-for-third-month",
                          "https://site.test/news/2026/new-cms-rule",
                          "https://site.test/news/report.pdf"}


def test_page_collector_only_opens_new_links(web):
    web.add("https://site.test/news/", LISTING)
    web.add("https://site.test/news/2026/hospital-margins-rise-for-third-month", ARTICLE)
    web.add("https://site.test/news/2026/new-cms-rule",
            ARTICLE.replace("2026-11-20", "2026-10-01"))   # too old -> skipped
    s = src(homepage_url="https://site.test/news/", collection_method="page")
    state: dict = {}
    items = PageCollector().collect(s, SINCE, web.client(), state)
    assert sorted(i.title for i in items) == ["Download the full annual workforce report (PDF)",
                                             "Hospitals brace for site-neutral cuts"]
    assert PageCollector().collect(s, SINCE, web.client(), state) == []


# ---- API collectors --------------------------------------------------------------------

def test_federal_register_paging_and_fields(web):
    page2 = "https://www.federalregister.gov/api/v1/documents.json?page=2"

    def fr(request):
        q = parse_qs(urlsplit(str(request.url)).query)
        if q.get("page") == ["2"]:
            return httpx.Response(200, json={"results": [{"title": "Notice B", "type": "Notice",
                                                          "html_url": "https://fr.test/b",
                                                          "publication_date": "2026-11-16"}]})
        assert q["conditions[publication_date][gte]"] == ["2026-11-15"]
        assert "comments_close_on" in q["fields[]"]
        return httpx.Response(200, json={"next_page_url": page2, "results": [{
            "title": "Medicare Program; CY 2027 Payment Policies", "type": "Proposed Rule",
            "abstract": "This proposed rule updates <i>payment</i> rates.",
            "html_url": "https://fr.test/a", "publication_date": "2026-11-20",
            "comments_close_on": "2027-01-10", "docket_ids": ["CMS-2026-0001"],
            "agencies": [{"name": "Centers for Medicare & Medicaid Services"}],
            "document_number": "2026-12345"}]})

    web.routes["https://www.federalregister.gov/api/v1/documents.json"] = fr
    s = src(collection_method="api", api_endpoint="https://www.federalregister.gov/api/v1/documents.json"
            "?per_page=20&order=newest&conditions[agencies][]=centers-for-medicare-medicaid-services")
    items = FederalRegisterCollector().collect(s, SINCE, web.client(), {})
    assert [i.title for i in items] == ["Medicare Program; CY 2027 Payment Policies", "Notice B"]
    a = items[0]
    assert a.type_hint == "Regulation - proposed rule" and a.summary == "This proposed rule updates payment rates."
    assert a.extra["comment_deadline"] == "2027-01-10" and a.extra["docket_ids"] == ["CMS-2026-0001"]
    assert items[1].type_hint is None


def test_regulations_gov(web, monkeypatch):
    monkeypatch.delenv("REGULATIONS_GOV_API_KEY", raising=False)

    def reg(request):
        q = parse_qs(urlsplit(str(request.url)).query)
        assert q["api_key"] == ["DEMO_KEY"] and q["filter[postedDate][ge]"] == ["2026-11-15"]
        return httpx.Response(200, json={"meta": {"hasNextPage": False}, "data": [{
            "id": "CMS-2026-0001-0001", "attributes": {
                "title": "CY 2027 OPPS proposed rule", "documentType": "Proposed Rule",
                "postedDate": "2026-11-18T05:00:00Z", "commentEndDate": "2027-01-10T04:59:59Z",
                "docketId": "CMS-2026-0001", "agencyId": "CMS", "openForComment": True}}]})

    web.routes["https://api.regulations.gov/v4/documents"] = reg
    s = src(collection_method="api", api_endpoint="https://api.regulations.gov/v4/documents"
            "?filter[agencyId]=CMS&api_key={REGULATIONS_GOV_API_KEY}")
    rc = web.client()
    [item] = RegulationsGovCollector().collect(s, SINCE, rc, {})
    assert item.url == "https://www.regulations.gov/document/CMS-2026-0001-0001"
    assert item.extra["comment_deadline"] == "2027-01-10" and item.extra["open_for_comment"]
    assert "DEMO_KEY" not in rc.fetches[0].url   # keys never reach the FetchLog


def test_congress_health_filter_and_paging(web, monkeypatch):
    monkeypatch.setenv("CONGRESS_GOV_API_KEY", "K")
    nxt = "https://api.congress.gov/v3/bill?offset=250&limit=250&format=json"

    def bills(request):
        q = parse_qs(urlsplit(str(request.url)).query)
        assert q["api_key"] == ["K"]
        if q.get("offset") == ["250"]:
            return httpx.Response(200, json={"bills": [{"congress": 119, "type": "S", "number": "9",
                                                        "title": "Rural Hospital Support Act",
                                                        "updateDate": "2026-11-21"}]})
        return httpx.Response(200, json={"pagination": {"next": nxt}, "bills": [
            {"congress": 119, "type": "HR", "number": "1234", "title": "Medicare Telehealth Extension Act",
             "updateDate": "2026-11-20", "latestAction": {"actionDate": "2026-11-19", "text": "Referred to committee."}},
            {"congress": 119, "type": "HR", "number": "99", "title": "Highway Funding Act",
             "updateDate": "2026-11-20"}]})

    web.routes["https://api.congress.gov/v3/bill"] = bills
    s = src(collection_method="api", api_endpoint="https://api.congress.gov/v3/bill?format=json"
            "&api_key={CONGRESS_GOV_API_KEY}")
    items = CongressCollector().collect(s, SINCE, web.client(), {})
    assert [i.title for i in items] == ["HR 1234: Medicare Telehealth Extension Act",
                                        "S 9: Rural Hospital Support Act"]
    assert items[0].url == "https://www.congress.gov/bill/119th-congress/house-bill/1234"
    assert "Referred to committee" in items[0].summary
    assert [ordinal(n) for n in (1, 2, 3, 11, 12, 21, 119)] == ["1st", "2nd", "3rd", "11th", "12th", "21st", "119th"]


def test_openfda_recalls_no_matches_and_fallback(web):
    web.add("https://api.fda.gov/drug/enforcement.json", {"results": [{
        "recall_number": "D-0100-2027", "classification": "Class II", "report_date": "20261118",
        "product_description": "Heparin Sodium Injection 1,000 units/mL",
        "reason_for_recall": "Lack of sterility assurance", "recalling_firm": "Example Pharma",
        "status": "Ongoing"}]})
    web.add("https://api.fda.gov/device/recall.json", {"error": "NOT_FOUND"}, status=404)
    drug = src(collection_method="api", api_date_path="results.0.report_date",
               api_endpoint="https://api.fda.gov/drug/enforcement.json?sort=report_date:desc&limit=5")
    [item] = OpenFdaCollector().collect(drug, SINCE, web.client(), {})
    assert item.title == "Drug recall (Class II): Heparin Sodium Injection 1,000 units/mL"
    assert item.published_at == datetime(2026, 11, 18, tzinfo=timezone.utc)
    device = src(collection_method="api", api_date_path="results.0.event_date_posted",
                 api_endpoint="https://api.fda.gov/device/recall.json?limit=5")
    assert OpenFdaCollector().collect(device, SINCE, web.client(), {}) == []

    def shortages(request):
        if "search" in str(request.url):
            return httpx.Response(400, json={"error": "bad search"})
        return httpx.Response(200, json={"results": [
            {"generic_name": "Amoxicillin", "status": "Current", "update_date": "11/20/2026"},
            {"generic_name": "Old drug", "status": "Resolved", "update_date": "01/02/2026"}]})
    web.routes["https://api.fda.gov/drug/shortages.json"] = shortages
    short = src(collection_method="api", api_date_path="results.0.update_date",
                homepage_url="https://fda.test/shortages",
                api_endpoint="https://api.fda.gov/drug/shortages.json?limit=5")
    [s_item] = OpenFdaCollector().collect(short, SINCE, web.client(), {})
    assert s_item.title == "Drug shortage: Amoxicillin (Current)"


def test_kev_fema_and_cms(web):
    web.add("https://www.cisa.gov/kev.json", {"vulnerabilities": [
        {"cveID": "CVE-2026-1111", "vendorProject": "Acme", "product": "PACS", "dateAdded": "2026-11-20",
         "vulnerabilityName": "Acme PACS RCE", "shortDescription": "Remote code execution.",
         "requiredAction": "Patch.", "dueDate": "2026-12-11", "knownRansomwareCampaignUse": "Known"},
        {"cveID": "CVE-2020-0001", "vendorProject": "Old", "product": "X", "dateAdded": "2020-01-01"}]})
    [kev] = CisaKevCollector().collect(src(api_endpoint="https://www.cisa.gov/kev.json"), SINCE, web.client(), {})
    assert kev.url == "https://nvd.nist.gov/vuln/detail/CVE-2026-1111" and kev.extra["ransomware_use"] == "Known"

    web.add("https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries", {"DisasterDeclarationsSummaries": [
        {"disasterNumber": 4900, "state": "FL", "declarationType": "DR", "incidentType": "Hurricane",
         "declarationTitle": "HURRICANE X", "declarationDate": "2026-11-20T00:00:00.000Z", "designatedArea": "Lee (County)"},
        {"disasterNumber": 4900, "state": "FL", "declarationType": "DR", "incidentType": "Hurricane",
         "declarationTitle": "HURRICANE X", "declarationDate": "2026-11-20T00:00:00.000Z", "designatedArea": "Collier (County)"}]})
    [fema] = FemaCollector().collect(src(api_endpoint="https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries?$top=5"),
                                     SINCE, web.client(), {})
    assert fema.title == "Major disaster declaration: HURRICANE X (FL)"
    assert "Lee (County), Collier (County)" in fema.summary
    filt = parse_qs(urlsplit(str(web.requests[-1].url)).query)["$filter"][0]
    assert filt == "declarationDate ge '2026-11-15T00:00:00.000Z'"

    web.add("https://data.cms.gov/provider-data/api/1/metastore/schemas/dataset/items", [
        {"identifier": "xubh-q36u", "title": "Hospital General Information", "modified": "2026-11-19",
         "description": "General information about hospitals."},
        {"identifier": "old1", "title": "Old", "modified": "2025-01-01"}])
    [cms] = CmsProviderDataCollector().collect(
        src(api_endpoint="https://data.cms.gov/provider-data/api/1/metastore/schemas/dataset/items"),
        SINCE, web.client(), {})
    assert cms.url == "https://data.cms.gov/provider-data/dataset/xubh-q36u"


def test_collector_dispatch():
    assert isinstance(collector_for(src(collection_method="rss", feed_url="x")), RssCollector)
    assert isinstance(collector_for(src(collection_method="api",
                                        api_endpoint="https://api.fda.gov/drug/enforcement.json")), OpenFdaCollector)
    assert collector_for(src(collection_method="api", api_endpoint="https://unknown.test/api")) is None
    assert collector_for(src(collection_method="manual")) is None


# ---- manual drop folder ---------------------------------------------------------------------

def test_manual_csv_inbox(tmp_path):
    (tmp_path / "inbox").mkdir(parents=True)
    (tmp_path / "inbox" / "week48.csv").write_text(
        "source_name,title,url,published_at,summary\n"
        "Modern Healthcare,Big system merger announced,https://mh.test/a,2026-11-20,Two systems merge.\n"
        "Nobody,Unknown source row,https://x.test/b,,\n"
        "Modern Healthcare,,not-a-url,,\n", encoding="utf-8")
    sources = [src(source_id="SRC-0099", name="Modern Healthcare")]
    res = collect_manual(tmp_path, sources)
    assert [i.title for i in res.items] == ["Big system merger announced"]
    assert res.items[0].collection_method == "manual" and res.items[0].source_id == "SRC-0099"
    assert len(res.errors) == 2
    assert not list((tmp_path / "inbox").glob("*.csv"))
    assert list((tmp_path / "done").glob("week48_*.errors.txt"))
    assert (tmp_path / "TEMPLATE.csv").exists()


# ---- the runner ------------------------------------------------------------------------

def test_run_collection_end_to_end(tmp_path, web):
    build_workbooks.main(["--out-dir", str(tmp_path), "--docs", str(tmp_path / "dd.md")])
    web.add("https://feed.test/rss", RSS, ctype="application/rss+xml")
    web.add("https://site.test/news/", LISTING)
    web.add("https://site.test/news/2026/hospital-margins-rise-for-third-month", ARTICLE)
    content = ExcelStore(tmp_path / "content.xlsx", CONTENT_MODELS, autoflush_seconds=None)
    stores = Stores(content, content)  # activity not needed here
    repo = content.repo(Source)
    repo.add({"name": "Feed", "homepage_url": "https://feed.test/", "feed_url": "https://feed.test/rss",
              "collection_method": "rss", "active": True, "check_status": "ok"})
    repo.add({"name": "Listing", "homepage_url": "https://site.test/news/", "collection_method": "page",
              "active": False, "check_status": "page_only"})
    repo.add({"name": "Broken", "homepage_url": "https://broken.test/", "feed_url": "https://broken.test/rss",
              "collection_method": "rss", "active": True, "check_status": "ok"})
    repo.add({"name": "Newsletter", "homepage_url": "https://n.test/", "collection_method": "newsletter",
              "active": False, "check_status": "manual"})
    raw = RawStore(tmp_path / "raw")
    client = PoliteClient("TestBot/1.0", delay=0, transport=httpx.MockTransport(web.handler))

    s = run_collection(stores, client, raw, lookback_days=30, progress=lambda m: None,
                       manual_root=tmp_path / "manual")
    assert (s.sources_run, s.sources_failed) == (3, 1)
    assert s.items_new == s.items_found == 2 + 3     # feed: 2 within 30 days + undated; page: 2
    run = content.repo(IngestRun).require(s.run_id)
    assert run.status == "partial" and "Broken" in run.errors
    feed = repo.first({"name": "Feed"})
    assert feed.last_success_at == run.started_at and feed.consecutive_failures == 0
    assert repo.first({"name": "Broken"}).consecutive_failures == 1
    logs = content.repo(FetchLog).list({"ingest_run_id": s.run_id})
    assert any(f.http_status == 404 for f in logs) and len(logs) >= 4
    files = list((tmp_path / "raw").glob("*/SRC-0001/*.json"))
    saved = json.loads(files[0].read_text(encoding="utf-8"))
    assert saved["source_id"] == "SRC-0001" and saved["content_hash"] and saved["retrieved_at"]

    s2 = run_collection(stores, client, raw, lookback_days=30, progress=lambda m: None)
    assert s2.items_new == 0          # nothing new since the last successful run
    assert repo.first({"name": "Broken"}).consecutive_failures == 2
    content.close()
