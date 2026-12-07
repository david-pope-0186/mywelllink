"""Safe writes to the content workbook from the web app (admin console, research saves).

The app normally reads content.xlsx read-only, because the daily run writes it. An edit
briefly takes the workbook's lock, applies the change, saves, releases the lock and
reloads the app's snapshot, so the change shows at once. If the daily run (or another
process) holds the lock, or the workbook is open in Excel, the edit is refused with a
clear message instead of waiting or losing work.

`config/sources_seed.csv` is the master list of sources (scripts/discover_sources.py
rebuilds the Sources sheet from it), so source changes made here are written there too.
"""

from __future__ import annotations

import csv
import io
import os
import threading
from pathlib import Path
from typing import Any, Callable, TypeVar

from app.repositories.base import StorageError
from app.schema import CONTENT_MODELS
from app.storage.excel_store import ExcelStore, WorkbookOpenInExcel
from app.storage.factory import Stores
from app.storage.locks import StoreLocked

from .library import Library

T = TypeVar("T")


class ContentBusy(Exception):
    """The content workbook can't be written right now (message is for the person)."""


class ContentEditor:
    def __init__(self, content_path: Path, library: Library, lock: threading.Lock | None = None):
        self.path = Path(content_path)
        self.library = library
        self.lock = lock or threading.Lock()

    def edit(self, fn: Callable[[Stores], T]) -> T:
        with self.lock:
            try:
                store = ExcelStore(self.path, CONTENT_MODELS, autoflush_seconds=None)
            except StoreLocked:
                raise ContentBusy("The daily library update is running. Please try again in a few minutes.") from None
            try:
                result = fn(Stores(store, store))
                store.flush()
            except WorkbookOpenInExcel:
                raise ContentBusy(f"{self.path.name} is open in Excel. Close it and try again.") from None
            finally:
                try:
                    store.close()
                except StorageError:
                    pass
        self.library.reload_if_changed()
        return result


# ---- the sources master list ---------------------------------------------------------------------
SEED_COLUMNS = ["name", "homepage_url", "feed_urls", "api_endpoint", "api_date_path", "publisher_type",
                "authority_score", "access", "topics_hint", "frequency", "method_hint", "notes"]


class SeedFile:
    """Reads and writes config/sources_seed.csv, keeping its columns and other rows as they are."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def _read(self) -> tuple[list[str], list[dict[str, str]]]:
        if not self.path.exists():
            return list(SEED_COLUMNS), []
        with open(self.path, newline="", encoding="utf-8-sig") as f:
            r = csv.DictReader(f)
            return list(r.fieldnames or SEED_COLUMNS), list(r)

    def _write(self, cols: list[str], rows: list[dict[str, str]]) -> None:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(buf.getvalue(), encoding="utf-8")
        os.replace(tmp, self.path)

    def has(self, name: str) -> bool:
        return any((r.get("name") or "").strip().lower() == name.strip().lower() for r in self._read()[1])

    def upsert(self, name: str, **fields: Any) -> None:
        cols, rows = self._read()
        for c in fields:
            if c not in cols:
                cols.append(c)
        clean = {k: ("" if v is None else str(v)) for k, v in fields.items()}
        for r in rows:
            if (r.get("name") or "").strip().lower() == name.strip().lower():
                r.update(clean)
                break
        else:
            rows.append({"name": name, **clean})
        self._write(cols, rows)
