"""Collect new items from every active source (build step 4).

Usage:
    python -m scripts.collect                      # since each source's last success (7 days first time)
    python -m scripts.collect --only "Federal Register" KFF
    python -m scripts.collect --since-days 30      # look further back for every source
    python -m scripts.collect --no-manual          # skip data/manual/inbox

Raw items land in data/raw/YYYY-MM-DD/<source_id>/; every request is logged in the
FetchLog sheet and the run in IngestRuns.
"""

from __future__ import annotations

import argparse
import logging
import sys
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

from dotenv import load_dotenv  # noqa: E402

from app.storage import open_stores  # noqa: E402
from ingest.collect import run_collection  # noqa: E402
from ingest.http import PoliteClient  # noqa: E402
from ingest.raw_store import RawStore  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="+", metavar="TEXT", help="sources whose name contains any of these")
    ap.add_argument("--since-days", type=int, help="ignore last-success dates; look back this many days")
    ap.add_argument("--lookback-days", type=int, default=7, help="first-run look-back (default 7)")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--run-type", default="manual", choices=["daily", "priority", "backfill", "manual"])
    ap.add_argument("--no-manual", action="store_true")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    load_dotenv(ROOT / ".env")
    settings = tomllib.loads((ROOT / "config" / "settings.toml").read_text(encoding="utf-8"))
    raw = RawStore(ROOT / settings["storage"]["raw_dir"])
    client = PoliteClient(settings["ingest"]["user_agent"], settings["ingest"]["per_domain_delay_seconds"])
    wanted = [t.lower() for t in args.only] if args.only else None
    since = (datetime.now(timezone.utc) - timedelta(days=args.since_days)) if args.since_days else None

    try:
        with open_stores() as stores:
            s = run_collection(
                stores, client, raw, run_type=args.run_type, lookback_days=args.lookback_days,
                since_override=since, workers=args.workers,
                only=(lambda src: any(t in src.name.lower() for t in wanted)) if wanted else None,
                manual_root=None if args.no_manual else ROOT / "data" / "manual")
    finally:
        client.close()

    print(f"\nRun {s.run_id}: {s.sources_run} sources collected, {s.sources_failed} failed, "
          f"{s.sources_skipped} skipped (no collector); {s.items_found} items found, "
          f"{s.items_new} new raw files" + (f", {s.manual_items} manual" if s.manual_items else ""))
    for f in s.failures[:30]:
        print(f"  ! {f}")
    return 0 if s.sources_failed < max(1, s.sources_run) else 1


if __name__ == "__main__":
    raise SystemExit(main())
