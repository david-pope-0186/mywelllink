"""The content library as the API sees it: a read-only snapshot of content.xlsx.

The web app never writes the content workbook (the daily run and the admin tools do),
so it opens it read-only and takes no lock: the daily run can publish while the app is
up. Every `reload_seconds` a background thread checks whether the file changed; if so
it loads a fresh snapshot (with a new search index) and swaps it in at once, so
requests always see one consistent version.
"""

from __future__ import annotations

import logging
import threading
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from app.schema import CONTENT_MODELS
from app.schema import content as C
from app.storage.excel_store import ExcelStore

from .search import Doc, SearchIndex

log = logging.getLogger(__name__)
IMPACT_RANK = {"High": 3, "Medium": 2, "Low": 1}
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def aware(dt: datetime | date | None) -> datetime | None:
    """Excel drops time zones; everything we store is UTC."""
    if dt is None:
        return None
    if not isinstance(dt, datetime):
        return datetime(dt.year, dt.month, dt.day, tzinfo=timezone.utc)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def split_ids(s: str | None) -> list[str]:
    return [x.strip() for x in (s or "").replace(",", ";").split(";") if x.strip()]


@dataclass
class Snapshot:
    loaded_at: datetime
    file_mtime: float
    resources: dict[str, C.Resource]
    visible: list[C.Resource]
    res_topics: dict[str, list[str]]
    res_roles: dict[str, list[str]]
    res_facilities: dict[str, list[str]]
    topics: dict[str, C.Topic]
    types: dict[str, C.ResourceType]
    roles: dict[str, C.Role]
    facilities: dict[str, C.FacilityType]
    sources: dict[str, C.Source]
    glossary: list[C.GlossaryTerm]
    policies: list[C.PolicyItem]
    policy_by_res: dict[str, C.PolicyItem]
    deadlines: list[C.Deadline]
    events: list[C.Event]
    reports: list[C.Report]
    catalogue: list[C.CatalogueRow]
    clusters: dict[str, list[str]]
    index: SearchIndex
    last_run: C.IngestRun | None = None
    library_updated_at: datetime | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    # ---- helpers used by the routes -------------------------------------------------
    def level1(self, topic_id: str) -> str:
        t = self.topics.get(topic_id)
        return t.parent_topic_id if t and t.parent_topic_id else topic_id

    def topic_matches(self, res_id: str, wanted: set[str]) -> bool:
        """A level-1 topic also matches its sub-topics."""
        for t in self.res_topics.get(res_id, ()):
            if t in wanted or self.level1(t) in wanted:
                return True
        return False

    def published(self, r: C.Resource) -> datetime:
        return aware(r.published_at) or aware(r.published_to_app_at) or _EPOCH

    def appeared(self, r: C.Resource) -> datetime:
        """When it became visible in the app (drives 'New since your last visit')."""
        return aware(r.published_to_app_at) or aware(r.created_at) or _EPOCH


def build_snapshot(path: Path) -> Snapshot:
    mtime = path.stat().st_mtime
    store = ExcelStore(path, CONTENT_MODELS, readonly=True, autoflush_seconds=None)
    try:
        def rows(model):
            return store.repo(model).list()

        resources = {r.resource_id: r for r in rows(C.Resource)}
        visible = [r for r in resources.values() if r.is_active is not False]
        link = lambda model, field: _links(rows(model), field)  # noqa: E731
        res_topics = link(C.ResourceTopic, "topic_id")
        res_roles = link(C.ResourceRole, "role_id")
        res_fac = link(C.ResourceFacilityType, "facility_type_id")
        topics = {t.topic_id: t for t in rows(C.Topic)}
        sources = {s.source_id: s for s in rows(C.Source)}
        glossary = rows(C.GlossaryTerm)
        policies = rows(C.PolicyItem)
        clusters: dict[str, list[str]] = defaultdict(list)
        for r in visible:
            if r.story_cluster_id:
                clusters[r.story_cluster_id].append(r.resource_id)

        syn_groups: list[list[str]] = [[g.term, g.acronym] for g in glossary if g.acronym]
        syn_groups += [[t.name, *split_ids(t.synonyms)] for t in topics.values() if t.synonyms]
        docs = (Doc(r.resource_id, r.title, r.synopsis or "", r.key_points or "", r.what_to_do or "",
                    r.publisher or (sources[r.source_id].name if r.source_id in sources else ""),
                    " ".join(topics[t].name for t in res_topics.get(r.resource_id, ()) if t in topics))
                for r in visible)
        runs = [x for x in rows(C.IngestRun) if x.finished_at and x.status in ("success", "partial")]
        last_run = max(runs, key=lambda x: aware(x.finished_at)) if runs else None
        appeared = [aware(r.published_to_app_at) for r in visible if r.published_to_app_at]
        return Snapshot(
            loaded_at=datetime.now(timezone.utc), file_mtime=mtime,
            resources=resources, visible=visible,
            res_topics=res_topics, res_roles=res_roles, res_facilities=res_fac,
            topics=topics, types={t.resource_type_id: t for t in rows(C.ResourceType)},
            roles={r.role_id: r for r in rows(C.Role)},
            facilities={f.facility_type_id: f for f in rows(C.FacilityType)},
            sources=sources, glossary=glossary, policies=policies,
            policy_by_res={p.resource_id: p for p in policies if p.resource_id},
            deadlines=rows(C.Deadline), events=rows(C.Event), reports=rows(C.Report),
            catalogue=rows(C.CatalogueRow), clusters=dict(clusters),
            index=SearchIndex(docs, syn_groups), last_run=last_run,
            library_updated_at=max(appeared) if appeared else None,
            extra={"offers": rows(C.PartnerOffer),
                   "runs": sorted(rows(C.IngestRun), key=lambda r: r.run_id, reverse=True)[:90],
                   "candidates": rows(C.SourceCandidate),
                   "benchmarks": rows(C.Benchmark),
                   "invalid_rows": store.invalid_rows()},
        )
    finally:
        store.close()


