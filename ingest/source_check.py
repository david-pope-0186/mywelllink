"""Check a source: find how it can be collected and how active it is.

For each source the checker tries, in order:
  1. its API endpoint (if any)       -> method "api"
  2. its listed feed URLs            -> method "rss"
  3. feeds advertised on its home page (<link rel="alternate" type="application/rss+xml">),
     then /feed/ and /rss.xml for sites whose home page is the site root
  4. the site's sitemap (from robots.txt), limited to the source's section of the site
                                     -> method "sitemap"
  5. otherwise the home page itself  -> method "page" (needs a page collector)

Newsletters and paywalled sources are never fetched ("manual").
"""

from __future__ import annotations

import csv
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import feedparser

from .http import Fetched, PoliteClient

FEED_LINK_RE = re.compile(
    r"<link\b[^>]*\btype=[\"']application/(?:rss|atom)\+xml[\"'][^>]*>", re.I)
HREF_RE = re.compile(r"\bhref=[\"']([^\"']+)[\"']", re.I)
LASTMOD_RE = re.compile(r"<lastmod>\s*([^<\s]+)\s*</lastmod>", re.I)
URL_BLOCK_RE = re.compile(r"<(url|sitemap)>(.*?)</\1>", re.I | re.S)
LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)
KEY_RE = re.compile(r"\{([A-Z0-9_]+)\}")
DEMO_KEY_HOSTS = ("api.regulations.gov", "api.congress.gov", "api.data.gov")


@dataclass
class SeedSource:
    name: str
    homepage_url: str
    feed_urls: list[str] = field(default_factory=list)
    api_endpoint: str | None = None
    api_date_path: str | None = None
    publisher_type: str = "other"
    authority_score: int = 3
    access: str = "free"
    topics_hint: str = ""
    frequency: str = "weekly"
    method_hint: str = "auto"
    notes: str = ""


@dataclass
class CheckResult:
    seed: SeedSource
    status: str                      # see lookups "check_status"
    method: str                      # rss / api / sitemap / page / manual / newsletter
    feed_url: str | None = None
    last_item_at: datetime | None = None
    items_per_week: float | None = None
    robots_ok: bool | None = None
    detail: str = ""
    checked_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc).replace(microsecond=0))


def load_seed(path: Path) -> list[SeedSource]:
    out = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if not (row.get("name") or "").strip():
                continue
            out.append(SeedSource(
                name=row["name"].strip(),
                homepage_url=row["homepage_url"].strip(),
                feed_urls=[u.strip() for u in (row.get("feed_urls") or "").split(";") if u.strip()],
                api_endpoint=(row.get("api_endpoint") or "").strip() or None,
                api_date_path=(row.get("api_date_path") or "").strip() or None,
                publisher_type=(row.get("publisher_type") or "other").strip(),
                authority_score=int(row.get("authority_score") or 3),
                access=(row.get("access") or "free").strip(),
                topics_hint=(row.get("topics_hint") or "").strip(),
                frequency=(row.get("frequency") or "weekly").strip(),
                method_hint=(row.get("method_hint") or "auto").strip(),
                notes=(row.get("notes") or "").strip(),
            ))
    return out


# ---- parsing helpers ----------------------------------------------------------------

