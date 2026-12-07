"""Turn raw collected items into library Resources (PLAN 5A.2 steps 3-7).

normalize -> already have it? -> enrich (synopsis, tags, impact, What to do, dates)
          -> publish (Resource + topic/role/facility links + PolicyItem, Deadlines, Event)
          -> refresh the Catalogue sheet and the run record.

Raw files that have been handled are listed in data/raw/_state/_processed.json, so each
run only looks at what is new. `re_enrich` upgrades items that were enriched by the rules
(no API key at the time) once Claude is available.
"""

from __future__ import annotations

import json
import logging
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

from app.schema.content import (
    CatalogueRow, Deadline, Event, FacilityType, FetchLog, IngestRun, ItemChange, PolicyItem,
    Resource, ResourceFacilityType, ResourceRole, ResourceTopic, ResourceType, Role, Source, Topic,
)
from app.storage.factory import Stores

from .enrich.claude import EnricherUnavailable
from .enrich.rules import RuleEnricher
from .enrich.schema import Enrichment, Taxonomy
from .raw_store import RawStore
from .text import canonical_url, redact_url

log = logging.getLogger(__name__)
NEW_BADGE_DAYS = 7
CLUSTER_WINDOW_DAYS = 10
TITLE_STOP = {"the", "a", "an", "of", "for", "to", "in", "on", "and", "with", "as", "at", "by", "is"}
POLICY_TYPES = {"Regulation - proposed rule", "Regulation - final rule", "Guidance / FAQ",
                "Legislation / bill", "Enforcement action / settlement", "Court decision"}
RULE_STAGE = {"Regulation - proposed rule": "proposed", "Regulation - final rule": "final",
              "Guidance / FAQ": "guidance"}


@dataclass
class ProcessSummary:
    run_id: str
    raw_seen: int = 0
    new: int = 0
    updated: int = 0
    duplicates: int = 0
    clustered: int = 0
    hidden: int = 0
    re_enriched: int = 0
    by_model: Counter = field(default_factory=Counter)
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    notes: list[str] = field(default_factory=list)
    new_ids: list[str] = field(default_factory=list)       # visible items added (for alerts)
    changed_ids: list[str] = field(default_factory=list)   # items whose content changed


def title_key(title: str) -> str | None:
    words = [w for w in re.findall(r"[a-z0-9]+", (title or "").lower()) if w not in TITLE_STOP]
    return " ".join(words[:10]) if len(words) >= 4 else None


def load_taxonomy(stores: Stores) -> Taxonomy:
    return Taxonomy.from_rows(stores.repo(Topic).list(), stores.repo(Role).list(),
                              stores.repo(FacilityType).list(), stores.repo(ResourceType).list())


