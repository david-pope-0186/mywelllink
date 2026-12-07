"""Add researched items (and events) to the content workbook, with full provenance.

Used for one-off research sweeps, such as the Marketing collection: Claude searched the web,
wrote each synopsis in its own words and recorded every item as JSON. This script
  1. adds any missing topic rows from the seeds (e.g. new marketing sub-topics),
  2. copies each JSON file to data/raw/<today>/curated/ (the raw record of what was found),
  3. adds one Resource per new link (links already in the library are skipped), with its
     topic and role links, under a new manual IngestRun,
  4. adds events (skipping ones already listed with the same title and start date),
  5. refreshes the Catalogue counts.

JSON: a list of objects. Items have title, url, publisher, published_date, resource_type,
subtopics, other_topics, roles, synopsis, key_points, what_to_do, impact, impact_reason,
reading_time_min and optionally jurisdiction. Events have title, organizer, event_kind,
format, start_date, end_date, timezone, location, registration_url, cost, subtopics,
description.

Usage:
    python -m scripts.load_curated FILE.json [FILE.json ...] [--topic T12] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

from app.storage.factory import load_settings  # noqa: E402
from app.schema import content as C  # noqa: E402
from app.schema.lookups import LOOKUPS  # noqa: E402
from app.schema.seeds import topics as seed_topics  # noqa: E402
from app.storage.excel_store import ExcelStore  # noqa: E402
from app.storage.factory import Stores  # noqa: E402
from ingest.process import Processor, load_taxonomy  # noqa: E402
from ingest.raw_store import RawStore  # noqa: E402
from ingest.text import canonical_url  # noqa: E402

MODEL_NOTE = "claude-opus-5-5 (curated web research)"


def _domain(url: str | None) -> str:
    host = (urlparse(url or "").hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _date(s: Any) -> date | None:
    if not s:
        return None
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def _local_morning(d: date, tz: str | None) -> datetime:
    """9 am at the venue, stored in UTC (so the day shows correctly in US time zones)."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.combine(d, time(9), ZoneInfo(tz or "America/New_York")).astimezone(timezone.utc)
    except Exception:   # no time-zone data on this PC: midday UTC is the same day across the US
        return datetime.combine(d, time(14), timezone.utc)


