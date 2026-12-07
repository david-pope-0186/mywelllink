"""Daily discovery sweep (PLAN 5A.3): finds what the feeds miss, using Claude's web search.

For each main topic (rotating when the daily limit is lower than the number of topics),
plus one query for newly announced conferences and webinars, Claude searches the web and
reports what it found through a strict `record_findings` tool (structured replies can't be
combined with web-search citations, so a tool carries the data).

Every finding goes through the authority check:
* a link on a site we already list in Sources becomes a raw item of that source
  (`collection_method = llm_discovery`) and flows through the normal pipeline
  (de-duplicate, enrich, publish);
* a link on any other site is not published; the site is added to SourceCandidates
  (or its `times_seen` goes up) for an administrator to approve.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import urlparse

import anthropic

from app.schema.content import SourceCandidate, Source, Topic
from app.storage.factory import Stores

from .collectors.base import RawItem
from .raw_store import RawStore
from .text import clean_text, parse_any_date

log = logging.getLogger(__name__)

KIND_TO_TYPE = {
    "news": "Article", "press_release": "News release", "proposed_rule": "Regulation - proposed rule",
    "final_rule": "Regulation - final rule", "guidance": "Guidance / FAQ", "alert": "Advisory / alert",
    "report": "Report / white paper", "enforcement": "Enforcement action / settlement",
    "legislation": "Legislation / bill", "event": "Webinar / event", "other": "Article",
}
MARKETING_TOPIC = "T12"
MARKETING_QUESTION = (
    "What is new in {window} in US hospital and health-system marketing? Look for: new approaches and "
    "trends; named hospitals or health systems with marketing results (case studies, award-winning "
    "campaigns, rebrands); ways marketing grows profitable volume (ROI, service-line and physician-referral "
    "marketing, patient acquisition); AI and marketing technology; search and AI-search visibility; "
    "reputation and reviews; rules on tracking pixels, health-data privacy and advertising; and new "
    "research or surveys on how patients choose providers. Case studies from trade press or the health "
    "system's own newsroom count; pure vendor sales pages do not.")
WEB_SEARCH_USD = 10.0 / 1000      # per search, on top of tokens
WEB_SEARCH_TOOL = "web_search_20250305"

FINDINGS_TOOL = {
    "name": "record_findings",
    "description": "Record what the searches found. Call exactly once, at the end.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["items"],
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["url", "title", "publisher", "published_date", "summary", "kind",
                                 "event_start", "event_location"],
                    "properties": {
                        "url": {"type": "string", "description": "The item's own page, not a search or home page."},
                        "title": {"type": "string"},
                        "publisher": {"type": "string"},
                        "published_date": {"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}]},
                        "summary": {"type": "string", "description": "At most 60 words: what it is and who it affects."},
                        "kind": {"type": "string", "enum": sorted(KIND_TO_TYPE)},
                        "event_start": {"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}]},
                        "event_location": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                    },
                },
            }
        },
    },
}

SYSTEM = """You are a research analyst for US hospital and health-system executives (CEOs, CFOs,
CNOs, compliance, IT and operations leaders).

Search the web for the request, then call record_findings once with what you found.
Rules:
- News, rules, guidance and reports: only items published within the time window given.
- Events (kind "event"): upcoming events in the next four months, whenever they were
  announced; event_start is required; skip events that have already happened.
- Prefer primary and authoritative sources: federal and state agencies, accreditors,
  national and state hospital associations, peer-reviewed journals, established trade press.
