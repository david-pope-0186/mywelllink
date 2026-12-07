"""Open the content and activity stores named in config/settings.toml.

    from app.storage import open_stores
    from app.schema.content import Resource

    with open_stores() as stores:
        new_items = stores.repo(Resource).list({"is_new": True}, order_by="published_at",
                                               descending=True)

Switching `storage.backend` to "aws" (Phase 6) will return AWS-backed stores with the
same interface; nothing that calls `open_stores()` needs to change.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from app.repositories.base import Repository, Store
from app.schema import ACTIVITY_MODELS, CONTENT_MODELS
from app.schema.base import SheetModel

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SETTINGS = ROOT / "config" / "settings.toml"
T = TypeVar("T", bound=SheetModel)


def load_settings(path: Path | None = None) -> dict:
    with open(path or DEFAULT_SETTINGS, "rb") as f:
        return tomllib.load(f)


@dataclass
class Stores:
    content: Store
    activity: Store

    def repo(self, model: type[T]) -> Repository[T]:
        """Route a model to the store that holds it."""
        return (self.content if model.WORKBOOK == "content" else self.activity).repo(model)

    def flush(self) -> None:
        self.content.flush()
        self.activity.flush()

    def close(self) -> None:
        try:
            self.content.close()
        finally:
            self.activity.close()

    def __enter__(self) -> "Stores":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def open_stores(
    settings_path: Path | None = None,
    *,
    readonly: bool = False,
    autoflush_seconds: float | None = 2.0,
    root: Path = ROOT,
) -> Stores:
    cfg = load_settings(settings_path)["storage"]
    backend = cfg.get("backend", "excel")
    if backend != "excel":
        raise NotImplementedError(f"storage.backend = {backend!r} arrives in Phase 6 (AWS)")

    from .excel_store import ExcelStore

    content = ExcelStore(root / cfg["content_workbook"], CONTENT_MODELS,
                         readonly=readonly, autoflush_seconds=autoflush_seconds)
    try:
        activity = ExcelStore(root / cfg["activity_workbook"], ACTIVITY_MODELS,
                              readonly=readonly, autoflush_seconds=autoflush_seconds)
    except Exception:
        content.close()
        raise
    return Stores(content, activity)
