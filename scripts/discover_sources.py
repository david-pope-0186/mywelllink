"""Phase 0: check every source in config/sources_seed.csv, save the results to the
Sources sheet and write reports/source_coverage.md.

Usage:
    python -m scripts.discover_sources                 # check all, save, report
    python -m scripts.discover_sources --only becker   # names containing "becker"
    python -m scripts.discover_sources --dry-run       # check and report, don't save
    python -m scripts.discover_sources --report-only   # rebuild the report from the sheet

Re-run any time: rows are matched by name, so IDs stay the same. API keys come from
.env ({NAME} placeholders in the seed file); they are never written to the workbook.
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

from dotenv import load_dotenv  # noqa: E402

from app.schema.content import Source, Topic  # noqa: E402
from app.storage import open_stores  # noqa: E402
from ingest.http import PoliteClient  # noqa: E402
from ingest.source_check import SourceChecker, load_seed  # noqa: E402
from ingest.source_registry import (  # noqa: E402
    coverage_report, retire_missing, save_results, write_report,
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", default=str(ROOT / "config" / "sources_seed.csv"))
    ap.add_argument("--report", default=str(ROOT / "reports" / "source_coverage.md"))
    ap.add_argument("--only", nargs="+", metavar="TEXT",
                    help="check only sources whose name contains any of these texts")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report-only", action="store_true")
    args = ap.parse_args(argv)

    load_dotenv(ROOT / ".env")
    settings = tomllib.loads((ROOT / "config" / "settings.toml").read_text(encoding="utf-8"))
    ingest_cfg = settings["ingest"]

    results = []
    all_seeds = load_seed(Path(args.seed))
    if not args.report_only:
        seeds = all_seeds
        if args.only:
            wanted = [t.lower() for t in args.only]
            seeds = [s for s in seeds if any(t in s.name.lower() for t in wanted)]
        print(f"Checking {len(seeds)} sources (one request per site every "
              f"{ingest_cfg['per_domain_delay_seconds']} s)...")
        client = PoliteClient(ingest_cfg["user_agent"], ingest_cfg["per_domain_delay_seconds"])
        checker = SourceChecker(client)
        try:
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                futures = {pool.submit(checker.check, s): s for s in seeds}
                for n, fut in enumerate(as_completed(futures), 1):
                    r = fut.result()
                    results.append(r)
                    print(f"[{n:>3}/{len(seeds)}] {r.status:<15} {r.method:<10} {r.seed.name}")
        finally:
            client.close()

    if args.dry_run:
        for r in sorted(results, key=lambda r: r.seed.name):
            print(f"{r.seed.name}: {r.status} - {r.detail}")
        return 0

    with open_stores() as stores:
        repo = stores.repo(Source)
        if results:
            new, upd = save_results(results, repo)
            print(f"Sources sheet: {new} added, {upd} updated")
        retired = retire_missing({s.name for s in all_seeds}, repo)
        if retired:
            print(f"Switched off (no longer in the seed file): {', '.join(retired)}")
        report = coverage_report(repo.list(), stores.repo(Topic).list())
    write_report(report, Path(args.report))
    print(f"Report: {args.report}")
    print("\n".join(report.splitlines()[6:12]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
