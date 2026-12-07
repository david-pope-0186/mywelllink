"""The daily automatic update (PLAN 5A): one command runs every step in order.

    python -m ingest.run_daily                    # what Task Scheduler runs at 1:00 a.m.
    python -m ingest.run_daily --no-discover      # skip the Claude web-search sweep
    python -m ingest.run_daily --rules-only       # no Claude at all (no cost)
    python -m ingest.run_daily --discover-queries 3 --budget 2

Steps
1. **Lock and back up**: only one daily run at a time; both workbooks are copied to
   data/backups/daily/ first (the newest 14 are kept).
2. **Collect** every source that is due (daily sources every day, weekly sources on their
   weekday or when a week has passed, monthly after a month), each from its own last
   success, so a missed night is caught up. Failing sources are retried with back-off.
3. **Discover** (Claude web search) what the feeds miss: news by topic and new events.
4. **Enrich and publish**: de-duplicate, synopsis and tags, impact, dates, Resources,
   PolicyItems, Deadlines, Events, Catalogue. The web app picks this up within a minute.
5. **Notify**: queue alerts for saved searches, High-impact items and changes; delivered
   now if the web app is not running, otherwise by the web app.
6. **Report**: reports/daily/YYYY-MM-DD.md, the IngestRuns row, and an email to the admin
   in outbox/ if anything failed.

Exit code 0 = success, 1 = partial (some sources failed), 2 = failed or already running.
Settings: config/schedule.json (times, frequencies, retries, discovery, budget).
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
import time
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

from app.schema import ACTIVITY_MODELS, CONTENT_MODELS  # noqa: E402
from app.schema.content import IngestRun, Source  # noqa: E402
from app.storage.excel_store import ExcelStore  # noqa: E402
from app.storage.factory import Stores  # noqa: E402
from app.storage.locks import FileLock, StoreLocked  # noqa: E402

from .collect import collectable, run_collection  # noqa: E402
from .raw_store import RawStore  # noqa: E402

log = logging.getLogger("daily")
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
BACKUPS_KEPT = 14


@dataclass
class DailyResult:
    run_id: str = ""
    status: str = "running"
    steps: list[str] = field(default_factory=list)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    collect: Any = None
    discover: Any = None
    process: Any = None
    notify: Any = None
    notify_note: str = ""
    emails: Any = None
    sources_due: int = 0
    sources_not_due: int = 0
    flagged_failing: list[str] = field(default_factory=list)
    flagged_stale: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    report_path: Path | None = None

    @property
    def cost(self) -> float:
        return sum(getattr(x, "cost_usd", 0.0) or 0.0 for x in (self.discover, self.process))


# ---- which sources are due today ------------------------------------------------------------
def is_due(src: Source, now: datetime, weekly_day: str = "monday") -> bool:
    freq = (src.frequency or "daily").lower()
    if freq == "manual":
        return False
    last = src.last_success_at
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    age = (now - last) if last else None
    if freq == "weekly":
        return age is None or age >= timedelta(days=7) or WEEKDAYS[now.weekday()] == weekly_day.lower()
    if freq == "monthly":
        return age is None or age >= timedelta(days=28)
    return True   # hourly, every_2_hours, daily


# ---- backups ------------------------------------------------------------------------------------
def backup(paths: list[Path], dest: Path, now: datetime, keep: int = BACKUPS_KEPT) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    stamp = now.strftime("%Y-%m-%d_%H%M%S")
    for p in paths:
        if not p.exists():
            continue
        target = dest / f"{stamp}_{p.name}"
        n = 1
        while target.exists():                     # two runs in the same second
            target = dest / f"{stamp}-{n}_{p.name}"
            n += 1
        shutil.copy2(p, target)
        out.append(target)
        old = sorted(dest.glob(f"*_{p.name}"))
        for extra in old[:-keep]:
            extra.unlink(missing_ok=True)
    return out


def backup_sqlite(path: Path, dest: Path, now: datetime, keep: int = BACKUPS_KEPT) -> Path | None:
    """SQLite's own backup API gives a consistent copy even while the web app is using it."""
    import sqlite3

    if not path.exists():
        return None
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / f"{now:%Y-%m-%d_%H%M%S}_{path.name}"
    src = sqlite3.connect(path)
    try:
        out = sqlite3.connect(target)
        with out:
            src.backup(out)
        out.close()
    finally:
        src.close()
    for extra in sorted(dest.glob(f"*_{path.name}"))[:-keep]:
        extra.unlink(missing_ok=True)
    return target


