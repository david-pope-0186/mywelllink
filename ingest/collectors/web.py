"""Collectors for ordinary websites: RSS/Atom feeds, sitemaps and listing pages."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit

import feedparser

from app.schema.content import Source

from ..source_check import is_site_root, pick_child_sitemap, section_prefix, sitemap_entries
from ..text import canonical_url, clean_text, page_meta, parse_any_date
from .base import CollectError, Collector, RawItem, RecordingClient

SEEN_LIMIT = 3000  # links remembered per source


HREF_IN_LINK = re.compile(r"href\s*=\s*[\"']?([^\"'\s>]+)", re.I)
NOT_ARTICLE_PATH = re.compile(r"/(people|person|staff|team|experts?|bios?|board|leadership-team|"
                              r"directory|locations?|jobs)(/|$)", re.I)


def fix_link(link: str, base: str) -> str:
    """Some feeds put an HTML anchor in <link> (e.g. '<a href="/newsroom/x">'); pull out the href."""
    raw = unquote(link)
    if "<a" in raw.lower() or "href" in raw.lower():
        m = HREF_IN_LINK.search(raw)
        if m:
            return urljoin(base, m.group(1))
    return urljoin(base, link.strip())


def looks_like_article(title: str | None, url: str) -> bool:
    """Drop section pages, people bios and menus that sitemaps and listings include."""
    if NOT_ARTICLE_PATH.search(urlsplit(url).path):
        return False
    if not title:
        return False
    main = max(re.split(r"\s+[|–—-]\s+", title), key=len)   # "Story | Site" -> "Story"
    return len(main.split()) >= 4


def _remember(state: dict, key: str, values: list[str]) -> None:
    merged = list(dict.fromkeys(list(state.get(key, [])) + values))
    state[key] = merged[-SEEN_LIMIT:]


class RssCollector(Collector):
    method = "rss"

    def collect(self, source: Source, since: datetime, client: RecordingClient,
                state: dict[str, Any]) -> list[RawItem]:
        if not source.feed_url:
            raise CollectError("no feed_url")
        resp = client.get(source.feed_url)
        self.require_ok(resp, "feed")
        parsed = feedparser.parse(resp.content)
        if not parsed.entries and parsed.get("bozo"):
            raise CollectError("feed could not be read")
        seen = set(state.get("seen", []))
        items, links = [], []
        for e in parsed.entries:
            link = e.get("link")
            title = clean_text(e.get("title"), 300)
            if not link or not title:
                continue
            link = fix_link(link, resp.url)
            links.append(canonical_url(link))
            t = e.get("published_parsed") or e.get("updated_parsed")
            published = datetime(*t[:6], tzinfo=timezone.utc) if t else None
            if published and published < since:
                continue
            if not published and canonical_url(link) in seen:
                continue  # undated item we already have
            body = e.get("summary") or (e.get("content") or [{}])[0].get("value")
            tags = [t.get("term") for t in e.get("tags", []) if t.get("term")]
            items.append(self.item(
                source, title=title, url=link, published_at=published,
                summary=clean_text(body, 1500), author=clean_text(e.get("author"), 200),
                extra={"feed_tags": tags[:10]} if tags else {}, fetched_url=source.feed_url))
        _remember(state, "seen", links)
        return items


class SitemapCollector(Collector):
    """New or changed pages in the source's section of a sitemap. Each new page is
    opened once to read its title, description and publish date."""

    method = "sitemap"
    max_pages = 25

    def collect(self, source: Source, since: datetime, client: RecordingClient,
                state: dict[str, Any]) -> list[RawItem]:
        url = source.feed_url or next(iter(client.sitemaps(source.homepage_url)), None) \
            or urljoin(source.homepage_url, "/sitemap.xml")
        resp = client.get(url)
        self.require_ok(resp, "sitemap")
        entries = sitemap_entries(resp.text)
        if "<sitemapindex" in resp.text[:2000].lower() and entries:
            resp = client.get(pick_child_sitemap(entries))
            self.require_ok(resp, "child sitemap")
            entries = sitemap_entries(resp.text)
        if not is_site_root(source.homepage_url):
            prefix = section_prefix(source.homepage_url)
            entries = [e for e in entries if e[0].startswith(prefix)]

        done: dict[str, str] = dict(state.get("lastmod", {}))
        fresh = []
        for loc, lm in entries:
            changed = parse_any_date(lm)
            if changed is None or changed < since or done.get(canonical_url(loc)) == lm:
                continue
            if NOT_ARTICLE_PATH.search(urlsplit(loc).path) or SKIP_PATH.search(loc):
                continue
            fresh.append((changed, loc, lm))
        fresh.sort(reverse=True)

        items = []
        for changed, loc, lm in fresh[: self.max_pages]:
            page = client.get(loc)
            done[canonical_url(loc)] = lm
            if not page.ok or "html" not in (page.content_type or "html"):
                continue
            meta = page_meta(page.text, page.url)
            if not looks_like_article(meta.title, page.url):
                continue
            items.append(self.item(
                source, title=meta.title, url=meta.canonical or page.url,
                published_at=meta.published or changed, summary=meta.description,
                author=meta.author, extra={"sitemap_lastmod": lm}, fetched_url=resp.url))
        state["lastmod"] = dict(list(done.items())[-SEEN_LIMIT:])
        return items


class _LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join("".join(self._text).split())))
            self._href = None


SKIP_PATH = re.compile(r"/(tag|tags|category|categories|author|authors|page|search|login|"
                       r"subscribe|contact|about|careers|privacy|terms)(/|$)|\?page=", re.I)
SKIP_EXT = re.compile(r"\.(jpg|jpeg|png|gif|svg|zip|mp3|mp4|css|js)$", re.I)


def listing_links(html_text: str, base: str) -> list[tuple[str, str]]:
    """Headline-like links on a listing page that stay inside the source's section."""
    p = _LinkParser()
    try:
        p.feed(html_text)
    except Exception:
        pass
    base_parts = urlsplit(base)
    prefix = section_prefix(base)
    root = is_site_root(base)
    out: dict[str, str] = {}
    for href, text in p.links:
        if not href or href.startswith(("#", "mailto:", "javascript:", "tel:")):
            continue
        url = urljoin(base, href).split("#")[0]
        parts = urlsplit(url)
        if parts.netloc.lower() != base_parts.netloc.lower():
            continue
        if canonical_url(url) == canonical_url(base) or SKIP_PATH.search(url) or SKIP_EXT.search(parts.path):
            continue
        depth = len([s for s in parts.path.split("/") if s])
        in_section = url.startswith(prefix + "/") if not root else depth >= 2
        if not in_section or len(text) < 25:   # headlines are longer than menu labels
            continue
        out.setdefault(url, text)
    return list(out.items())


class PageCollector(Collector):
    """For sites with no feed: read the listing page, open links not seen before."""

    method = "page"
    max_new = 20

    def collect(self, source: Source, since: datetime, client: RecordingClient,
                state: dict[str, Any]) -> list[RawItem]:
        resp = client.get(source.homepage_url)
        self.require_ok(resp, "listing page")
        links = listing_links(resp.text, resp.url)
        seen = set(state.get("seen", []))
        new = [(u, t) for u, t in links if canonical_url(u) not in seen][: self.max_new]
        items = []
        for url, anchor in new:
            if url.lower().endswith(".pdf"):
                items.append(self.item(source, title=anchor, url=url, fetched_url=resp.url,
                                       extra={"file": "pdf"}))
                continue
            page = client.get(url)
            if not page.ok:
                continue
            meta = page_meta(page.text, page.url)
            if meta.published and meta.published < since:
                continue
            if not looks_like_article(meta.title or anchor, page.url):
                continue
            items.append(self.item(
                source, title=meta.title or anchor, url=meta.canonical or page.url,
                published_at=meta.published, summary=meta.description, author=meta.author,
                extra={"listing_text": anchor}, fetched_url=resp.url))
        _remember(state, "seen", [canonical_url(u) for u, _ in links])
        return items
