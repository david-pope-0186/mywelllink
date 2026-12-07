"""Turn collected raw items into library Resources (build step 5).

Usage:
    python -m scripts.process                 # Claude if credentials work, else rules
    python -m scripts.process --rules-only    # never call the API
    python -m scripts.process --re-enrich     # upgrade items the rules enriched, using Claude
    python -m scripts.process --budget 2.50   # stop calling Claude after this many dollars

Claude needs ANTHROPIC_API_KEY in .env (or an `ant auth login`). The model and effort come
from config/settings.toml; the default spending cap per run is the daily LLM budget in
config/schedule.json. Anything not enriched by Claude falls back to the rules and is
flagged for review.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

from dotenv import load_dotenv  # noqa: E402

from app.storage import open_stores  # noqa: E402
from ingest.enrich.claude import ClaudeEnricher, credentials_available  # noqa: E402
from ingest.enrich.rules import RuleEnricher  # noqa: E402
from ingest.process import Processor, load_taxonomy  # noqa: E402
from ingest.raw_store import RawStore  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rules-only", action="store_true", help="do not call the Claude API")
    ap.add_argument("--re-enrich", action="store_true", help="upgrade rule-enriched items with Claude")
    ap.add_argument("--limit", type=int, help="handle at most this many items")
    ap.add_argument("--budget", type=float, help="max USD to spend on Claude this run")
    ap.add_argument("--run-type", default="manual", choices=["daily", "priority", "backfill", "manual"])
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    load_dotenv(ROOT / ".env")
    settings = tomllib.loads((ROOT / "config" / "settings.toml").read_text(encoding="utf-8"))
    schedule = json.loads((ROOT / "config" / "schedule.json").read_text(encoding="utf-8"))
    llm = settings["llm"]
    budget = args.budget if args.budget is not None else schedule["budget"]["max_llm_cost_usd_per_day"]

    use_claude = False
    if not args.rules_only:
        use_claude, why = credentials_available()
        print(f"Claude: {'available, model ' + llm['model_enrich'] if use_claude else why}")
    if args.re_enrich and not use_claude and not args.rules_only:
        print("Re-enrichment needs Claude (or --rules-only to re-apply improved rules); nothing done.")
        return 1

    raw = RawStore(ROOT / settings["storage"]["raw_dir"])
    with open_stores() as stores:
        tax = load_taxonomy(stores)
        enricher = (ClaudeEnricher(tax, model=llm["model_enrich"], effort_routine=llm["effort_enrich"],
                                   effort_policy=llm["effort_policy"], prices=llm.get("prices_per_million"),
                                   budget_usd=budget)
                    if use_claude else RuleEnricher(tax))
        proc = Processor(stores, raw, enricher, taxonomy=tax, workers=llm.get("enrich_workers", 4))
        if args.re_enrich:
            s = proc.re_enrich(limit=args.limit, refresh_same=not use_claude)
        else:
            s = proc.run(run_type=args.run_type, limit=args.limit)

    print(f"\nRun {s.run_id}: {s.raw_seen} raw items looked at; {s.new} added to the library "
          f"({s.hidden} hidden as not relevant), {s.updated} changed, {s.duplicates} duplicates, "
          f"{s.clustered} joined a story cluster" + (f", {s.re_enriched} re-enriched" if s.re_enriched else ""))
    if s.by_model:
        print("Enriched by: " + ", ".join(f"{m} {n}" for m, n in s.by_model.most_common()))
    if s.cost_usd:
        print(f"Claude usage: {s.tokens_in:,} input + {s.tokens_out:,} output tokens, about ${s.cost_usd:.2f}")
    for n in s.notes:
        print(f"  note: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
