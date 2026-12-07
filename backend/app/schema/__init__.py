"""Single source of truth for every sheet/table."""

from .activity import ACTIVITY_MODELS
from .base import SheetModel
from .content import CONTENT_MODELS
from .lookups import LOOKUPS

# Bump when columns change; the app refuses to open a workbook with a different version.
SCHEMA_VERSION = "1.2.0"   # 1.2.0: Organizations.ccn (peer benchmarks)

WORKBOOK_MODELS: dict[str, list[type[SheetModel]]] = {
    "content": CONTENT_MODELS,
    "activity": ACTIVITY_MODELS,
}

__all__ = [
    "ACTIVITY_MODELS", "CONTENT_MODELS", "LOOKUPS", "SCHEMA_VERSION", "SheetModel",
    "WORKBOOK_MODELS",
]