- Each item needs its own page URL (not a home page, search page or PDF index).
- Skip opinion pieces, vendor marketing, job postings and anything about a single patient.
- Write the summary in your own words, at most 60 words.
- Return at most 8 items; return an empty list if nothing qualifies. Never invent items."""


def domain(url: str | None) -> str:
    host = (urlparse(url or "").hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


@dataclass
class DiscoverySummary:
    queries: int = 0
    searches: int = 0
    findings: int = 0
    saved: int = 0                 # new raw files from known sources
    candidates_new: int = 0
    candidates_seen_again: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    notes: list[str] = field(default_factory=list)


class Discoverer:
    def __init__(self, stores: Stores, raw: RawStore, *, model: str, prices: dict[str, list[float]] | None = None,
                 client: Any = None, max_queries: int = 14, lookback_hours: int = 48,
                 searches_per_query: int = 3, budget_usd: float | None = None,
                 progress: Callable[[str], None] = print):
        self.stores = stores
        self.raw = raw
        self.model = model
        self.prices = prices or {}
        self.client = client or anthropic.Anthropic(max_retries=3)
        self.max_queries = max_queries
        self.lookback_hours = lookback_hours
        self.searches_per_query = searches_per_query
        self.budget_usd = budget_usd
        self.progress = progress
        self._lock = threading.Lock()
        sources = stores.repo(Source).list()
        # site -> source; longest site first so "cms.gov/newsroom" style matches don't clash
        self.by_domain: dict[str, Source] = {}
        for s in sources:
            for u in (s.homepage_url, s.feed_url):
                d = domain(u)
                if d and (d not in self.by_domain or s.active):
                    self.by_domain[d] = s

    # ---- which questions to ask today ------------------------------------------------------
    def queries(self, today: datetime) -> list[tuple[str, str]]:
        """(label, question). Topics rotate by day when the limit is below the topic count."""
        topics = sorted((t for t in self.stores.repo(Topic).list() if not t.parent_topic_id and t.active is not False),
                        key=lambda t: (t.display_order or 99, t.topic_id))
        window = f"the last {self.lookback_hours} hours (since {(today - timedelta(hours=self.lookback_hours)):%B %d, %Y})"
        until = (today + timedelta(days=120)).strftime("%B %Y")
        event_q = ("events", "Upcoming US conferences, webinars and workshops for hospital and health-system "
                             f"leaders between now and {until}, from associations, agencies and accreditors, "
                             "each with its own event page, date and place.")
        # Marketing gets its own, broader question every day (it feeds the Marketing page).
        fixed = [event_q]
        if any(t.topic_id == MARKETING_TOPIC for t in topics) and self.max_queries > 1:
            fixed.append((MARKETING_TOPIC, MARKETING_QUESTION.format(window=window)))
        per_topic = [(t.topic_id, f"What is new in {window} for US hospital and health-system executives about "
                                  f"{t.name}" + (f" ({t.description})" if t.description else "") + "?")
                     for t in topics if not (t.topic_id == MARKETING_TOPIC and len(fixed) > 1)]
        room = max(0, self.max_queries - len(fixed))
        if room < len(per_topic):
            start = (today.timetuple().tm_yday * room) % max(1, len(per_topic))
            per_topic = (per_topic[start:] + per_topic[:start])[:room]
        return [*fixed, *per_topic]

    # ---- one query -------------------------------------------------------------------------
    def _cost(self, usage: Any) -> tuple[int, int, float, int]:
        inp, out = self.prices.get(self.model) or [0.0, 0.0]
        uncached = usage.input_tokens or 0
        written = getattr(usage, "cache_creation_input_tokens", 0) or 0
        read = getattr(usage, "cache_read_input_tokens", 0) or 0
        stu = getattr(usage, "server_tool_use", None)
        searches = (getattr(stu, "web_search_requests", 0) or 0) if stu else 0
        cost = ((uncached + written * 1.25 + read * 0.1) * inp + (usage.output_tokens or 0) * out) / 1e6
        return uncached + written + read, usage.output_tokens or 0, cost + searches * WEB_SEARCH_USD, searches

    def ask(self, question: str, summary: DiscoverySummary, today: datetime | None = None) -> list[dict[str, Any]]:
        today = today or datetime.now(timezone.utc)
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": f"Today is {today:%A, %B %d, %Y}.\n\n{question}"}]
        # The plain search tool: the newer one filters results by running code, which in
        # testing used up the search allowance and failed on these short sweeps.
        tools = [{"type": WEB_SEARCH_TOOL, "name": "web_search", "max_uses": self.searches_per_query},
                 FINDINGS_TOOL]
        for _ in range(4):   # a few continuations if the server pauses a long search turn
            resp = self.client.messages.create(
                model=self.model, max_tokens=6000, system=SYSTEM, tools=tools,
                output_config={"effort": "low"}, messages=messages)
            t_in, t_out, cost, searches = self._cost(resp.usage)
            with self._lock:
                summary.tokens_in += t_in
                summary.tokens_out += t_out
                summary.cost_usd += cost
                summary.searches += searches
            call = next((b for b in resp.content if b.type == "tool_use" and b.name == "record_findings"), None)
            if call is not None:
                return list(call.input.get("items") or [])
            if resp.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": resp.content})
                continue
            if resp.stop_reason in ("end_turn", "tool_use"):
                # it answered in words instead of the tool: ask once for the tool call
                messages += [{"role": "assistant", "content": resp.content},
                             {"role": "user", "content": "Now call record_findings with those items."}]
                tools = [FINDINGS_TOOL]
                continue
            break   # refusal, max_tokens...
        return []

    # ---- the sweep -------------------------------------------------------------------------
    def run(self, run_id: str, *, now: datetime | None = None) -> DiscoverySummary:
        now = now or datetime.now(timezone.utc)
        summary = DiscoverySummary()
        cutoff = (now - timedelta(hours=self.lookback_hours + 24)).date()   # a day of slack
        for label, question in self.queries(now):
            if self.budget_usd is not None and summary.cost_usd >= self.budget_usd:
                summary.notes.append(f"discovery stopped: budget ${self.budget_usd:.2f} reached")
                break
            summary.queries += 1
            try:
                found = self.ask(question, summary, now)
            except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, TypeError) as e:
                summary.notes.append(f"discovery skipped: Anthropic credentials missing or rejected ({e})")
                break
            except anthropic.APIError as e:
                summary.notes.append(f"discovery query {label!r} failed: {e}")
                continue
            summary.findings += len(found)
            kept = 0
            for f in found:
                kept += self._file(f, label, run_id, now, cutoff, summary)
            self.progress(f"  discover {label}: {len(found)} found, {kept} from known sources")
        return summary

    def _file(self, f: dict[str, Any], label: str, run_id: str, now: datetime, cutoff, summary) -> int:
        url = (f.get("url") or "").strip()
        d = domain(url)
        if not d or not urlparse(url).path.strip("/"):
            return 0   # no page of its own
        published = parse_any_date(f.get("published_date"))
        if f.get("kind") == "event":
            start = parse_any_date(f.get("event_start"))
            if start is None or start.date() < now.date():
                return 0   # no date, or already happened
        elif published and published.date() < cutoff:
            return 0   # older than the window
        src = self._match(d)
        if src is None:
            self._candidate(d, f, label, run_id, summary)
            return 0
        extra: dict[str, Any] = {"found_by": f"discovery:{label}", "publisher": f.get("publisher")}
        if f.get("kind") == "event":
            extra.update({"event_start": f.get("event_start"), "event_location": f.get("event_location")})
        item = RawItem(source_id=src.source_id, title=(clean_text(f.get("title")) or url)[:500], url=url,
                       published_at=published, summary=(clean_text(f.get("summary")) or "")[:1500] or None,
                       type_hint=KIND_TO_TYPE.get(f.get("kind") or "other"), extra=extra,
                       collection_method="llm_discovery", fetched_url="claude web search")
        _, written = self.raw.save(item)
        summary.saved += int(written)
        return 1

    def _match(self, d: str) -> Source | None:
        parts = d.split(".")
        for i in range(len(parts) - 1):          # news.cms.gov -> cms.gov
            s = self.by_domain.get(".".join(parts[i:]))
            if s is not None:
                return s
        return None

    def _candidate(self, d: str, f: dict[str, Any], label: str, run_id: str, summary: DiscoverySummary) -> None:
        repo = self.stores.repo(SourceCandidate)
        site = f"https://{d}/"
        existing = repo.first({"url": site})
        if existing:
            if existing.status == "rejected":
                return
            topics = set(filter(None, (existing.suggested_topics or "").split(";")))
            if label != "events":
                topics.add(label)
            repo.update(existing.candidate_id, times_seen=(existing.times_seen or 1) + 1,
                        suggested_topics=";".join(sorted(topics)) or None)
            summary.candidates_seen_again += 1
        else:
            gov = d.endswith(".gov") or d.endswith(".mil")
            repo.add({"url": site, "name": (f.get("publisher") or d)[:200], "found_by": run_id,
                      "times_seen": 1, "suggested_topics": None if label == "events" else label,
                      "authority_guess": 5 if gov else 3 if d.endswith((".org", ".edu")) else 2,
                      "status": "pending"})
            summary.candidates_new += 1
