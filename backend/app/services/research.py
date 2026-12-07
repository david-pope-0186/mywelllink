"""Ask the research assistant (PLAN 7.6): a question the library can't answer yet goes to
Claude with web search; the answer cites its sources, and the person can save any of them
to the library.

* Each question is an LLMSearchRequests row (status queued -> running -> done/failed); the
  full answer and citations are kept in data/research/<request_id>.json. The job runs on a
  small background pool, so the page polls for progress.
* Guardrails: feature flag `llm_research`; per-person daily limit; a monthly cost cap
  (the administrator is emailed through outbox/ once it is reached); questions that look
  like patient information are refused; every answer is labelled as AI-generated.
* Saving a citation writes it as a raw item (`collection_method = llm_user_search`) and runs
  the normal pipeline on just those items (de-duplicate, enrich, publish), marked for editor
  review. If the daily run is writing the library at that moment, the items wait for its
  next run instead.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Callable

from app.repositories.base import Store
from app.schema import activity as A
from app.services.activity import now

from .library import Library

log = logging.getLogger(__name__)
WEB_SEARCH_USD = 10.0 / 1000
DISCLAIMER = "AI-generated summary: verify with the cited source before acting."

ANSWER_TOOL = {
    "name": "record_answer",
    "description": "Record the answer and its sources. Call exactly once, at the end.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["answer", "key_takeaways", "what_to_do", "citations", "caveats"],
        "properties": {
            "answer": {"type": "string",
                       "description": "At most 300 words, plain language, with [n] after each claim."},
            "key_takeaways": {"type": "array", "items": {"type": "string"}},
            "what_to_do": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            "caveats": {"anyOf": [{"type": "string"}, {"type": "null"}],
                        "description": "What is uncertain, disputed or older than 12 months."},
            "citations": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["n", "title", "url", "publisher", "published_date"],
                    "properties": {
                        "n": {"type": "integer"},
                        "title": {"type": "string"},
                        "url": {"type": "string"},
                        "publisher": {"type": "string"},
                        "published_date": {"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}]},
                    },
                },
            },
        },
    },
}

SYSTEM = """You are a research analyst for US healthcare executives (hospital and health-system
CEOs, CFOs, CNOs, compliance, IT and operations leaders).

Answer the member's question using web search, then call record_answer once.
- Prefer primary and authoritative sources: federal and state agencies (.gov), accreditors,
  national and state hospital associations, peer-reviewed research, established trade press.