class Processor:
    def __init__(self, stores: Stores, raw: RawStore, enricher: Any, *, taxonomy: Taxonomy | None = None,
                 workers: int = 4, progress: Callable[[str], None] = print):
        self.stores = stores
        self.raw = raw
        self.tax = taxonomy or load_taxonomy(stores)
        self.enricher = enricher
        self.rules = RuleEnricher(self.tax)
        self.workers = workers
        self.progress = progress
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.sources = {s.source_id: s for s in stores.repo(Source).list()}

    # ---- bookkeeping ----------------------------------------------------------------
    def _processed_path(self) -> Path:
        return self.raw.root / "_state" / "_processed.json"

    def _load_processed(self) -> set[str]:
        try:
            return set(json.loads(self._processed_path().read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return set()

    def _save_processed(self, done: set[str]) -> None:
        p = self._processed_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(sorted(done)), encoding="utf-8")

    def _pending_raw(self, done: set[str]) -> list[tuple[str, dict]]:
        out = []
        for p in sorted(self.raw.root.glob("20*/*/*.json")):
            rel = p.relative_to(self.raw.root).as_posix()
            if rel in done:
                continue
            try:
                out.append((rel, json.loads(p.read_text(encoding="utf-8"))))
            except ValueError:
                log.warning("unreadable raw file %s", rel)
        out.sort(key=lambda r: r[1].get("retrieved_at") or "")
        return out

    # ---- enrichment with graceful fallback ---------------------------------------------
    def _enrich_all(self, items: list[tuple[str, dict]], summary: ProcessSummary) -> list[Enrichment]:
        unavailable: list[str] = []

        def one(entry: tuple[str, dict]) -> Enrichment:
            item = entry[1]
            src = self.sources.get(item.get("source_id"))
            if not unavailable:
                try:
                    return self.enricher.enrich(item, src)
                except EnricherUnavailable as e:
                    unavailable.append(str(e))
            return self.rules.enrich(item, src)

        results: list[Enrichment] = []
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            for n, e in enumerate(pool.map(one, items), 1):
                results.append(e)
                if n % 25 == 0 or n == len(items):
                    self.progress(f"  enriched {n}/{len(items)}")
        if unavailable:
            summary.notes.append(f"Claude unavailable, rules used instead: {unavailable[0]}")
        for e in results:
            summary.by_model[e.model] += 1
            summary.tokens_in += e.tokens_in
            summary.tokens_out += e.tokens_out
            summary.cost_usd += e.cost_usd
        return results

    # ---- main entry points -------------------------------------------------------------------
    def run(self, *, run_type: str = "manual", limit: int | None = None,
            run_id: str | None = None, only: set[str] | None = None) -> ProcessSummary:
        """With `run_id`, the work is part of a run someone else records (the daily run),
        so no IngestRuns row is created or finished here. With `only`, just those raw files
        (paths relative to data/raw) are handled, e.g. citations a member saved."""
        own_run = run_id is None
        if own_run:
            run_id = self.stores.repo(IngestRun).add({"run_type": run_type, "started_at": self.now,
                                                      "status": "running"}).run_id
        run = SimpleNamespace(run_id=run_id)
        summary = ProcessSummary(run.run_id)
        res_repo = self.stores.repo(Resource)

        expired = res_repo.list({"is_new": True, "published_to_app_at":
                                 lambda d: d is not None and d < self.now - timedelta(days=NEW_BADGE_DAYS)})
        for r in expired:
            res_repo.update(r.resource_id, is_new=False)

        done = self._load_processed()
        pending = self._pending_raw(done)
        if only is not None:
            pending = [p for p in pending if p[0] in only]
        if limit:
            pending = pending[:limit]
        summary.raw_seen = len(pending)
        self.progress(f"{len(pending)} raw items to look at")

        by_url = {r.canonical_url: r for r in res_repo.list() if r.canonical_url}
        fresh: list[tuple[str, dict]] = []
        batch_urls: set[str] = set()
        for rel, item in pending:
            canon = canonical_url(item["url"])
            existing = by_url.get(canon)
            if existing:
                self._seen_again(existing, rel, item, run.run_id, summary)
                done.add(rel)
            elif canon in batch_urls:
                summary.duplicates += 1
                done.add(rel)
            else:
                batch_urls.add(canon)
                fresh.append((rel, item))

        self.progress(f"{len(fresh)} new, {summary.updated} changed, {summary.duplicates} already in the library")
        enrichments = self._enrich_all(fresh, summary) if fresh else []
        fetch_ids = self._fetch_index()
        clusters = self._cluster_index()
        for (rel, item), e in zip(fresh, enrichments):
            self._publish(rel, item, e, run.run_id, fetch_ids, clusters, summary)
            done.add(rel)

        self._save_processed(done)
        self._refresh_catalogue()
        if own_run:
            self._finish(run.run_id, summary, "normalize;dedupe;enrich;publish")
        return summary

    def re_enrich(self, *, model_prefix: str = "rules", limit: int | None = None,
                  refresh_same: bool = False) -> ProcessSummary:
        """Enrich again the resources whose synopsis came from `model_prefix` (e.g. rules).
        With refresh_same, results from the same enricher are written too (after the
        rules themselves were improved)."""
        run = self.stores.repo(IngestRun).add({"run_type": "manual", "started_at": self.now,
                                               "status": "running"})
        summary = ProcessSummary(run.run_id)
        res_repo = self.stores.repo(Resource)
        targets = res_repo.list({"synopsis_model": lambda m: (m or "").startswith(model_prefix)},
                                order_by="published_at", descending=True, limit=limit)
        items = []
        for r in targets:
            try:
                items.append((r.raw_path, json.loads((self.raw.root / r.raw_path).read_text(encoding="utf-8"))))
            except (OSError, ValueError, TypeError):
                summary.notes.append(f"{r.resource_id}: raw file missing, skipped")
        self.progress(f"{len(items)} resources to enrich again")
        enrichments = self._enrich_all(items, summary)
        by_raw = {r.raw_path: r for r in targets}
        for (rel, item), e in zip(items, enrichments):
            res = by_raw[rel]
            if e.model.startswith(model_prefix) and not refresh_same:
                continue   # still rules (model unavailable): leave as is
            res_repo.update(res.resource_id, **self._resource_fields(item, e))
            self._write_derived(res.resource_id, item, e)
            summary.re_enriched += 1
        self._refresh_catalogue()
        self._finish(run.run_id, summary, "enrich")
        return summary

    # ---- steps -----------------------------------------------------------------------------
    def _seen_again(self, existing: Resource, rel: str, item: dict, run_id: str, summary: ProcessSummary) -> None:
        repo = self.stores.repo(Resource)
        changes: dict[str, Any] = {"last_seen_at": self.now}
        if item.get("content_hash") and item["content_hash"] != existing.content_hash:
            if item.get("title") and item["title"] != existing.title:
                self.stores.repo(ItemChange).add({"resource_id": existing.resource_id, "detected_at": self.now,
                                                  "field_changed": "title", "old_value": existing.title,
                                                  "new_value": item["title"]})
                changes["title"] = item["title"]
            self.stores.repo(ItemChange).add({"resource_id": existing.resource_id, "detected_at": self.now,
                                              "field_changed": "content", "old_value": existing.content_hash,
                                              "new_value": item["content_hash"]})
            changes.update(content_hash=item["content_hash"], last_changed_at=self.now, raw_path=rel)
            summary.updated += 1
            summary.changed_ids.append(existing.resource_id)
        else:
            summary.duplicates += 1
        repo.update(existing.resource_id, **changes)

    def _fetch_index(self) -> dict[tuple[str, str], str]:
        index: dict[tuple[str, str], str] = {}
        for f in self.stores.repo(FetchLog).list(order_by="fetch_id"):
            if f.source_id and f.url_requested:
                index[(f.source_id, f.url_requested)] = f.fetch_id
        return index

    def _cluster_index(self) -> dict[str, list[Resource]]:
        index: dict[str, list[Resource]] = defaultdict(list)
        cutoff = self.now - timedelta(days=60)
        for r in self.stores.repo(Resource).list({"published_to_app_at": lambda d: d is None or d >= cutoff}):
            key = title_key(r.title)
            if key:
                index[key].append(r)
        return index

    def _resource_fields(self, item: dict, e: Enrichment) -> dict[str, Any]:
        needs_review = e.model.startswith("rules") or e.confidence < 0.6 or e.impact == "High"
        return dict(
            synopsis=e.synopsis, synopsis_model=e.model, synopsis_basis=e.basis,
            synopsis_created_at=self.now, key_points="\n".join(e.key_points) or None,
            what_to_do=e.what_to_do,
            resource_type_id=self.tax.resource_types.get(e.resource_type or ""),
            jurisdiction=e.jurisdiction, impact=e.impact, impact_reason=e.impact_reason,
            status=e.status, reading_time_min=e.reading_time_min,
            needs_review=needs_review, review_status="pending" if needs_review else None,
            quality_score=round(e.confidence, 2), is_active=e.is_relevant)

    def _publish(self, rel: str, item: dict, e: Enrichment, run_id: str,
                 fetch_ids: dict, clusters: dict[str, list[Resource]], summary: ProcessSummary) -> None:
        src = self.sources.get(item.get("source_id"))
        extra = item.get("extra") or {}
        publisher = (extra.get("agencies") or [None])[0] or extra.get("agency") or (src.name if src else None)
        fetched = redact_url(item.get("fetched_url") or "")
        res_repo = self.stores.repo(Resource)

        # syndicated copies / same story from another source -> one story cluster
        cluster_id, key = None, title_key(item.get("title", ""))
        if key and clusters.get(key):
            published = _dt(item.get("published_at")) or self.now
            for other in clusters[key]:
                when = other.published_at or other.published_to_app_at or self.now
                if abs((published - when).days) <= CLUSTER_WINDOW_DAYS:
                    cluster_id = other.story_cluster_id or other.resource_id
                    if not other.story_cluster_id:
                        res_repo.update(other.resource_id, story_cluster_id=cluster_id)
                        other.story_cluster_id = cluster_id
                    summary.clustered += 1
                    break

        res = res_repo.add({
            "title": item["title"], "url": item["url"], "canonical_url": canonical_url(item["url"]),
            "source_id": item.get("source_id"), "publisher": publisher,
            "collection_method": item.get("collection_method"),
            "fetch_id": fetch_ids.get((item.get("source_id"), fetched)),
            "ingest_run_id": run_id, "retrieved_at": item.get("retrieved_at"),
            "published_at": item.get("published_at"), "raw_path": rel,
            "content_hash": item.get("content_hash"), "last_seen_at": self.now,
            "story_cluster_id": cluster_id, "access": src.access if src else None,
            "full_text_stored": False, "author": item.get("author"), "language": "en",
            "is_new": True, "published_to_app_at": self.now, "featured": False,
            **self._resource_fields(item, e),
        })
        if key:
            clusters[key].append(res)
        if not e.is_relevant:
            summary.hidden += 1
        self._supersede(res, item, e)
        self._write_derived(res.resource_id, item, e)
        if src:
            self.stores.repo(Source).update(src.source_id, items_total=(src.items_total or 0) + 1)
            src.items_total = (src.items_total or 0) + 1
        summary.new += 1
        if e.is_relevant:
            summary.new_ids.append(res.resource_id)

    def _supersede(self, res: Resource, item: dict, e: Enrichment) -> None:
        """A final rule replaces the proposed rule with the same docket or RIN."""
        if e.resource_type != "Regulation - final rule":
            return
        extra = item.get("extra") or {}
        keys = set(extra.get("docket_ids") or []) | set(extra.get("rin") or [])
        if not keys:
            return
        for p in self.stores.repo(PolicyItem).list({"rule_stage": "proposed"}):
            if p.docket_id and (set(p.docket_id.split(";")) & keys) and p.resource_id != res.resource_id:
                self.stores.repo(Resource).update(res.resource_id, supersedes_resource_id=p.resource_id)
                break

    def _write_derived(self, resource_id: str, item: dict, e: Enrichment) -> None:
        """Topic/role/facility links, PolicyItem, Deadlines and Event for one resource
        (replacing any earlier ones, so re-enrichment stays consistent)."""
        s = self.stores
        assigned = "rule" if e.model.startswith("rules") else "llm"
        for repo_model in (ResourceTopic, ResourceRole, ResourceFacilityType):
            repo = s.repo(repo_model)
            for row in repo.list({"resource_id": resource_id}):
                repo.delete(row.key())
        for i, t in enumerate(e.topic_ids):
            s.repo(ResourceTopic).add({"resource_id": resource_id, "topic_id": t,
                                       "relevance": "primary" if i == 0 else "secondary",
                                       "assigned_by": assigned})
        for r in e.role_ids:
            s.repo(ResourceRole).add({"resource_id": resource_id, "role_id": r, "assigned_by": assigned})
        for f in e.facility_type_ids:
            s.repo(ResourceFacilityType).add({"resource_id": resource_id, "facility_type_id": f,
                                              "assigned_by": assigned})

        extra = item.get("extra") or {}
        dockets = list(extra.get("docket_ids") or ([extra["docket_id"]] if extra.get("docket_id") else []))
        policy_repo = s.repo(PolicyItem)
        policy = policy_repo.first({"resource_id": resource_id})
        if e.resource_type in POLICY_TYPES or e.status:
            fields = {
                "resource_id": resource_id,
                "agency": (extra.get("agencies") or [None])[0] or extra.get("agency"),
                "docket_id": ";".join(dockets) or None,
                "rule_stage": RULE_STAGE.get(e.resource_type or "") or ("notice" if extra.get("document_type") == "Notice" else None),
                "status": e.status, "comment_deadline": e.comment_deadline,
                "effective_date": e.effective_date, "compliance_date": e.compliance_date,
                "citation": ";".join(extra.get("rin") or []) or None,
                "what_to_do": e.what_to_do,
                "affected_facility_types": ";".join(e.facility_type_ids) or None,
                "jurisdiction": e.jurisdiction, "impact": e.impact,
            }
            if policy:
                policy_repo.update(policy.policy_id, **{k: v for k, v in fields.items() if k != "resource_id"})
                policy_id = policy.policy_id
            else:
                policy_id = policy_repo.add(fields).policy_id
        else:
            policy_id = None
            if policy:
                policy_repo.delete(policy.policy_id)

        dl_repo = s.repo(Deadline)
        for d in dl_repo.list({"resource_id": resource_id}):
            dl_repo.delete(d.deadline_id)
        for kind, when, what in (("comment", e.comment_deadline, "Comments due"),
                                 ("effective", e.effective_date, "Takes effect"),
                                 ("compliance", e.compliance_date, "Compliance required")):
            if when:
                dl_repo.add({"resource_id": resource_id, "policy_id": policy_id, "deadline_type": kind,
                             "due_date": when, "description": f"{what}: {item['title'][:200]}",
                             "jurisdiction": e.jurisdiction})

        ev_repo = s.repo(Event)
        for ev in ev_repo.list({"resource_id": resource_id}):
            ev_repo.delete(ev.event_id)
        if e.event_start:
            title = item["title"]
            kind = next((k for k in ("webinar", "workshop", "conference", "forum", "podcast")
                         if k in title.lower()), "other")
            src = self.sources.get(item.get("source_id"))
            ev_repo.add({"resource_id": resource_id, "title": title[:300],
                         "organizer": src.name if src else None, "event_kind": kind,
                         "format": e.event_format,
                         "start_at": datetime.combine(e.event_start, datetime.min.time(), timezone.utc),
                         "end_at": datetime.combine(e.event_end, datetime.min.time(), timezone.utc) if e.event_end else None,
                         "location": e.event_location, "registration_url": item["url"],
                         "topics": ";".join(e.topic_ids) or None, "description": e.synopsis})

    def _refresh_catalogue(self) -> None:
        s = self.stores
        cat = s.repo(CatalogueRow)
        for row in cat.list():
            cat.delete(row.key())
        active = {r.resource_id: r for r in s.repo(Resource).list({"is_active": True})}
        groups: dict[tuple[str, str], list[Resource]] = defaultdict(list)
        type_names = {v: k for k, v in self.tax.resource_types.items()}
        for r in active.values():
            if r.resource_type_id:
                groups[("resource_type", r.resource_type_id)].append(r)
            if r.source_id:
                groups[("source", r.source_id)].append(r)
        for model, dim, col in ((ResourceTopic, "topic", "topic_id"), (ResourceRole, "role", "role_id"),
                                (ResourceFacilityType, "facility_type", "facility_type_id")):
            for link in s.repo(model).list():
                if link.resource_id in active:
                    groups[(dim, getattr(link, col))].append(active[link.resource_id])
        names = {"resource_type": type_names, "topic": self.tax.topics, "role": self.tax.roles,
                 "facility_type": self.tax.facility_types,
                 "source": {k: v.name for k, v in self.sources.items()}}
        for (dim, key), rows in sorted(groups.items()):
            dates = [r.published_at for r in rows if r.published_at]
            cat.add({"dimension": dim, "key_id": key, "name": names[dim].get(key),
                     "item_count": len(rows), "newest_published_at": max(dates) if dates else None})

    def _finish(self, run_id: str, summary: ProcessSummary, steps: str) -> None:
        self.stores.repo(IngestRun).update(
            run_id, finished_at=datetime.now(timezone.utc).replace(microsecond=0), status="success",
            steps_completed=steps, items_found=summary.raw_seen,
            items_new=summary.new, items_updated=summary.updated + summary.re_enriched,
            items_dup=summary.duplicates, llm_tokens=summary.tokens_in + summary.tokens_out,
            llm_cost_usd=round(summary.cost_usd, 4), errors="; ".join(summary.notes)[:2000] or None)


def _dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
