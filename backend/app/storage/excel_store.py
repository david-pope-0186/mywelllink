"""Excel implementation of the repository interface (iteration 1).

How it works
------------
* On open, the whole workbook is read into memory and every row is validated by its
  Pydantic model. Reads are served from memory, so they are fast.
* Writes change memory at once and mark the sheet "dirty". A background thread
  (the single writer) saves dirty sheets every `autoflush_seconds`, so many quick
  writes become one save. `flush()` saves immediately; `close()` saves and unlocks.
* Saves are atomic (temp file + rename) and never happen while the workbook is open
  in Excel; changes simply wait for the next try.
* A lock file stops a second process (e.g. the daily run while the app is running)
  from writing the same workbook.
* Rows an editor typed that fail validation are kept untouched and written back
  as they were; they are listed in `store.invalid_rows()` for the admin console.
"""

from __future__ import annotations

import logging
import re
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, TypeVar

from openpyxl import load_workbook
from pydantic import ValidationError

from app.repositories.base import (
    DuplicateKey, Key, NotFound, ReadOnlyStore, Repository, StorageError, Store, Where,
)
from app.schema import SCHEMA_VERSION
from app.schema.base import SheetModel

from .excel_io import (
    atomic_save, header, is_open_in_excel, read_rows, schema_version, utc_now, write_rows,
)
from .locks import FileLock

log = logging.getLogger(__name__)
T = TypeVar("T", bound=SheetModel)


class SchemaMismatch(StorageError):
    pass


class WorkbookOpenInExcel(StorageError):
    pass


class UnsavedChanges(StorageError):
    pass


@dataclass
class InvalidRow:
    sheet: str
    excel_row: int
    values: list[Any]
    error: str


class _Table:
    def __init__(self, model: type[SheetModel], ws):
        self.model = model
        self.ws = ws
        self.columns = model.columns()
        self.rows: dict[Key, SheetModel] = {}
        self.invalid: list[InvalidRow] = []
        self.counter = 0
        self.dirty = False
        self._id_re = (re.compile(re.escape(model.ID_PREFIX) + r"(\d+)$")
                       if model.ID_PREFIX else None)

    def note_id(self, value: Any) -> None:
        if self._id_re and isinstance(value, str):
            m = self._id_re.match(value)
            if m:
                self.counter = max(self.counter, int(m.group(1)))

    def new_id(self) -> str:
        m = self.model
        if m.ID_UUID:
            return str(uuid.uuid4())
        if not m.ID_PREFIX:
            raise ValueError(f"{m.SHEET}: {m.ID_FIELD} must be supplied (no automatic IDs)")
        self.counter += 1
        return f"{m.ID_PREFIX}{self.counter:0{m.ID_WIDTH}d}"

    def as_rows(self) -> list[list[Any]]:
        out = [[getattr(item, c) for c in self.columns] for item in self.rows.values()]
        out += [bad.values for bad in self.invalid]  # keep editors' rows as typed
        return out


def _normalize_key(model: type[SheetModel], key: Key) -> Key:
    n = len(model.key_fields())
    if n == 1:
        return key[0] if isinstance(key, tuple) else key
    if not isinstance(key, tuple) or len(key) != n:
        raise ValueError(f"{model.SHEET} key is {model.key_fields()}; got {key!r}")
    return key


def _matches(item: SheetModel, where: Where) -> bool:
    for field, cond in where.items():
        value = getattr(item, field)
        if callable(cond):
            if not cond(value):
                return False
        elif isinstance(cond, (list, tuple, set, frozenset)):
            if value not in cond:
                return False
        elif value != cond:
            return False
    return True


