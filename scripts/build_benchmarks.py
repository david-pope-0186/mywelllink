"""Build peer benchmarks from CMS data (build step 13).

Usage:
    python -m scripts.build_benchmarks            # download, compute, write (about 1-2 minutes)
    python -m scripts.build_benchmarks --offline  # recompute from the last downloaded copies

Writes the Benchmarks and Reports sheets in content.xlsx, data/benchmarks/hospitals.json
and reports/benchmarks/*.xlsx. The raw downloads are kept in data/raw/benchmarks/ (the
evidence trail). CMS updates these files a few times a year; the daily run rebuilds them
once a month by itself.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

from app.schema import CONTENT_MODELS  # noqa: E402
from app.storage.excel_store import ExcelStore  # noqa: E402
from app.storage.factory import Stores  # noqa: E402
from ingest.benchmarks import build_hospitals, fetch_all, write_outputs  # noqa: E402


def run(root: Path = ROOT, *, offline: bool = False, progress=print, stores: Stores | None = None) -> dict:
    """With `stores`, writes into an already-open content workbook (the daily run)."""
    settings = tomllib.loads((root / "config" / "settings.toml").read_text(encoding="utf-8"))
    raw_dir = root / "data" / "raw" / "benchmarks"
    raw_dir.mkdir(parents=True, exist_ok=True)
    if offline:
        latest = sorted(raw_dir.glob("*.json.gz"))[-1]
        data = json.loads(gzip.decompress(latest.read_bytes()))
    else:
        from ingest.http import PoliteClient

        ing = settings["ingest"]
        client = PoliteClient(ing["user_agent"], ing.get("per_domain_delay_seconds", 3), timeout=90,
                              max_bytes=40_000_000)

        def fetch_json(url: str):
            r = client.get(url)
            if not r.ok:
                raise RuntimeError(f"{url} -> {r.status} {r.error}")
            return json.loads(r.text)

        try:
            progress("Downloading CMS data (politely, one request every few seconds)…")
            cost, general, stars = fetch_all(fetch_json, progress)
        finally:
            client.close()
        data = {"downloaded_at": datetime.now(timezone.utc).isoformat(), "cost": cost, "general": general, "stars": stars}
        (raw_dir / f"{datetime.now():%Y-%m-%d}_cms.json.gz").write_bytes(gzip.compress(json.dumps(data).encode()))

    hospitals = build_hospitals(data["cost"], data["general"], data["stars"])
    ends = sorted({s.get("end_date", "") for s in data["stars"] if s.get("end_date")})
    quality_period = ends[-1][-4:] if ends else ""
    progress(f"{len(hospitals)} hospitals with a full-year cost report")
    if stores is not None:
        out = write_outputs(root, stores, hospitals, quality_period=quality_period)
    else:
        store = ExcelStore(root / settings["storage"]["content_workbook"], CONTENT_MODELS, autoflush_seconds=None)
        try:
            out = write_outputs(root, Stores(store, store), hospitals, quality_period=quality_period)
            store.flush()
        finally:
            store.close()
    progress(f"Benchmarks: {out.benchmarks} cohort rows ({out.period_financial} finances, {out.period_quality} quality); "
             f"reports: {', '.join(out.reports)}")
    return out.__dict__


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="use the last download instead of fetching again")
    args = ap.parse_args(argv)
    run(offline=args.offline)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