# ---- the run --------------------------------------------------------------------------------------
class DailyRun:
    def __init__(self, root: Path = ROOT, *, settings: dict | None = None, schedule: dict | None = None,
                 client: Any = None, enricher_factory: Callable[[Any, float], Any] | None = None,
                 discoverer_factory: Callable[..., Any] | None = None,
                 progress: Callable[[str], None] = print, sleep: Callable[[float], None] = time.sleep,
                 now: datetime | None = None, benchmarks_builder: Callable[[Path, Any], Any] | None = None):
        self.benchmarks_builder = benchmarks_builder
        self.root = root
        self.settings = settings or tomllib.loads((root / "config" / "settings.toml").read_text(encoding="utf-8"))
        self.schedule = schedule or json.loads((root / "config" / "schedule.json").read_text(encoding="utf-8"))
        self.client = client                      # PoliteClient (made in main() for real runs)
        self.enricher_factory = enricher_factory  # (taxonomy, budget) -> enricher
        self.discoverer_factory = discoverer_factory
        self.progress = progress
        self.sleep = sleep
        self.now = now or datetime.now(timezone.utc).replace(microsecond=0)
        st = self.settings["storage"]
        self.content_path = root / st["content_workbook"]
        self.activity_path = root / st["activity_workbook"]
        self.raw = RawStore(root / st["raw_dir"])
        self.queue = root / st.get("notify_queue", "data/notify_queue")
        self.reports = root / st.get("reports_dir", "reports/daily")
        self.backups = root / st.get("backup_dir", "data/backups") / "daily"

    def run(self, *, discover: bool = True, discover_queries: int | None = None,
            budget: float | None = None, lookback_days: int = 7) -> DailyResult:
        res = DailyResult(started_at=self.now)
        lock = FileLock(self.root / "data" / "daily_run", stale_after_hours=6)
        try:
            lock.acquire()
        except StoreLocked as e:
            res.status = "failed"
            res.errors.append(f"another daily run is in progress ({e})")
            return res
        try:
            self._run(res, discover, discover_queries, budget, lookback_days)
        except Exception as e:   # record the failure; the report still gets written
            log.exception("daily run failed")
            res.status = "failed"
            res.errors.append(f"{type(e).__name__}: {e}")
        finally:
            lock.release()
        res.finished_at = datetime.now(timezone.utc).replace(microsecond=0)
        self._report(res)
        return res

    def _run(self, res: DailyResult, discover: bool, discover_queries: int | None,
             budget: float | None, lookback_days: int) -> None:
        sch = self.schedule
        budget = budget if budget is not None else sch.get("budget", {}).get("max_llm_cost_usd_per_day", 10.0)

        # 1. back up (the password store too, copied safely even while the app runs)
        backup([self.content_path, self.activity_path], self.backups, self.now)
        backup_sqlite(self.root / self.settings.get("auth", {}).get("db", "data/auth.sqlite"), self.backups, self.now)
        res.steps.append("backup")
        self.progress("Backed up the workbooks")

        content = ExcelStore(self.content_path, CONTENT_MODELS, autoflush_seconds=None)
        stores = Stores(content, content)   # this run only touches the content workbook
        try:
            run = stores.repo(IngestRun).add({"run_type": "daily", "started_at": self.now, "status": "running"})
            res.run_id = run.run_id
            self.progress(f"Daily run {run.run_id}")

            # 2. collect what is due
            weekly_day = sch.get("weekly_sources_weekday", "Monday")
            due = lambda s: is_due(s, self.now, weekly_day)  # noqa: E731
            all_sources = [s for s in stores.repo(Source).list() if collectable(s)]
            res.sources_due = sum(1 for s in all_sources if due(s))
            res.sources_not_due = len(all_sources) - res.sources_due
            retries = sch.get("retries", {})
            if self.client is not None:
                res.collect = run_collection(
                    stores, self.client, self.raw, run_type="daily", lookback_days=lookback_days,
                    only=due, run_id=run.run_id, attempts=retries.get("max_attempts", 3),
                    backoff_seconds=retries.get("backoff_seconds", [30, 120, 600]), sleep=self.sleep,
                    manual_root=self.root / "data" / "manual", progress=self.progress)
                res.steps.append("collect")
                content.flush()

            # 3. discover
            spent = 0.0
            if discover and self.discoverer_factory is not None:
                d = sch.get("discovery", {})
                disc = self.discoverer_factory(
                    stores, self.raw, max_queries=discover_queries or d.get("max_searches_per_day", 14),
                    lookback_hours=d.get("lookback_hours", 48), searches_per_query=d.get("searches_per_query", 3),
                    budget_usd=min(budget, d.get("max_cost_usd", budget)))
                res.discover = disc.run(run.run_id, now=self.now)
                spent = res.discover.cost_usd
                res.steps.append("discover")
                content.flush()

            # 4. enrich and publish
            from .process import Processor, load_taxonomy

            tax = load_taxonomy(stores)
            enricher = (self.enricher_factory(tax, max(0.0, budget - spent)) if self.enricher_factory
                        else None)
            if enricher is None:
                from .enrich.rules import RuleEnricher
                enricher = RuleEnricher(tax)
            proc = Processor(stores, self.raw, enricher, taxonomy=tax,
                             workers=self.settings.get("llm", {}).get("enrich_workers", 4), progress=self.progress)
            res.process = proc.run(run_type="daily", run_id=run.run_id)
            res.steps += ["enrich", "publish"]
            content.flush()

            # monthly: peer benchmarks from CMS data (CMS updates them a few times a year)
            if self.benchmarks_builder is not None:
                stamp = self.root / "data" / "benchmarks" / "hospitals.json"
                age = (time.time() - stamp.stat().st_mtime) / 86400 if stamp.exists() else None
                if age is None or age > 30:
                    try:
                        self.benchmarks_builder(self.root, stores)
                        res.steps.append("benchmarks")
                        content.flush()
                    except Exception as e:   # CMS unreachable: keep last month's figures
                        res.errors.append(f"benchmarks not refreshed: {e}")

            # source health flags
            flag_after = sch.get("flag_source_after_failed_days", 3)
            stale_days = sch.get("flag_source_stale_after_days", 30)
            for s in stores.repo(Source).list():
                if not collectable(s):
                    continue
                if (s.consecutive_failures or 0) >= flag_after:
                    res.flagged_failing.append(f"{s.name} ({s.consecutive_failures} days)")
                last = s.last_item_at
                if last and (last if last.tzinfo else last.replace(tzinfo=timezone.utc)) < self.now - timedelta(days=stale_days):
                    res.flagged_stale.append(f"{s.name} (newest item {last:%Y-%m-%d})")

            # finish the IngestRuns row
            c, p, d = res.collect, res.process, res.discover
            failed = c.sources_failed if c else 0
            ran = c.sources_run if c else 0
            res.status = "failed" if ran and failed == ran else "partial" if failed or res.errors else "success"
            errors = (c.failures if c else []) + (p.notes if p else []) + (d.notes if d else []) + res.errors
            stores.repo(IngestRun).update(
                run.run_id, finished_at=datetime.now(timezone.utc).replace(microsecond=0), status=res.status,
                steps_completed=";".join(res.steps + ["notify", "report"]),
                sources_run=ran, sources_failed=failed,
                items_found=(c.items_found if c else 0), items_new=p.new, items_updated=p.updated,
                items_dup=p.duplicates, discovery_searches=(d.searches if d else 0),
                llm_tokens=p.tokens_in + p.tokens_out + ((d.tokens_in + d.tokens_out) if d else 0),
                llm_cost_usd=round(res.cost, 4), errors="; ".join(errors)[:2000] or None,
                report_path=str(self._report_path().relative_to(self.root)).replace("\\", "/"))
            content.flush()
        finally:
            content.close()

        # 5. notify
        from app.services.notifier import process_pending, write_manifest

        write_manifest(self.queue, res.run_id, res.process.new_ids, res.process.changed_ids)
        res.steps.append("notify")
        try:
            activity = ExcelStore(self.activity_path, ACTIVITY_MODELS, autoflush_seconds=None)
        except StoreLocked:
            res.notify_note = "the web app is running; it delivers the alerts within a minute"
        else:
            try:
                from app.services.emails import EmailConfig, Emailer
                from app.services.library import build_snapshot

                snap = build_snapshot(self.content_path)
                res.notify = process_pending(self.queue, snap, activity)
                features, brand, ranking = (self._json("features.json"), self._json("brand.json"),
                                            self._json("ranking.json"))
                if features.get("email_digest", True):
                    res.emails = Emailer(self.root, snap, activity, EmailConfig.from_settings(self.settings, brand),
                                         ranking=ranking, now=self.now).run()
            finally:
                activity.close()
        res.steps.append("report")

    def _json(self, name: str) -> dict:
        try:
            return json.loads((self.root / "config" / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    # ---- 6. report -----------------------------------------------------------------------------------
    def _report_path(self) -> Path:
        return self.reports / f"{self.now:%Y-%m-%d}.md"

    def _report(self, res: DailyResult) -> None:
        c, d, p, n = res.collect, res.discover, res.process, res.notify
        took = (res.finished_at - res.started_at).total_seconds() / 60 if res.finished_at and res.started_at else 0
        lines = [f"## Run {res.run_id or '(not started)'}: {res.status.upper()}",
                 f"Started {res.started_at:%Y-%m-%d %H:%M} UTC, took {took:.1f} min. "
                 f"Steps: {', '.join(res.steps) or 'none'}.", ""]
        if c:
            lines += [f"**Collect:** {c.sources_run} sources due and collected ({res.sources_not_due} not due today), "
                      f"{c.sources_failed} failed; {c.items_found} items seen, {c.items_new} new raw items"
                      + (f", {c.manual_items} from the manual inbox" if c.manual_items else "") + "."]
        if d:
            lines += [f"**Discover:** {d.queries} questions, {d.searches} web searches, {d.findings} findings; "
                      f"{d.saved} new items from known sources; {d.candidates_new} new sites and "
                      f"{d.candidates_seen_again} seen again in SourceCandidates (waiting for approval)."]
        if p:
            models = ", ".join(f"{m} {k}" for m, k in p.by_model.most_common()) or "none"
            lines += [f"**Publish:** {p.raw_seen} raw items looked at; **{p.new} added** "
                      f"({p.hidden} hidden as not relevant), {p.updated} changed, {p.duplicates} already known, "
                      f"{p.clustered} joined a story. Enriched by: {models}."]
        if n:
            lines += [f"**Notify:** {n.total} alerts ({n.saved_search} saved searches, {n.policy_alert} "
                      f"high-impact, {n.item_changed} changes)."]
        elif res.notify_note:
            lines += [f"**Notify:** queued; {res.notify_note}."]
        if res.emails:
            lines += [f"**Emails:** {res.emails.digests} digests and {res.emails.alerts} alert emails written to outbox/emails/."]
        lines += [f"**Cost:** ${res.cost:.2f} (Claude)."]
        if c and c.per_source:
            lines += ["", "| Source | Found | New | Problem |", "|---|---:|---:|---|"]
            for name, found, new, err in sorted(c.per_source, key=lambda r: (r[3] is None, -r[2], r[0])):
                if found or err:
                    lines.append(f"| {name} | {found} | {new} | {err or ''} |")
        if res.flagged_failing:
            lines += ["", "**Failing 3+ days in a row:** " + "; ".join(res.flagged_failing)]
        if res.flagged_stale:
            lines += ["", "**Nothing new for 30+ days:** " + "; ".join(res.flagged_stale[:40])]
        if res.errors:
            lines += ["", "**Errors:** " + "; ".join(res.errors)]
        lines.append("")

        path = self._report_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        head = "" if path.exists() else f"# Daily update {self.now:%Y-%m-%d}\n\n"
        with path.open("a", encoding="utf-8") as f:
            f.write(head + "\n".join(lines) + "\n")
        res.report_path = path
        if res.status != "success":
            self._email_admin(res, "\n".join(lines))

    def _email_admin(self, res: DailyResult, body: str) -> None:
        """Iteration 1 writes emails to outbox/ for review (sending arrives with AWS SES)."""
        try:
            brand = json.loads((self.root / "config" / "brand.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            brand = {}
        msg = EmailMessage()
        msg["To"] = brand.get("support_email", "admin@example.com")
        msg["From"] = brand.get("support_email", "admin@example.com")
        msg["Subject"] = f"[{brand.get('product_name', 'LeaderLink Hub')}] Daily update {res.status}: {res.run_id}"
        msg.set_content(body)
        out = self.root / "outbox"
        out.mkdir(exist_ok=True)
        (out / f"{self.now:%Y%m%d-%H%M}_daily-{res.status}_{res.run_id or 'norun'}.eml").write_bytes(bytes(msg))


# ---- command line ---------------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-discover", action="store_true", help="skip the Claude web-search sweep")
    ap.add_argument("--rules-only", action="store_true", help="never call Claude (no cost)")
    ap.add_argument("--discover-queries", type=int, help="at most this many discovery questions")
    ap.add_argument("--budget", type=float, help="max USD for Claude this run (default: schedule.json)")
    ap.add_argument("--lookback-days", type=int, default=7, help="first-ever collection look-back")
    args = ap.parse_args(argv)

    settings = tomllib.loads((ROOT / "config" / "settings.toml").read_text(encoding="utf-8"))
    logs = ROOT / settings["storage"].get("logs_dir", "data/logs")
    logs.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.FileHandler(logs / f"daily_{stamp}.log", encoding="utf-8"),
                                  logging.StreamHandler(sys.stderr)])
    for noisy in ("httpx", "httpx2", "httpcore", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    def progress(msg: str) -> None:
        log.info(msg)

    from dotenv import load_dotenv

    from .http import PoliteClient

    load_dotenv(ROOT / ".env")
    llm = settings["llm"]
    use_claude = False
    if not args.rules_only:
        from .enrich.claude import credentials_available
        use_claude, why = credentials_available()
        progress(f"Claude: {'available' if use_claude else why}")

    def enricher_factory(tax, budget):
        if not use_claude:
            return None
        from .enrich.claude import ClaudeEnricher
        return ClaudeEnricher(tax, model=llm["model_enrich"], effort_routine=llm["effort_enrich"],
                              effort_policy=llm["effort_policy"], prices=llm.get("prices_per_million"),
                              budget_usd=budget)

    def discoverer_factory(stores, raw, **kw):
        from .discover import Discoverer
        return Discoverer(stores, raw, model=llm.get("model_discover", llm["model_enrich"]),
                          prices=llm.get("prices_per_million"), progress=progress, **kw)

    client = PoliteClient(settings["ingest"]["user_agent"], settings["ingest"]["per_domain_delay_seconds"])
    try:
        def benchmarks_builder(root: Path, stores):
            from scripts.build_benchmarks import run as build
            return build(root, progress=progress, stores=stores)

        runner = DailyRun(ROOT, settings=settings, client=client, enricher_factory=enricher_factory,
                          discoverer_factory=discoverer_factory if use_claude and not args.no_discover else None,
                          progress=progress, benchmarks_builder=benchmarks_builder)
        res = runner.run(discover=not args.no_discover, discover_queries=args.discover_queries,
                         budget=args.budget, lookback_days=args.lookback_days)
    finally:
        client.close()
    progress(f"Done: {res.status}. Report: {res.report_path}")
    return {"success": 0, "partial": 1}.get(res.status, 2)


if __name__ == "__main__":
    raise SystemExit(main())
