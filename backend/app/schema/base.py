"""Shared building blocks for sheet models.

Every Excel sheet (and, later, every AWS table) is described by one Pydantic model.
The same model drives: the workbook headers, the _Schema sheet, dropdown validation,
the data dictionary, API validation and, in Phase 6, the SQL schema.
"""

from __future__ import annotations

import types
from datetime import date, datetime
from typing import Any, ClassVar, Literal, Union, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.fields import FieldInfo

from .lookups import LOOKUPS

Workbook = Literal["content", "activity"]


def col(
    description: str,
    *,
    lookup: str | None = None,
    required: bool = False,
    example: Any = None,
    default: Any = None,
) -> Any:
    """Declare a column. `lookup` names a list in lookups.LOOKUPS used for dropdowns."""
    extra: dict[str, Any] = {}
    if lookup:
        extra["lookup"] = lookup
    if example is not None:
        extra["example"] = example
    return Field(
        default=... if required else default,
        description=description,
        json_schema_extra=extra or None,
    )


class SheetModel(BaseModel):
    """Base class for one sheet/table. Subclasses set the ClassVars below."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    SHEET: ClassVar[str]
    WORKBOOK: ClassVar[Workbook]
    DESCRIPTION: ClassVar[str]
    ID_FIELD: ClassVar[str | None] = None
    ID_PREFIX: ClassVar[str | None] = None  # e.g. "RES-" -> RES-000001
    ID_WIDTH: ClassVar[int] = 6             # digits after the prefix
    ID_UUID: ClassVar[bool] = False         # True: new IDs are random UUIDs

    created_at: datetime | None = col("When the row was created (UTC, ISO 8601).")
    updated_at: datetime | None = col("When the row was last changed (UTC, ISO 8601).")

    @model_validator(mode="after")
    def check_dropdown_values(self) -> "SheetModel":
        """Values of dropdown columns must come from their list in lookups.py."""
        for name, info in type(self).model_fields.items():
            extra = info.json_schema_extra
            lk = extra.get("lookup") if isinstance(extra, dict) else None
            value = getattr(self, name)
            if lk and value not in (None, "") and value not in LOOKUPS[lk]:
                raise ValueError(f"{name}={value!r} is not in the {lk} list")
        return self

    @classmethod
    def key_fields(cls) -> tuple[str, ...]:
        """Fields that identify a row: the ID column, or for link sheets every
        required column (e.g. resource_id + topic_id)."""
        if cls.ID_FIELD:
            return (cls.ID_FIELD,)
        return tuple(n for n, f in cls.model_fields.items() if f.is_required())

    def key(self) -> str | tuple[str, ...]:
        vals = tuple(getattr(self, f) for f in self.key_fields())
        return vals[0] if len(vals) == 1 else vals

    @classmethod
    def columns(cls) -> list[str]:
        """Column order: the ID first, then fields as declared, timestamps last."""
        names = [n for n in cls.model_fields if n not in ("created_at", "updated_at")]
        if cls.ID_FIELD and cls.ID_FIELD in names:
            names.remove(cls.ID_FIELD)
            names.insert(0, cls.ID_FIELD)
        return names + ["created_at", "updated_at"]


def _base_type(annotation: Any) -> Any:
    """Strip Optional / `X | None` to get the underlying type."""
    origin = get_origin(annotation)
    if origin in (Union, types.UnionType):
        args = [a for a in get_args(annotation) if a is not type(None)]
        return args[0] if len(args) == 1 else str
    return annotation


def field_type_name(info: FieldInfo) -> str:
    t = _base_type(info.annotation)
    return {
        str: "text",
        int: "integer",
        float: "number",
        bool: "yes/no",
        datetime: "datetime",
        date: "date",
    }.get(t, "text")


def field_lookup(info: FieldInfo) -> str | None:
    extra = info.json_schema_extra
    if isinstance(extra, dict):
        lk = extra.get("lookup")
        if lk:
            return str(lk)
    if _base_type(info.annotation) is bool:
        return "yes_no"
    return None


def field_example(info: FieldInfo) -> Any:
    extra = info.json_schema_extra
    return extra.get("example") if isinstance(extra, dict) else None