def _links(rows: Iterable[Any], field_name: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = defaultdict(list)
    for x in rows:
        out[x.resource_id].append(getattr(x, field_name))
    return dict(out)


class Library:
    """Holds the current snapshot and swaps in a new one when content.xlsx changes."""

    def __init__(self, path: Path, *, reload_seconds: float = 30.0,
                 on_reload: Callable[[Snapshot], None] | None = None):
        self.path = Path(path)
        self._snap = build_snapshot(self.path)
        self.on_reload = on_reload
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        if reload_seconds:
            self._thread = threading.Thread(target=self._watch, args=(reload_seconds,),
                                            name="library-reload", daemon=True)
            self._thread.start()

    @property
    def snap(self) -> Snapshot:
        return self._snap

    def reload_if_changed(self) -> bool:
        try:
            mtime = self.path.stat().st_mtime
        except OSError:
            return False
        if mtime == self._snap.file_mtime:
            return False
        try:
            new = build_snapshot(self.path)
        except Exception as e:  # keep serving the old snapshot; try again next time
            log.warning("Reloading %s failed (still serving the previous version): %s", self.path.name, e)
            return False
        self._snap = new
        log.info("Library reloaded: %d visible items", len(new.visible))
        if self.on_reload:
            self.on_reload(new)
        return True

    def _watch(self, interval: float) -> None:
        while not self._stop.wait(interval):
            self.reload_if_changed()

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)


# ---- listing and facets (shared by the library, search and policy pages) --------------

FACETS = ("topic", "type", "impact", "jurisdiction", "source", "role", "facility")


def facet_counts(snap: Snapshot, items: list[C.Resource]) -> dict[str, list[dict[str, Any]]]:
    c: dict[str, Counter] = {f: Counter() for f in FACETS}
    for r in items:
        rid = r.resource_id
        for t in {snap.level1(t) for t in snap.res_topics.get(rid, ())}:
            c["topic"][t] += 1
        if r.resource_type_id:
            c["type"][r.resource_type_id] += 1
        if r.impact:
            c["impact"][r.impact] += 1
        if r.jurisdiction:
            c["jurisdiction"][r.jurisdiction] += 1
        if r.source_id:
            c["source"][r.source_id] += 1
        for x in snap.res_roles.get(rid, ()):
            c["role"][x] += 1
        for x in snap.res_facilities.get(rid, ()):
            c["facility"][x] += 1

    names = {
        "topic": lambda k: snap.topics[k].name if k in snap.topics else k,
        "type": lambda k: snap.types[k].name if k in snap.types else k,
        "source": lambda k: snap.sources[k].name if k in snap.sources else k,
        "role": lambda k: snap.roles[k].name if k in snap.roles else k,
        "facility": lambda k: snap.facilities[k].name if k in snap.facilities else k,
    }
    out = {}
    for f, counter in c.items():
        name = names.get(f, lambda k: k)
        order = (sorted(counter, key=lambda k: -IMPACT_RANK.get(k, 0)) if f == "impact"
                 else [k for k, _ in counter.most_common()])
        out[f] = [{"id": k, "name": name(k), "count": counter[k]} for k in order]
    return out