class ExcelRepository(Repository[T]):
    def __init__(self, store: "ExcelStore", table: _Table):
        self.store = store
        self.table = table
        self.model = table.model  # type: ignore[assignment]

    # ---- reads -----------------------------------------------------------------
    def get(self, key: Key) -> T | None:
        with self.store._lock:
            item = self.table.rows.get(_normalize_key(self.model, key))
            return item.model_copy() if item else None  # type: ignore[return-value]

    def list(self, where: Where | None = None, *, filter: Callable[[T], bool] | None = None,
             order_by: str | None = None, descending: bool = False,
             limit: int | None = None, offset: int = 0) -> list[T]:
        where = where or {}
        unknown = set(where) - set(self.model.model_fields)
        if unknown:
            raise ValueError(f"{self.model.SHEET} has no field(s) {sorted(unknown)}")
        if order_by and order_by not in self.model.model_fields:
            raise ValueError(f"{self.model.SHEET} has no field {order_by!r}")
        with self.store._lock:
            items = [i for i in self.table.rows.values()
                     if _matches(i, where) and (filter is None or filter(i))]
            if order_by:
                present = [i for i in items if getattr(i, order_by) is not None]
                missing = [i for i in items if getattr(i, order_by) is None]
                present.sort(key=lambda i: getattr(i, order_by), reverse=descending)
                items = present + missing  # blanks always last
            end = None if limit is None else offset + limit
            return [i.model_copy() for i in items[offset:end]]  # type: ignore[misc]

    # ---- writes ----------------------------------------------------------------
    def _data(self, item: T | Mapping[str, Any]) -> dict[str, Any]:
        return item.model_dump() if isinstance(item, SheetModel) else dict(item)

    def add(self, item: T | Mapping[str, Any]) -> T:
        self.store._check_writable()
        data = self._data(item)
        with self.store._lock:
            id_field = self.model.ID_FIELD
            if id_field and not data.get(id_field):
                data[id_field] = self.table.new_id()
            now = utc_now()
            data["created_at"] = data.get("created_at") or now
            data["updated_at"] = now
            row = self.model.model_validate(data)
            key = row.key()
            if key in self.table.rows:
                raise DuplicateKey(f"{self.model.SHEET}: key {key!r} already exists")
            if id_field:
                self.table.note_id(data[id_field])
            self.table.rows[key] = row
            self.table.dirty = True
            return row.model_copy()  # type: ignore[return-value]

    def update(self, key: Key, **changes: Any) -> T:
        self.store._check_writable()
        bad = set(changes) & set(self.model.key_fields())
        if bad:
            raise ValueError(f"Key field(s) {sorted(bad)} cannot be changed; delete and add instead")
        with self.store._lock:
            key = _normalize_key(self.model, key)
            old = self.table.rows.get(key)
            if old is None:
                raise NotFound(f"{self.model.SHEET}: no row with key {key!r}")
            new = self.model.model_validate({**old.model_dump(), **changes, "updated_at": utc_now()})
            self.table.rows[key] = new
            self.table.dirty = True
            return new.model_copy()  # type: ignore[return-value]

    def upsert(self, item: T | Mapping[str, Any]) -> tuple[T, bool]:
        self.store._check_writable()
        data = self._data(item)
        id_field = self.model.ID_FIELD
        if id_field and not data.get(id_field):
            return self.add(data), True
        with self.store._lock:
            key = tuple(data.get(f) for f in self.model.key_fields())
            key = key[0] if len(key) == 1 else key
            old = self.table.rows.get(key)
            if old is None:
                return self.add(data), True
            data["created_at"] = old.created_at
            data["updated_at"] = utc_now()
            new = self.model.model_validate(data)
            self.table.rows[key] = new
            self.table.dirty = True
            return new.model_copy(), False  # type: ignore[return-value]

    def delete(self, key: Key) -> bool:
        self.store._check_writable()
        with self.store._lock:
            removed = self.table.rows.pop(_normalize_key(self.model, key), None)
            if removed is not None:
                self.table.dirty = True
            return removed is not None

    def add_many(self, items: Iterable[T | Mapping[str, Any]]) -> list[T]:
        with self.store._lock:  # one batch, one save
            return [self.add(i) for i in items]


