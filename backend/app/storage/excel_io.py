"""Low-level helpers shared by the Excel store, the workbook builder and migrations."""

from __future__ import annotations

import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from openpyxl.utils import get_column_letter
from openpyxl.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet

VERSION_RE = re.compile(r"Schema version (\S+)")


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def to_cell(value: Any) -> Any:
    """Python value -> stored Excel value (ISO text dates, Y/N booleans)."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "Y" if value else "N"
    if isinstance(value, datetime):
        return iso(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def from_cell(value: Any) -> Any:
    """Stored Excel value -> something the Pydantic model can validate."""
    if isinstance(value, str):
        value = value.strip()
        return value or None
    if isinstance(value, float) and value.is_integer():
        return int(value)  # Excel turns typed IDs/counts into floats
    return value


def lock_file_for(path: Path) -> Path:
    """Excel's own 'owner' file, present while someone has the workbook open."""
    return path.with_name(f"~${path.name}")


def is_open_in_excel(path: Path) -> bool:
    return lock_file_for(path).exists()


def header(ws: Worksheet) -> list[str]:
    return [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))] if ws.max_row else []


def read_rows(ws: Worksheet, ncols: int) -> Iterable[tuple[int, list[Any]]]:
    """Yield (excel_row_number, values) for every non-empty data row."""
    for r, values in enumerate(ws.iter_rows(min_row=2, max_col=ncols, values_only=True), start=2):
        vals = [from_cell(v) for v in values]
        if any(v is not None for v in vals):
            yield r, vals


def write_rows(ws: Worksheet, ncols: int, rows: list[list[Any]]) -> None:
    """Replace all data rows (keeps the header, formatting, dropdowns and table)."""
    old_last = ws.max_row
    for r, values in enumerate(rows, start=2):
        for c, v in enumerate(values, start=1):
            ws.cell(row=r, column=c).value = to_cell(v)
    new_last = len(rows) + 1
    if old_last > new_last:
        ws.delete_rows(new_last + 1, old_last - new_last)
    resize_table(ws, ncols, len(rows))


def resize_table(ws: Worksheet, ncols: int, nrows: int) -> None:
    ref = f"A1:{get_column_letter(ncols)}{max(2, nrows + 1)}"
    for table in ws.tables.values():
        table.ref = ref
        if table.autoFilter is not None:
            table.autoFilter.ref = ref


def schema_version(wb: Workbook) -> str | None:
    if "_About" not in wb.sheetnames:
        return None
    m = VERSION_RE.search(str(wb["_About"]["A3"].value or ""))
    return m.group(1) if m else None


def atomic_save(wb: Workbook, path: Path) -> None:
    """Save to a temp file next to the target, then swap it in, so readers and
    crashes never leave a half-written workbook."""
    tmp = path.with_name(f".{path.stem}.saving.xlsx")
    wb.save(tmp)
    try:
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