def parse_date(value: Any) -> datetime | None:
    if value is None:
        return None
    s = str(value).strip()
    if re.fullmatch(r"\d{8}", s):
        s = f"{s[:4]}-{s[4:6]}-{s[6:]}"
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def dig(data: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(data, list):
            if not part.isdigit() or int(part) >= len(data):
                return None
            data = data[int(part)]
        elif isinstance(data, dict):
            data = data.get(part)
        else:
            return None
    return data


def rate_per_week(dates: list[datetime]) -> float | None:
    if len(dates) < 2:
        return None
    span_days = max((max(dates) - min(dates)).total_seconds() / 86400, 1.0)
    return round(len(dates) / (span_days / 7), 1)


def fill_keys(url: str) -> str:
    """Replace {NAME} with the API key from the environment (DEMO_KEY for api.data.gov)."""
    host = urlsplit(url).netloc

    def sub(m: re.Match) -> str:
        val = os.environ.get(m.group(1))
        if not val and host.endswith(DEMO_KEY_HOSTS):
            val = "DEMO_KEY"
        return val or ""
    return KEY_RE.sub(sub, url)


def parse_feed(resp: Fetched) -> tuple[bool, list[datetime], str]:
    parsed = feedparser.parse(resp.content)
    if not parsed.entries:
        return False, [], ""
    dates = []
    for e in parsed.entries:
        t = e.get("published_parsed") or e.get("updated_parsed")
        if t:
            dates.append(datetime(*t[:6], tzinfo=timezone.utc))
    return True, dates, parsed.feed.get("title", "")


def feed_links(html: str, base: str) -> list[str]:
    links = []
    for tag in FEED_LINK_RE.findall(html):
        m = HREF_RE.search(tag)
        if m:
            links.append(urljoin(base, m.group(1)))
    return list(dict.fromkeys(links))


def sitemap_entries(xml: str) -> list[tuple[str, str | None]]:
    out = []
    for _, block in URL_BLOCK_RE.findall(xml):
        loc = LOC_RE.search(block)
        lm = LASTMOD_RE.search(block)
        if loc:
            out.append((loc.group(1), lm.group(1) if lm else None))
    return out


def is_site_root(url: str) -> bool:
    return urlsplit(url).path in ("", "/")


def section_prefix(url: str) -> str:
    """The part of a site a source covers: https://x.gov/news/index.html -> https://x.gov/news"""
    prefix = url.split("?")[0].split("#")[0]
    if "." in prefix.rstrip("/").rsplit("/", 1)[-1] and not is_site_root(prefix):
        prefix = prefix.rstrip("/").rsplit("/", 1)[0]   # .../index.html -> folder
    return prefix.rstrip("/")


def pick_child_sitemap(entries: list[tuple[str, str | None]]) -> str:
    """From a sitemap index, prefer a news/post/article sitemap, else the newest."""
    return next((loc for loc, _ in entries if re.search(r"news|post|article", loc, re.I)),
                max(entries, key=lambda e: e[1] or "")[0])


# ---- the checker --------------------------------------------------------------------

class SourceChecker:
    def __init__(self, client: PoliteClient, now: datetime | None = None):
        self.client = client
        self.now = now or datetime.now(timezone.utc)

    def check(self, seed: SeedSource) -> CheckResult:
        if seed.method_hint in ("manual", "newsletter") or seed.access == "paywall":
            why = "newsletter" if seed.method_hint == "newsletter" else "paywalled/manual"
            return CheckResult(seed, "manual", "newsletter" if why == "newsletter" else "manual",
                               detail=f"Not fetched automatically ({why}); link and summarize by hand.")

        notes: list[str] = []
        robots_ok = self.client.allowed(seed.homepage_url)
        if not robots_ok:
            return CheckResult(seed, "robots_disallow", "manual", robots_ok=False,
                               detail="robots.txt disallows the home page for our crawler.")

        if seed.api_endpoint:
            res = self._try_api(seed, notes)
            if res:
                res.robots_ok = True
                return res

        for url in seed.feed_urls:
            res = self._try_feed(seed, url, notes)
            if res:
                return res

        home = self.client.get(seed.homepage_url)
        if home.status in (401, 403, 429):
            return CheckResult(seed, "blocked", "manual", robots_ok=True,
                               detail=f"Home page refused automated access (HTTP {home.status}). "
                                      + "; ".join(notes))
        if home.status == 404:
            return CheckResult(seed, "not_found", "manual", robots_ok=True,
                               detail="Home page not found (HTTP 404); fix the URL. " + "; ".join(notes))
        if not home.ok:
            return CheckResult(seed, "error", "manual", robots_ok=True,
                               detail=f"Home page failed: {home.error or f'HTTP {home.status}'}. "
                                      + "; ".join(notes))

        candidates = feed_links(home.text, home.url)[:3]
        if is_site_root(seed.homepage_url):
            candidates += [urljoin(home.url, "/feed/"), urljoin(home.url, "/rss.xml")]
        for url in dict.fromkeys(candidates):
            if url in seed.feed_urls:
                continue
            res = self._try_feed(seed, url, notes, discovered=True)
            if res:
                return res

        res = self._try_sitemap(seed, notes)
        if res:
            return res

        return CheckResult(seed, "page_only", "page", robots_ok=True,
                           detail="Reachable, but no feed, API or sitemap found; needs a page collector. "
                                  + "; ".join(notes))

    # -- strategies --
    def _try_api(self, seed: SeedSource, notes: list[str]) -> CheckResult | None:
        resp = self.client.get(fill_keys(seed.api_endpoint))
        if not resp.ok:
            notes.append(f"API {resp.error or f'HTTP {resp.status}'}")
            return None
        try:
            data = json.loads(resp.content)
        except ValueError:
            notes.append("API reply is not JSON")
            return None
        newest = parse_date(dig(data, seed.api_date_path)) if seed.api_date_path else None
        detail = "API works" + (f"; newest item {newest.date()}" if newest else "; newest date not read")
        return CheckResult(seed, "ok", "api", last_item_at=newest, detail=detail)

    def _try_feed(self, seed: SeedSource, url: str, notes: list[str],
                  discovered: bool = False) -> CheckResult | None:
        resp = self.client.get(url)
        if not resp.ok:
            notes.append(f"feed {url} {resp.error or f'HTTP {resp.status}'}")
            return None
        good, dates, title = parse_feed(resp)
        if not good:
            notes.append(f"{url} is not a feed")
            return None
        newest = max(dates) if dates else None
        how = "found on the home page" if discovered else "listed"
        return CheckResult(
            seed, "ok", "rss", feed_url=resp.url, last_item_at=newest, robots_ok=True,
            items_per_week=rate_per_week(dates),
            detail=f"Feed {how}: {title or resp.url}"[:200])

    def _try_sitemap(self, seed: SeedSource, notes: list[str]) -> CheckResult | None:
        maps = self.client.sitemaps(seed.homepage_url) or [urljoin(seed.homepage_url, "/sitemap.xml")]
        resp = self.client.get(maps[0])
        if not resp.ok:
            notes.append(f"sitemap {resp.error or f'HTTP {resp.status}'}")
            return None
        entries = sitemap_entries(resp.text)
        if "<sitemapindex" in resp.text[:2000].lower() and entries:
            resp = self.client.get(pick_child_sitemap(entries))
            if not resp.ok:
                notes.append(f"child sitemap HTTP {resp.status}")
                return None
            entries = sitemap_entries(resp.text)
        if not is_site_root(seed.homepage_url):
            # keep only pages under the source's section, e.g. https://www.cms.gov/newsroom
            prefix = section_prefix(seed.homepage_url)
            entries = [e for e in entries if e[0].startswith(prefix)]
        dates = [d for d in (parse_date(lm) for _, lm in entries) if d]
        if not dates:
            notes.append("sitemap has no dated pages for this section")
            return None
        recent = [d for d in dates if d >= self.now - timedelta(days=30)]
        return CheckResult(seed, "ok", "sitemap", feed_url=resp.url, last_item_at=max(dates),
                           robots_ok=True, items_per_week=round(len(recent) / (30 / 7), 1),
                           detail=f"Sitemap with {len(entries)} pages for this section")