- Cite every claim with [n] matching a numbered citation; each citation is the page you read.
- Keep the answer to 300 words or fewer, in plain language; up to 4 key takeaways.
- "what_to_do": one practical next step for a hospital leader, or null if none.
- Say in caveats when information is uncertain, contested, or older than 12 months.
- If the sources don't answer the question, say so; never invent facts or sources.
- This service holds no patient information; if a question asks about a specific patient,
  answer only the general policy question."""

PHI_PATTERNS = [
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "a Social Security number"),
    (re.compile(r"\b(MRN|medical record (number|no\.?|#))\b", re.I), "a medical record number"),
    (re.compile(r"\b(DOB|date of birth|born on)\b", re.I), "a date of birth"),
    (re.compile(r"\bpatient(?:'s)? (name|named|called)\b", re.I), "a patient's name"),
    (re.compile(r"\b(?:Mr|Mrs|Ms|Miss)\.? [A-Z][a-z]+\b.{0,40}\b(admitted|diagnosed|discharged|treated)\b"),
     "a named patient"),
]


def looks_like_phi(text: str) -> str | None:
    """The kind of patient information the question seems to contain, or None."""
    for rx, what in PHI_PATTERNS:
        if rx.search(text or ""):
            return what
    return None


class ResearchRefused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


@dataclass
class ResearchConfig:
    model: str = "claude-opus-5-5"
    daily_limit: int = 10
    monthly_cap_usd: float = 50.0
    searches_per_question: int = 5
    prices: dict[str, list[float]] | None = None
    enabled: bool = True


class ResearchService:
    def __init__(self, root: Path, activity: Store, library: Library, cfg: ResearchConfig, *,
                 client_factory: Callable[[], Any] | None = None, settings: dict | None = None,
                 brand: dict | None = None, workers: int = 2,
                 page_fetcher: Callable[[str], dict[str, Any] | None] | None = None,
                 lock: threading.Lock | None = None):
        self._page_fetcher = page_fetcher
        self._shared_lock = lock
        self.root = root
        self.activity = activity
        self.library = library
        self.cfg = cfg
        self.settings = settings or {}
        self.brand = brand or {}
        self.dir = root / "data" / "research"
        self.dir.mkdir(parents=True, exist_ok=True)
        self._client_factory = client_factory
        self._client = None
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="research")
        self._lock = self._shared_lock or threading.Lock()   # shared with admin edits
        self._cap_alerted_month: str | None = None

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    @property
    def client(self):
        if self._client is None:
            if self._client_factory:
                self._client = self._client_factory()
            else:
                import anthropic
                self._client = anthropic.Anthropic(max_retries=3)
        return self._client

    # ---- limits ---------------------------------------------------------------------------
    def spent_this_month(self) -> float:
        t = now()
        return sum(r.cost_usd or 0 for r in self.activity.repo(A.LLMSearchRequest).list()
                   if r.timestamp and r.timestamp.year == t.year and r.timestamp.month == t.month)

    def asked_today(self, user_id: str) -> int:
        today = now().date()
        return sum(1 for r in self.activity.repo(A.LLMSearchRequest).list({"user_id": user_id})
                   if r.timestamp and r.timestamp.date() == today and r.status != "failed")

    def check(self, user: A.User, question: str) -> None:
        if not self.cfg.enabled:
            raise ResearchRefused(403, "The research assistant is switched off.")
        q = (question or "").strip()
        if len(q) < 10:
            raise ResearchRefused(422, "Please ask a full question (at least 10 characters).")
        what = looks_like_phi(q)
        if what:
            raise ResearchRefused(422, f"Your question seems to include {what}. Patient information must never be "
                                       "entered here; please ask the general question instead.")
        if self.asked_today(user.user_id) >= self.cfg.daily_limit:
            raise ResearchRefused(429, f"You've used today's {self.cfg.daily_limit} research questions. "
                                       "They reset at midnight (UTC).")
        if self.spent_this_month() >= self.cfg.monthly_cap_usd:
            self._alert_cap()
            raise ResearchRefused(503, "The research assistant has reached this month's budget. "
                                       "An administrator has been told.")

    # ---- asking ----------------------------------------------------------------------------
    def ask(self, user: A.User, question: str, scope: dict[str, Any], query_id: str | None = None) -> A.LLMSearchRequest:
        self.check(user, question)
        req = self.activity.repo(A.LLMSearchRequest).add({
            "user_id": user.user_id, "query_id": query_id, "timestamp": now(),
            "question": question.strip()[:2000], "scope": json.dumps(scope) if scope else None,
            "status": "queued", "model": self.cfg.model})
        if query_id:
            q = self.activity.repo(A.Query).get(query_id)
            if q and q.user_id == user.user_id:
                self.activity.repo(A.Query).update(query_id, escalated_to_llm=True)
        self._pool.submit(self._run_job, req.request_id)
        return req

    def _prompt(self, question: str, scope: dict[str, Any]) -> str:
        parts = [f"Today is {now():%A, %B %d, %Y}.", f"Question: {question}"]
        if scope.get("jurisdiction"):
            parts.append(f"Focus on: {scope['jurisdiction']} (federal rules still apply unless the question says otherwise).")
        if scope.get("topics"):
            parts.append(f"Topics: {', '.join(scope['topics'])}.")
        if scope.get("since"):
            parts.append(f"Prefer sources published since {scope['since']}.")
        return "\n".join(parts)

    def _run_job(self, request_id: str) -> None:
        repo = self.activity.repo(A.LLMSearchRequest)
        req = repo.get(request_id)
        if req is None:
            return
        repo.update(request_id, status="running")
        scope = json.loads(req.scope) if req.scope else {}
        try:
            result, t_in, t_out, cost = self._call(self._prompt(req.question or "", scope))
        except Exception as e:   # recorded on the request; the person sees "failed, try again"
            log.exception("research %s failed", request_id)
            repo.update(request_id, status="failed", answer_summary=f"Failed: {type(e).__name__}")
            self._notify(req, "Your research question could not be answered. Please try again.")
            return
        cites = self._clean_citations(result.get("citations") or [])
        result["citations"] = cites
        result["disclaimer"] = DISCLAIMER
        self._write(request_id, {"request_id": request_id, "question": req.question, "scope": scope,
                                 "answered_at": now().isoformat(), **result})
        repo.update(request_id, status="done", sources_found=len(cites), tokens_in=t_in, tokens_out=t_out,
                    cost_usd=round(cost, 4), answer_summary=(result.get("answer") or "")[:500])
        self._notify(req, f"Your research answer is ready: {(req.question or '')[:120]}")

    def _call(self, prompt: str) -> tuple[dict[str, Any], int, int, float]:
        messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
        tools = [{"type": "web_search_20250305", "name": "web_search", "max_uses": self.cfg.searches_per_question},
                 ANSWER_TOOL]
        t_in = t_out = 0
        cost = 0.0
        inp, out = (self.cfg.prices or {}).get(self.cfg.model) or [0.0, 0.0]
        for _ in range(5):
            resp = self.client.messages.create(model=self.cfg.model, max_tokens=8000, system=SYSTEM, tools=tools,
                                               output_config={"effort": "medium"}, messages=messages)
            u = resp.usage
            uncached = u.input_tokens or 0
            written = getattr(u, "cache_creation_input_tokens", 0) or 0
            read = getattr(u, "cache_read_input_tokens", 0) or 0
            stu = getattr(u, "server_tool_use", None)
            searches = (getattr(stu, "web_search_requests", 0) or 0) if stu else 0
            t_in += uncached + written + read
            t_out += u.output_tokens or 0
            cost += ((uncached + written * 1.25 + read * 0.1) * inp + (u.output_tokens or 0) * out) / 1e6
            cost += searches * WEB_SEARCH_USD
            call = next((b for b in resp.content if b.type == "tool_use" and b.name == "record_answer"), None)
            if call is not None:
                return dict(call.input), t_in, t_out, cost
            if resp.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": resp.content})
                continue
            if resp.stop_reason in ("end_turn", "tool_use"):
                messages += [{"role": "assistant", "content": resp.content},
                             {"role": "user", "content": "Now call record_answer with that answer and its sources."}]
                tools = [ANSWER_TOOL]
                continue
            raise RuntimeError(f"Claude stopped with {resp.stop_reason}")
        raise RuntimeError("no answer after several turns")

    @staticmethod
    def _clean_citations(cites: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out, seen = [], set()
        for i, c in enumerate(cites, 1):
            url = (c.get("url") or "").strip()
            if not url.startswith(("http://", "https://")) or url in seen:
                continue
            seen.add(url)
            out.append({"n": c.get("n") or i, "title": (c.get("title") or url)[:300], "url": url,
                        "publisher": (c.get("publisher") or "")[:200], "published_date": c.get("published_date")})
        return out

    # ---- results -----------------------------------------------------------------------------
    def _path(self, request_id: str) -> Path:
        return self.dir / f"{re.sub(r'[^A-Za-z0-9_-]', '', request_id)}.json"

    def _write(self, request_id: str, data: dict[str, Any]) -> None:
        p = self._path(request_id)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)

    def result(self, request_id: str) -> dict[str, Any] | None:
        try:
            return json.loads(self._path(request_id).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def in_library(self, urls: list[str]) -> dict[str, str]:
        """url -> resource_id for citations already in the library."""
        from ingest.text import canonical_url

        by_canon = {r.canonical_url or canonical_url(r.url): r.resource_id
                    for r in self.library.snap.visible if r.canonical_url or r.url}
        return {u: by_canon[canonical_url(u)] for u in urls if canonical_url(u) in by_canon}

    # ---- saving citations to the library ----------------------------------------------------------
    def save(self, user: A.User, request_id: str, numbers: list[int]) -> dict[str, Any]:
        from app.schema import CONTENT_MODELS
        from app.storage.excel_store import ExcelStore
        from app.storage.factory import Stores
        from app.storage.locks import StoreLocked
        from ingest.collectors.base import RawItem
        from ingest.discover import domain
        from ingest.process import Processor, load_taxonomy
        from ingest.raw_store import RawStore

        req = self.activity.repo(A.LLMSearchRequest).get(request_id)
        data = self.result(request_id)
        if req is None or req.user_id != user.user_id or data is None:
            raise ResearchRefused(404, "Research request not found.")
        chosen = [c for c in data.get("citations", []) if c["n"] in set(numbers)]
        already = self.in_library([c["url"] for c in chosen])
        todo = [c for c in chosen if c["url"] not in already]
        if not todo:
            return {"saved": 0, "already_in_library": len(already), "queued": 0}

        raw = RawStore(self.root / self.settings.get("storage", {}).get("raw_dir", "data/raw"))
        with self._lock:   # one save at a time
            try:
                content = ExcelStore(self.root / self.settings["storage"]["content_workbook"], CONTENT_MODELS,
                                     autoflush_seconds=None)
            except StoreLocked:
                content = None
            stores = Stores(content, content) if content else None
            try:
                src_ids = self._sources_for(stores, [domain(c["url"]) for c in todo]) if stores else {}
                paths = []
                for c in todo:
                    sid = src_ids.get(domain(c["url"]), "SRC-WEB")
                    # summarize from the publisher's own page description when we may read it
                    page = self._fetch_page(c["url"]) or {}
                    item = RawItem(source_id=sid, title=page.get("title") or c["title"], url=c["url"],
                                   published_at=page.get("published") or _date(c.get("published_date")),
                                   summary=page.get("description") or _context_for(data, c["n"]),
                                   extra={"publisher": c.get("publisher"), "found_by": f"research:{request_id}",
                                          "summary_from": "page" if page.get("description") else "research answer"},
                                   collection_method="llm_user_search", fetched_url="research assistant")
                    path, _ = raw.save(item)
                    paths.append(path.relative_to(raw.root).as_posix())
                if stores is None:
                    self._count_saved(request_id, len(todo))
                    return {"saved": 0, "already_in_library": len(already), "queued": len(todo)}
                proc = Processor(stores, raw, self._enricher(stores, load_taxonomy(stores)), progress=lambda m: None)
                summary = proc.run(run_type="manual", only=set(paths))
                self._mark_for_review(stores, summary.new_ids)
                content.flush()
            finally:
                if content:
                    content.close()
        self.library.reload_if_changed()
        self._count_saved(request_id, len(todo))
        return {"saved": len(todo), "already_in_library": len(already), "queued": 0,
                "resource_ids": self.in_library([c["url"] for c in todo])}

    def _fetch_page(self, url: str) -> dict[str, Any] | None:
        """Title, description and date from the page itself (robots.txt respected)."""
        if self._page_fetcher is not None:
            return self._page_fetcher(url)
        from ingest.http import PoliteClient
        from ingest.text import page_meta

        ing = self.settings.get("ingest", {})
        client = PoliteClient(ing.get("user_agent", "LeaderLinkHubBot/0.1"), ing.get("per_domain_delay_seconds", 3),
                              timeout=15)
        try:
            r = client.get(url)
            if not r.ok or "html" not in (r.content_type or ""):
                return None
            m = page_meta(r.text, r.url)
            return {"title": m.title, "description": m.description, "published": m.published}
        except Exception:   # an unreadable page only means a weaker summary
            return None
        finally:
            client.close()

    def _sources_for(self, stores, domains: list[str]) -> dict[str, str]:
        """Known site -> its source; otherwise the generic research source (and a candidate)."""
        from app.schema.content import Source, SourceCandidate

        repo = stores.repo(Source)
        by_dom: dict[str, str] = {}
        from ingest.discover import domain as dom
        for s in repo.list():
            for u in (s.homepage_url, s.feed_url):
                d = dom(u)
                if d:
                    by_dom.setdefault(d, s.source_id)
        if repo.get("SRC-WEB") is None:
            repo.add({"source_id": "SRC-WEB", "name": "Research assistant (web search)", "publisher_type": "other",
                      "authority_score": 2, "access": "free", "active": False, "collection_method": "manual",
                      "frequency": "manual", "notes": "Items members saved from research answers."})
        out = {}
        cands = stores.repo(SourceCandidate)
        for d in set(domains):
            parts = d.split(".")
            match = next((by_dom[".".join(parts[i:])] for i in range(len(parts) - 1) if ".".join(parts[i:]) in by_dom), None)
            if match:
                out[d] = match
                continue
            site = f"https://{d}/"
            c = cands.first({"url": site})
            if c:
                cands.update(c.candidate_id, times_seen=(c.times_seen or 1) + 1)
            else:
                cands.add({"url": site, "name": d, "found_by": "research assistant", "times_seen": 1,
                           "authority_guess": 5 if d.endswith(".gov") else 3 if d.endswith((".org", ".edu")) else 2,
                           "status": "pending"})
        return out

    def _enricher(self, stores, tax):
        from ingest.enrich.rules import RuleEnricher

        llm = self.settings.get("llm", {})
        if self._client_factory is None and os.environ.get("ANTHROPIC_API_KEY"):
            from ingest.enrich.claude import ClaudeEnricher
            return ClaudeEnricher(tax, model=llm.get("model_enrich", self.cfg.model),
                                  effort_routine=llm.get("effort_enrich", "low"),
                                  effort_policy=llm.get("effort_policy", "medium"),
                                  prices=llm.get("prices_per_million"), budget_usd=1.0)
        return RuleEnricher(tax)

    @staticmethod
    def _mark_for_review(stores, ids: list[str]) -> None:
        from app.schema.content import Resource, ResourceFacilityType, ResourceRole, ResourceTopic

        for rid in ids:
            stores.repo(Resource).update(rid, needs_review=True, review_status="pending")
            for model in (ResourceTopic, ResourceRole, ResourceFacilityType):
                repo = stores.repo(model)
                for link in repo.list({"resource_id": rid}):
                    repo.update(link.key(), assigned_by="llm_search")

    def _count_saved(self, request_id: str, n: int) -> None:
        repo = self.activity.repo(A.LLMSearchRequest)
        r = repo.get(request_id)
        if r:
            repo.update(request_id, sources_saved=(r.sources_saved or 0) + n)

    # ---- messages ------------------------------------------------------------------------------
    def _notify(self, req: A.LLMSearchRequest, message: str) -> None:
        self.activity.repo(A.Notification).add({"user_id": req.user_id, "type": "research_done",
                                                "object_type": "query", "object_id": req.request_id,
                                                "message": message[:300], "channel": "in_app"})

    def _alert_cap(self) -> None:
        month = now().strftime("%Y-%m")
        if self._cap_alerted_month == month:
            return
        self._cap_alerted_month = month
        msg = EmailMessage()
        to = self.brand.get("support_email", "admin@example.com")
        msg["To"], msg["From"] = to, to
        msg["Subject"] = f"[{self.brand.get('product_name', 'LeaderLink Hub')}] Research assistant budget reached"
        msg.set_content(f"The research assistant reached its monthly cap of ${self.cfg.monthly_cap_usd:.2f} "
                        f"(spent ${self.spent_this_month():.2f}). New questions are refused until next month or "
                        "until [llm] research_monthly_cap_usd is raised in config/settings.toml.")
        out = self.root / "outbox"
        out.mkdir(exist_ok=True)
        (out / f"{now():%Y%m%d-%H%M}_research-cap.eml").write_bytes(bytes(msg))


def _date(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _context_for(data: dict[str, Any], n: int) -> str:
    """The sentences of the answer that cite source n: context for its library summary."""
    marker = f"[{n}]"
    sents = re.split(r"(?<=[.!?])\s+", data.get("answer") or "")
    hits = [s.replace(marker, "").strip() for s in sents if marker in s]
    return " ".join(hits)[:1500] or (data.get("question") or "")