class Loader:
    def __init__(self, stores: Stores, raw_dir: Path, topic_root: str, dry_run: bool):
        self.s = stores
        self.raw_dir = raw_dir
        self.root = topic_root
        self.dry = dry_run
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.notes: list[str] = []
        self.types = {t.name.lower(): t.resource_type_id for t in stores.repo(C.ResourceType).list()}
        self.topic_ids = {t.topic_id for t in stores.repo(C.Topic).list()}
        self.role_ids = {r.role_id for r in stores.repo(C.Role).list()}
        self.by_domain: dict[str, C.Source] = {}
        for src in stores.repo(C.Source).list():
            for u in (src.homepage_url, src.feed_url):
                d = _domain(u)
                if d and (d not in self.by_domain or src.active):
                    self.by_domain[d] = src
        self.known_urls = {r.canonical_url or canonical_url(r.url or "") for r in stores.repo(C.Resource).list()}

    # ---- topics ---------------------------------------------------------------------------
    def ensure_topics(self) -> int:
        repo = self.s.repo(C.Topic)
        added = 0
        for row in seed_topics():
            if row["topic_id"] != self.root and row.get("parent_topic_id") != self.root:
                continue
            existing = repo.get(row["topic_id"])
            if existing is None:
                if not self.dry:
                    repo.add(row)
                self.topic_ids.add(row["topic_id"])
                added += 1
            elif row["topic_id"] == self.root and row.get("description") and existing.description != row["description"]:
                if not self.dry:
                    repo.update(self.root, description=row["description"])
        return added

    def _source(self, url: str) -> C.Source | None:
        parts = _domain(url).split(".")
        for i in range(len(parts) - 1):
            src = self.by_domain.get(".".join(parts[i:]))
            if src is not None:
                return src
        return None

    # ---- items ----------------------------------------------------------------------------
    def add_item(self, x: dict[str, Any], run_id: str, raw_rel: str) -> str | None:
        url = (x.get("url") or "").strip()
        title = (x.get("title") or "").strip()
        if not url.startswith("http") or not title or not (urlparse(url).path.strip("/") or urlparse(url).query):
            self.notes.append(f"skipped (no page link): {title or url}")
            return None
        canon = canonical_url(url)
        if canon in self.known_urls:
            self.notes.append(f"already in the library: {title}")
            return None
        self.known_urls.add(canon)
        type_id = self.types.get((x.get("resource_type") or "Article").lower()) or self.types.get("article")
        subs = [t for t in x.get("subtopics") or [] if t in self.topic_ids and t.startswith(self.root + "-")]
        others = [t for t in x.get("other_topics") or [] if t in self.topic_ids and t != self.root]
        topics = list(dict.fromkeys([*subs, self.root, *others]))
        roles = list(dict.fromkeys(r for r in (x.get("roles") or []) + ["R-MKT"] if r in self.role_ids))
        impact = x.get("impact") if x.get("impact") in LOOKUPS["impact"] else "Medium"
        juris = x.get("jurisdiction") if x.get("jurisdiction") in LOOKUPS["jurisdiction"] else None
        published = _date(x.get("published_date"))
        src = self._source(url)
        points = [p.strip() for p in x.get("key_points") or [] if p and p.strip()][:3]
        if self.dry:
            return "RES-(dry run)"
        res = self.s.repo(C.Resource).add({
            "title": title[:500], "url": url, "canonical_url": canon, "resource_type_id": type_id,
            "source_id": src.source_id if src else None,
            "publisher": (x.get("publisher") or (src.name if src else _domain(url)))[:200],
            "collection_method": "llm_discovery", "ingest_run_id": run_id,
            "retrieved_at": self.now,
            "published_at": datetime.combine(published, time(12), timezone.utc) if published else None,
            "raw_path": raw_rel, "last_seen_at": self.now, "access": src.access if src else None,
            "full_text_stored": False, "language": "en",
            "synopsis": (x.get("synopsis") or "").strip() or None, "synopsis_model": MODEL_NOTE,
            "synopsis_basis": "abstract_only", "synopsis_created_at": self.now,
            "key_points": "\n".join(points) or None, "what_to_do": (x.get("what_to_do") or "").strip() or None,
            "jurisdiction": juris, "impact": impact, "impact_reason": x.get("impact_reason"),
            "reading_time_min": x.get("reading_time_min") if isinstance(x.get("reading_time_min"), int) else None,
            "is_new": True, "published_to_app_at": self.now, "featured": False,
            "needs_review": False, "quality_score": 0.8, "is_active": True,
        })
        for i, t in enumerate(topics):
            self.s.repo(C.ResourceTopic).add({"resource_id": res.resource_id, "topic_id": t,
                                              "relevance": "primary" if i == 0 else "secondary",
                                              "assigned_by": "llm_search"})
        for r in roles:
            self.s.repo(C.ResourceRole).add({"resource_id": res.resource_id, "role_id": r,
                                             "assigned_by": "llm_search"})
        if src:
            self.s.repo(C.Source).update(src.source_id, items_total=(src.items_total or 0) + 1)
            src.items_total = (src.items_total or 0) + 1
        return res.resource_id

    # ---- events ---------------------------------------------------------------------------
    def add_event(self, x: dict[str, Any]) -> str | None:
        start = _date(x.get("start_date"))
        title = (x.get("title") or "").strip()
        if not start or not title:
            self.notes.append(f"event skipped (no date): {title}")
            return None
        if start < self.now.date():
            self.notes.append(f"event skipped (already happened): {title}")
            return None
        repo = self.s.repo(C.Event)
        for e in repo.list():
            if e.title.strip().lower() == title.lower() and e.start_at and e.start_at.date() == start:
                self.notes.append(f"event already listed: {title}")
                return None
        end = _date(x.get("end_date"))
        subs = [t for t in x.get("subtopics") or [] if t in self.topic_ids]
        topics = list(dict.fromkeys([self.root, f"{self.root}-15", *subs]))
        topics = [t for t in topics if t in self.topic_ids]
        kind = x.get("event_kind") if x.get("event_kind") in LOOKUPS["event_kind"] else "conference"
        fmt = x.get("format") if x.get("format") in LOOKUPS["event_format"] else None
        cost = x.get("cost") if x.get("cost") in LOOKUPS["cost"] else None
        if self.dry:
            return "EVT-(dry run)"
        e = repo.add({
            "title": title[:300], "organizer": x.get("organizer"), "event_kind": kind, "format": fmt,
            "start_at": _local_morning(start, x.get("timezone")),
            "end_at": _local_morning(end, x.get("timezone")) if end else None,
            "timezone": x.get("timezone"), "location": x.get("location"),
            "registration_url": x.get("registration_url"), "cost": cost,
            "topics": ";".join(topics), "description": (x.get("description") or "").strip() or None,
        })
        return e.event_id


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--topic", default="T12", help="level-1 topic every item belongs to (default T12, Marketing)")
    ap.add_argument("--dry-run", action="store_true", help="check the files and report; change nothing")
    ap.add_argument("--root", type=Path, default=ROOT, help="project folder (for test copies)")
    args = ap.parse_args(argv)

    cfg = load_settings(args.root / "config" / "settings.toml")["storage"]
    content_path = args.root / cfg["content_workbook"]
    raw_dir = args.root / cfg["raw_dir"]
    batches = []
    for f in args.files:
        data = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            print(f"{f}: expected a JSON list")
            return 1
        batches.append((f, data))

    store = ExcelStore(content_path, C.CONTENT_MODELS, autoflush_seconds=None, readonly=args.dry_run)
    try:
        stores = Stores(store, store)
        ld = Loader(stores, raw_dir, args.topic, args.dry_run)
        n_topics = ld.ensure_topics()
        run_id = "RUN-(dry run)"
        if not args.dry_run:
            run_id = stores.repo(C.IngestRun).add({
                "run_type": "manual", "started_at": ld.now, "status": "running",
                "steps_completed": "curated_research"}).run_id
        day = ld.now.strftime("%Y-%m-%d")
        added, events, seen = [], [], 0
        for f, rows in batches:
            rel = f"{day}/curated/{f.name}"
            if not args.dry_run:
                (raw_dir / day / "curated").mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, raw_dir / rel)
            for x in rows:
                seen += 1
                if x.get("start_date") is not None and x.get("registration_url") is not None:
                    eid = ld.add_event(x)
                    if eid:
                        events.append(eid)
                else:
                    rid = ld.add_item(x, run_id, rel)
                    if rid:
                        added.append(rid)
        if not args.dry_run:
            proc = Processor(stores, RawStore(raw_dir), None, taxonomy=load_taxonomy(stores), progress=lambda _: None)
            proc._refresh_catalogue()
            stores.repo(C.IngestRun).update(
                run_id, finished_at=datetime.now(timezone.utc).replace(microsecond=0), status="success",
                items_found=seen, items_new=len(added), items_dup=seen - len(added) - len(events),
                errors="; ".join(ld.notes)[:2000] or None)
            store.flush()
    finally:
        store.close()
    print(f"{'Would add' if args.dry_run else 'Added'} {n_topics} topic(s), {len(added)} item(s), "
          f"{len(events)} event(s) from {seen} record(s){'' if args.dry_run else f' (run {run_id})'}.")
    for n in ld.notes:
        print("  -", n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
