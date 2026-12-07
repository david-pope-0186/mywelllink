"""Bring existing workbooks up to the current schema WITHOUT losing rows.

Use after changing a model in backend/app/schema (added, removed or reordered columns,
new sheets, new dropdown values) and bumping SCHEMA_VERSION.

For each workbook it:
  1. builds a fresh workbook from the current schema (formatting, dropdowns, _Schema...)
  2. copies every row from the old workbook, matching columns by NAME
     (new columns start blank; removed columns are reported and kept in the backup)
  3. backs up the old file to data/backups/ and swaps the new one in atomically

Sheets that are new in the schema get their starter rows; sheets that exist keep
exactly their old rows. Values are copied as typed, so nothing is reformatted.

Usage:
    python -m scripts.migrate_workbooks --dry-run    # report only
    python -m scripts.migrate_workbooks
"""

from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from openpyxl import load_workbook  # noqa: E402

from app.schema import SCHEMA_VERSION, WORKBOOK_MODELS  # noqa: E402
from app.storage.excel_io import (  # noqa: E402
    atomic_save, header, is_open_in_excel, read_rows, schema_version, write_rows,
)
from app.storage.locks import FileLock  # noqa: E402
from scripts.build_workbooks import build_workbook, now_iso, write_data_dictionary  # noqa: E402


def plan_sheet(old_ws, columns: list[str]) -> tuple[list[list], list[str], list[str]]:
    old_cols = [c for c in header(old_ws) if c]
    index = {name: i for i, name in enumerate(old_cols)}
    rows = [[vals[index[c]] if c in index else None for c in columns]
            for _, vals in read_rows(old_ws, len(old_cols))]
    added = [c for c in columns if c not in index]
    dropped = [c for c in old_cols if c not in columns]
    return rows, added, dropped


def migrate(key: str, path: Path, backup_dir: Path, dry_run: bool) -> list[str]:
    report: list[str] = []
    old = load_workbook(path)
    report.append(f"{path.name}: schema {schema_version(old)} -> {SCHEMA_VERSION}")
    models = WORKBOOK_MODELS[key]
    plans = {}
    for m in models:
        if m.SHEET not in old.sheetnames:
            report.append(f"  + new sheet {m.SHEET} (starter rows only)")
            continue
        rows, added, dropped = plan_sheet(old[m.SHEET], m.columns())
        plans[m.SHEET] = rows
        line = f"  {m.SHEET}: {len(rows)} rows kept"
        if added:
            line += f"; new columns {added}"
        if dropped:
            line += f"; REMOVED columns {dropped} (values stay in the backup)"
        report.append(line)
    known = {m.SHEET for m in models} | {"_About", "_Schema", "_Lookups"}
    for name in old.sheetnames:
        if name not in known:
            report.append(f"  - sheet {name} is not in the schema (kept in the backup only)")
    if dry_run:
        return report

    tmp = path.with_name(f".{path.stem}.migrating.xlsx")
    build_workbook(key, tmp, now_iso())
    new = load_workbook(tmp)
    for m in models:
        if m.SHEET in plans:
            write_rows(new[m.SHEET], len(m.columns()), plans[m.SHEET])

    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"{key}_{datetime.now():%Y%m%d-%H%M%S}_pre-migrate.xlsx"
    shutil.copy2(path, backup)
    atomic_save(new, path)
    tmp.unlink(missing_ok=True)
    report.append(f"  backup {backup}")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", default=str(ROOT / "data"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--docs", default=str(ROOT / "docs" / "DATA_DICTIONARY.md"))
    args = ap.parse_args(argv)
    out_dir = Path(args.out_dir)

    for key in WORKBOOK_MODELS:
        path = out_dir / f"{key}.xlsx"
        if not path.exists():
            print(f"skip {path.name}: not found (run scripts.build_workbooks)")
            continue
        if is_open_in_excel(path):
            print(f"STOP: {path.name} is open in Excel. Close it and run again.")
            return 1
        lock = FileLock(path)
        lock.acquire()  # fails if the app or the daily run is writing
        try:
            print("\n".join(migrate(key, path, out_dir / "backups", args.dry_run)))
        finally:
            lock.release()
    if not args.dry_run:
        write_data_dictionary(Path(args.docs), now_iso())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
