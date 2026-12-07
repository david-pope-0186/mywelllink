"""Run every collector once: the "collect" step of the daily update (PLAN 5A.1).

For each active source it asks the right collector for items since the source's last
successful run, saves each item as a raw JSON file, logs every HTTP request in FetchLog,
updates the source's health fields and records the whole run in IngestRuns.
De-duplication against the library and enrichment happen in the next step (build step 5).
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from app.schema.content import FetchLog, IngestRun, Source
from app.storage.factory import Stores

from .collectors import CollectError, RawItem, RecordingClient, collector_for
from .collectors.base import FetchInfo
from .collectors.manual import collect_manual
from .http import PoliteClient
from .raw_store import RawStore
from .text import canonical_url

log = logging.getLogger(__name__)


@dataclass
class SourceOutcome:
    source: Source
    items: list[RawItem] = field(default_factory=list)
    fetches: list[FetchInfo] = field(default_factory=list)
    error: str | None = None
    state: dict[str, Any] = field(default_factory=dict)
    skipped: bool = False


@dataclass
class RunSummary:
    run_id: str
    sources_run: int = 0
    sources_failed: int = 0
    sources_skipped: int = 0
    items_found: int = 0
    items_new: int = 0
    manual_items: int = 0
    failures: list[str] = field(default_factory=list)
    per_source: list[tuple[str, int, int, str | None]] = field(default_factory=list)


def collectable(source: Source) -> bool:
    return bool(source.active) or source.check_status == "page_only"


def run_collection(
    stores: Stores,
    client: PoliteClient,
    raw: RawStore,
    *,
    run_type: str = "manual",
    lookback_days: int = 7,
    since_override: datetime | None = None,
    only: Callable[[Source], bool] | None = None,
    workers: int = 8,
    manual_root: Path | None = None,
    progress: Callable[[str], None] = print,
    run_id: str | None = None,
    attempts: int = 1,
    backoff_seconds: list[float] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> RunSummary:
    """Collect every chosen source in parallel.

    `run_id`: record into an existing IngestRuns row (the daily run) instead of a new one.
    `attempts` / `backoff_seconds`: try a failing source again after a pause; only the
    final outcome counts, so one bad night adds one failed day, not three.
    """
    sources_repo = stores.repo(Source)
    started = datetime.now(timezone.utc).replace(microsecond=0)
    own_run = run_id is None
    if own_run:
        run_id = stores.repo(IngestRun).add({"run_type": run_type, "started_at": started,
                                             "status": "running"}).run_id
    summary = RunSummary(run_id)
    chosen = sources_repo.list(filter=lambda s: collectable(s) and (only is None or only(s)),
                               order_by="source_id")
    pauses = list(backoff_seconds or [])

    def work(src: Source) -> SourceOutcome:
        collector = collector_for(src)
        if collector is None:
            return SourceOutcome(src, skipped=True)
        since = since_override or src.last_success_at or (started - timedelta(days=lookback_days))
        fetches: list[FetchInfo] = []
        for attempt in range(1, max(1, attempts) + 1):
            rc = RecordingClient(client)
            state = raw.load_state(src.source_id)
            out = SourceOutcome(src, state=state)
            try:
                out.items = collector.collect(src, since, rc, state)
            except CollectError as e:
                out.error = str(e)
            except Exception as e:  # a bug in one collector must not stop the run
                log.exception("collector failed for %s", src.name)
                out.error = f"unexpected {type(e).__name__}: {e}"
            fetches += rc.fetches
            if not out.error or attempt >= attempts:
                break
            sleep(pauses[min(attempt - 1, len(pauses) - 1)] if pauses else 0)
        out.fetches = fetches
        if out.error and attempts > 1:
            out.error = f"{out.error} (after {attempts} tries)"
        return out

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(work, s) for s in chosen]
        for n, fut in enumerate(as_completed(futures), 1):
            out = fut.result()
            _record(stores, raw, run_id, started, out, summary)
            status = "skip" if out.skipped else ("FAIL" if out.error else "ok")
            progress(f"[{n:>3}/{len(chosen)}] {status:<4} {len(out.items):>4} items  {out.source.name}"
                     + (f"  ({out.error})" if out.error else ""))

    if manual_root is not None:
        manual = collect_manual(manual_root, sources_repo.list())
        for item in manual.items:
            _, written = raw.save(item)
            summary.items_found += 1
            summary.items_new += int(written)
        summary.manual_items = len(manual.items)
        summary.failures += [f"manual: {e}" for e in manual.errors]
        if manual.files:
            progress(f"manual: {len(manual.items)} items from {len(manual.files)} file(s)")

    if own_run:
        status = ("failed" if summary.sources_run and summary.sources_failed == summary.sources_run
                  else "partial" if summary.sources_failed else "success")
        stores.repo(IngestRun).update(
            run_id, finished_at=datetime.now(timezone.utc).replace(microsecond=0), status=status,
            steps_completed="collect", sources_run=summary.sources_run,
            sources_failed=summary.sources_failed, items_found=summary.items_found,
            items_new=summary.items_new, errors="; ".join(summary.failures)[:2000] or None)
    return summary


def _record(stores: Stores, raw: RawStore, run_id: str, started: datetime,
            out: SourceOutcome, summary: RunSummary) -> None:
    src = out.source
    if out.skipped:
        summary.sources_skipped += 1
        return
    summary.sources_run += 1

    new = 0
    seen: set[str] = set()
    for item in out.items:
        key = canonical_url(item.url)
        if key in seen:
            continue
        seen.add(key)
        _, written = raw.save(item)
        new += int(written)
    found = len(seen)
    summary.items_found += found
    summary.items_new += new
    summary.per_source.append((src.name, found, new, out.error))

    fetch_repo = stores.repo(FetchLog)
    for i, f in enumerate(out.fetches):
        fetch_repo.add({"ingest_run_id": run_id, "source_id": src.source_id,
                        "url_requested": f.url, "started_at": f.started_at,
                        "http_status": f.status, "bytes": f.bytes,
                        "error_message": f.error or None,
                        "items_found": found if i == 0 else None,
                        "items_new": new if i == 0 else None})

    now = datetime.now(timezone.utc).replace(microsecond=0)
    if out.error:
        summary.sources_failed += 1
        summary.failures.append(f"{src.name}: {out.error}")
        stores.repo(Source).update(src.source_id, last_checked_at=now,
                                   consecutive_failures=(src.consecutive_failures or 0) + 1)
        return
    newest = max((i.published_at for i in out.items if i.published_at), default=None)
    last_item = max(filter(None, [src.last_item_at, newest]), default=None)
    stores.repo(Source).update(
        src.source_id, last_checked_at=now,
        last_success_at=started,  # next run collects from the start of this one: no gaps
        consecutive_failures=0, last_item_at=last_item)
    raw.save_state(src.source_id, out.state)
