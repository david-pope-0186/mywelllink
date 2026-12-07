"""Text and HTML helpers shared by the collectors."""

from __future__ import annotations

import hashlib
import html
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

WS_RE = re.compile(r"\s+")
CDATA_RE = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.S)
SECRET_PARAMS = {"api_key", "apikey", "key", "token", "access_token"}
TRACKING_PARAMS = re.compile(r"^(utm_|fbclid$|gclid$|mc_cid$|mc_eid$|cmpid$)", re.I)


class _Stripper(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag in ("p", "br", "li", "div", "h1", "h2", "h3", "tr"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def clean_text(value: str | None, limit: int = 2000) -> str | None:
    """HTML or plain text -> one tidy line of plain text."""
    if not value:
        return None
    # some feeds wrap text in CDATA twice, leaving a literal "<![CDATA[...]]>" behind
    value = CDATA_RE.sub(r"\1", value).replace("<![CDATA[", "").replace("]]>", "")
    if "<" in value and ">" in value:
        s = _Stripper()
        s.feed(value)
        value = "".join(s.parts)
    value = WS_RE.sub(" ", html.unescape(value)).strip()
    if len(value) > limit:
        value = value[: limit - 1].rsplit(" ", 1)[0] + "…"
    return value or None


def canonical_url(url: str) -> str:
    """Lower-case host, no fragment, no tracking parameters, no trailing slash."""
    p = urlsplit(url.strip())
    query = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                       if not TRACKING_PARAMS.match(k)])
    path = p.path.rstrip("/") or "/"
    return urlunsplit((p.scheme.lower() or "https", p.netloc.lower(), path, query, ""))


def redact_url(url: str) -> str:
    """Hide API keys before a URL is logged or stored."""
    p = urlsplit(url)
    if not p.query:
        return url
    query = "&".join(
        f"{k}=REDACTED" if k.lower() in SECRET_PARAMS else f"{k}={v}"
        for k, v in parse_qsl(p.query, keep_blank_values=True))
    return urlunsplit((p.scheme, p.netloc, p.path, query, p.fragment))


def content_hash(*parts: str | None) -> str:
    h = hashlib.sha256()
    for part in parts:
        h.update((part or "").encode("utf-8"))
        h.update(b"\x1f")
    return h.hexdigest()


def url_key(url: str) -> str:
    return hashlib.sha1(canonical_url(url).encode("utf-8")).hexdigest()[:16]


def parse_any_date(value: str | None) -> datetime | None:
    """ISO 8601, YYYYMMDD, YYYY-MM-DD or MM/DD/YYYY -> aware UTC datetime."""
    if not value:
        return None
    s = str(value).strip()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        s = f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    elif re.fullmatch(r"\d{8}", s):
        s = f"{s[:4]}-{s[4:6]}-{s[6:]}"
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        try:
            from email.utils import parsedate_to_datetime
            d = parsedate_to_datetime(s)
        except (TypeError, ValueError):
            return None
    return d.astimezone(timezone.utc) if d.tzinfo else d.replace(tzinfo=timezone.utc)


# ---- page metadata ------------------------------------------------------------------

@dataclass
class PageMeta:
    title: str | None = None
    description: str | None = None
    published: datetime | None = None
    canonical: str | None = None
    author: str | None = None


class _MetaParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title_parts: list[str] = []
        self.in_title = False
        self.canonical: str | None = None
        self.time_values: list[str] = []
        self.jsonld: list[str] = []
        self._in_jsonld = False

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key and "content" in a:
                self.meta.setdefault(key, a["content"])
        elif tag == "title":
            self.in_title = True
        elif tag == "link" and "canonical" in a.get("rel", "").lower():
            self.canonical = a.get("href")
        elif tag == "time" and a.get("datetime"):
            self.time_values.append(a["datetime"])
        elif tag == "script" and "ld+json" in a.get("type", ""):
            self._in_jsonld = True
            self.jsonld.append("")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        elif tag == "script":
            self._in_jsonld = False

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)
        elif self._in_jsonld:
            self.jsonld[-1] += data


def _jsonld_value(blobs: list[str], key: str) -> str | None:
    def walk(node):
        if isinstance(node, dict):
            if key in node and isinstance(node[key], str):
                return node[key]
            for v in node.values():
                found = walk(v)
                if found:
                    return found
        elif isinstance(node, list):
            for v in node:
                found = walk(v)
                if found:
                    return found
        return None
    for blob in blobs:
        try:
            found = walk(json.loads(blob))
        except ValueError:
            continue
        if found:
            return found
    return None


def page_meta(html_text: str, base_url: str) -> PageMeta:
    p = _MetaParser()
    try:
        p.feed(html_text)
    except Exception:  # malformed HTML: keep whatever was parsed
        pass
    m = p.meta
    title = m.get("og:title") or m.get("twitter:title") or "".join(p.title_parts)
    published = (m.get("article:published_time") or m.get("og:published_time")
                 or m.get("datepublished") or m.get("dc.date") or m.get("date")
                 or _jsonld_value(p.jsonld, "datePublished")
                 or (p.time_values[0] if p.time_values else None))
    return PageMeta(
        title=clean_text(title, 300),
        description=clean_text(m.get("og:description") or m.get("description")
                               or m.get("twitter:description"), 1000),
        published=parse_any_date(published),
        canonical=urljoin(base_url, p.canonical) if p.canonical else None,
        author=clean_text(m.get("author") or m.get("article:author"), 200),
    )
