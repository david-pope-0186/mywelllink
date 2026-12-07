"""Manual items: editors drop CSV files into data/manual/inbox/ for sources we cannot
collect automatically (blocked sites, newsletters, paywalled articles they read).

CSV columns (header row required; only source_name, title and url are mandatory):
    source_name, title, url, published_at, summary, type_hint

`source_name` must match a name in the Sources sheet. Processed files move to
data/manual/done/; rows with problems are listed in data/manual/done/<file>.errors.txt.
"""

from __future__ import annotations

import csv
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from app.schema.content import Source

from ..text import clean_text, parse_any_date
from .base import RawItem

TEMPLATE_HEADER = ["source_name", "title", "url", "published_at", "summary", "type_hint"]


@dataclass
class ManualResult:
    items: list[RawItem] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)


def ensure_folders(root: Path) -> None:
    (root / "inbox").mkdir(parents=True, exist_ok=True)
    (root / "done").mkdir(parents=True, exist_ok=True)
    template = root / "TEMPLATE.csv"
    if not template.exists():
        template.write_text(",".join(TEMPLATE_HEADER) + "\n", encoding="utf-8")


def collect_manual(root: Path, sources: list[Source], *, move: bool = True) -> ManualResult:
    ensure_folders(root)
    by_name = {s.name.lower(): s for s in sources}
    result = ManualResult()
    for path in sorted((root / "inbox").glob("*.csv")):
        errors: list[str] = []
        with open(path, newline="", encoding="utf-8-sig") as f:
            for n, row in enumerate(csv.DictReader(f), start=2):
                row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
                src = by_name.get(row.get("source_name", "").lower())
                if not src:
                    errors.append(f"line {n}: unknown source_name {row.get('source_name')!r}")
                    continue
                if not row.get("title") or not row.get("url", "").startswith("http"):
                    errors.append(f"line {n}: title and a full http(s) url are required")
                    continue
                result.items.append(RawItem(
                    source_id=src.source_id, title=clean_text(row["title"], 500),
                    url=row["url"], published_at=parse_any_date(row.get("published_at")),
                    summary=clean_text(row.get("summary"), 2000),
                    type_hint=row.get("type_hint") or None, collection_method="manual",
                    fetched_url=f"manual:{path.name}",
                    retrieved_at=datetime.now(timezone.utc).replace(microsecond=0)))
        result.errors += [f"{path.name} {e}" for e in errors]
        result.files.append(path.name)
        if move:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            dest = root / "done" / f"{path.stem}_{stamp}{path.suffix}"
            shutil.move(str(path), dest)
            if errors:
                dest.with_suffix(".errors.txt").write_text("\n".join(errors) + "\n", encoding="utf-8")
    return result
