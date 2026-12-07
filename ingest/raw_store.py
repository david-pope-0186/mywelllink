"""Raw copies of everything collected: data/raw/YYYY-MM-DD/<source_id>/<url-key>.json.

These files are the evidence trail behind each Resource (its `raw_path`), so any item
can be traced back to exactly what the source published and when we fetched it.
Also keeps small per-source state files (e.g. links already seen on a listing page).
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from .collectors.base import RawItem
from .text import url_key


class RawStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def path_for(self, item: RawItem) -> Path:
        day = item.retrieved_at.strftime("%Y-%m-%d")
        return self.root / day / item.source_id / f"{url_key(item.url)}.json"

    def save(self, item: RawItem) -> tuple[Path, bool]:
        """Write the item. Returns (path, written); an identical copy already saved
        today is not rewritten."""
        path = self.path_for(item)
        data = item.to_json()
        if path.exists():
            try:
                if json.loads(path.read_text(encoding="utf-8")).get("content_hash") == data["content_hash"]:
                    return path, False
            except ValueError:
                pass
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
        return path, True

    def items_for_day(self, day: datetime | str) -> list[dict]:
        folder = self.root / (day if isinstance(day, str) else day.strftime("%Y-%m-%d"))
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*/*.json"))]

    # ---- per-source state ----------------------------------------------------------
    def _state_path(self, source_id: str) -> Path:
        return self.root / "_state" / f"{source_id}.json"

    def load_state(self, source_id: str) -> dict:
        p = self._state_path(source_id)
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save_state(self, source_id: str, state: dict) -> None:
        p = self._state_path(source_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
        os.replace(tmp, p)