class ExcelStore(Store):
    def __init__(
        self,
        path: str | Path,
        models: list[type[SheetModel]],
        *,
        readonly: bool = False,
        autoflush_seconds: float | None = 2.0,
        expected_version: str | None = SCHEMA_VERSION,
        stale_lock_hours: float = 12.0,
    ):
        self.path = Path(path)
        self.readonly = readonly
        self._lock = threading.RLock()
        self._repos: dict[type[SheetModel], ExcelRepository] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_saved_at: datetime | None = None
        self.last_flush_error: str | None = None
        self._closed = False

        if not self.path.exists():
            raise StorageError(f"{self.path} not found. Run: python -m scripts.build_workbooks")
        self._file_lock = FileLock(self.path, stale_lock_hours)
        if not readonly:
            self._file_lock.acquire()
        try:
            self._wb = load_workbook(self.path)
            found = schema_version(self._wb)
            if expected_version and found != expected_version:
                raise SchemaMismatch(
                    f"{self.path.name} has schema version {found}, the code expects "
                    f"{expected_version}. Run: python -m scripts.migrate_workbooks")
            self._tables = {m: self._load_table(m) for m in models}
        except Exception:
            self._file_lock.release()
            raise

        if not readonly and autoflush_seconds:
            self._thread = threading.Thread(
                target=self._autoflush, args=(autoflush_seconds,),
                name=f"excel-writer-{self.path.stem}", daemon=True)
            self._thread.start()

    # ---- loading ---------------------------------------------------------------
    def _load_table(self, model: type[SheetModel]) -> _Table:
        if model.SHEET not in self._wb.sheetnames:
            raise SchemaMismatch(f"{self.path.name} has no sheet {model.SHEET!r}. "
                                 "Run: python -m scripts.migrate_workbooks")
        ws = self._wb[model.SHEET]
        table = _Table(model, ws)
        found = header(ws)[: len(table.columns)]
        if found != table.columns:
            padded = found + [None] * (len(table.columns) - len(found))
            pos, (got, want) = next((i, pair) for i, pair in enumerate(zip(padded, table.columns), 1)
                                    if pair[0] != pair[1])
            raise SchemaMismatch(
                f"{self.path.name}/{model.SHEET}: column {pos} is {got!r}, the schema expects "
                f"{want!r}. Do not rename or reorder columns in Excel; "
                "run: python -m scripts.migrate_workbooks")
        for excel_row, values in read_rows(ws, len(table.columns)):
            try:
                row = model.model_validate(dict(zip(table.columns, values)))
            except ValidationError as e:
                msgs = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
                table.invalid.append(InvalidRow(model.SHEET, excel_row, values, msgs))
                continue
            key = row.key()
            if key in table.rows:
                table.invalid.append(InvalidRow(model.SHEET, excel_row, values, f"duplicate key {key!r}"))
                continue
            table.rows[key] = row
            if model.ID_FIELD:
                table.note_id(getattr(row, model.ID_FIELD))
        if table.invalid:
            log.warning("%s/%s: %d row(s) failed validation and were left as typed",
                        self.path.name, model.SHEET, len(table.invalid))
        return table

    # ---- public ----------------------------------------------------------------
    def repo(self, model: type[T]) -> ExcelRepository[T]:
        if model not in self._tables:
            raise StorageError(f"{model.__name__} is not stored in {self.path.name}")
        if model not in self._repos:
            self._repos[model] = ExcelRepository(self, self._tables[model])
        return self._repos[model]

    def invalid_rows(self) -> list[InvalidRow]:
        return [bad for t in self._tables.values() for bad in t.invalid]

    @property
    def pending_changes(self) -> bool:
        return any(t.dirty for t in self._tables.values())

    def flush(self) -> None:
        with self._lock:
            dirty = [t for t in self._tables.values() if t.dirty]
            if not dirty:
                return
            if is_open_in_excel(self.path):
                raise WorkbookOpenInExcel(
                    f"{self.path.name} is open in Excel; changes will be saved once it is closed")
            for t in dirty:
                write_rows(t.ws, len(t.columns), t.as_rows())
            try:
                atomic_save(self._wb, self.path)
            except PermissionError as e:
                raise WorkbookOpenInExcel(f"{self.path.name} could not be replaced: {e}") from e
            for t in dirty:
                t.dirty = False
            self.last_saved_at = utc_now()
            self.last_flush_error = None

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=30)
        try:
            if not self.readonly:
                self.flush()
        except StorageError as e:
            raise UnsavedChanges(f"Closed with unsaved changes: {e}") from e
        finally:
            self._file_lock.release()

    # ---- internals ----------------------------------------------------------------
    def _check_writable(self) -> None:
        if self.readonly:
            raise ReadOnlyStore(f"{self.path.name} was opened read-only")
        if self._closed:
            raise StorageError(f"{self.path.name} store is closed")

    def _autoflush(self, interval: float) -> None:
        while not self._stop.wait(interval):
            try:
                self.flush()
            except StorageError as e:
                if self.last_flush_error != str(e):
                    log.warning("%s", e)
                self.last_flush_error = str(e)
            except Exception:  # keep the writer alive; report and retry next tick
                log.exception("Saving %s failed", self.path.name)
                self.last_flush_error = "unexpected error; see log"
