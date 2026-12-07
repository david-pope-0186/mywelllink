"""Storage-neutral interfaces. Services and API routes use only these, so the Excel
store (iteration 1) can be swapped for AWS (Phase 6) by changing config/settings.toml.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable, Generic, Iterable, Mapping, TypeVar

from app.schema.base import SheetModel

T = TypeVar("T", bound=SheetModel)
Key = str | tuple[str, ...]
Where = Mapping[str, Any]
"""Field filters. A value matches by equality; a list/tuple/set matches any member;
a callable is called with the field value and must return True."""


class StorageError(Exception):
    """Base class for storage problems."""


class NotFound(StorageError):
    pass


class DuplicateKey(StorageError):
    pass


class ReadOnlyStore(StorageError):
    pass


class Repository(ABC, Generic[T]):
    """CRUD and simple queries for one table."""

    model: type[T]

    @abstractmethod
    def get(self, key: Key) -> T | None: ...

    def require(self, key: Key) -> T:
        item = self.get(key)
        if item is None:
            raise NotFound(f"{self.model.SHEET}: no row with key {key!r}")
        return item

    @abstractmethod
    def list(
        self,
        where: Where | None = None,
        *,
        filter: Callable[[T], bool] | None = None,
        order_by: str | None = None,
        descending: bool = False,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[T]: ...

    def count(self, where: Where | None = None, *, filter: Callable[[T], bool] | None = None) -> int:
        return len(self.list(where, filter=filter))

    def first(self, where: Where | None = None, **kw: Any) -> T | None:
        rows = self.list(where, limit=1, **kw)
        return rows[0] if rows else None

    @abstractmethod
    def add(self, item: T | Mapping[str, Any]) -> T:
        """Insert. Fills a missing ID and the timestamps. Raises DuplicateKey."""

    def add_many(self, items: Iterable[T | Mapping[str, Any]]) -> list[T]:
        return [self.add(i) for i in items]

    @abstractmethod
    def update(self, key: Key, **changes: Any) -> T:
        """Change fields of one row (validated). Raises NotFound."""

    @abstractmethod
    def upsert(self, item: T | Mapping[str, Any]) -> tuple[T, bool]:
        """Insert or replace by key. Returns (row, created)."""

    @abstractmethod
    def delete(self, key: Key) -> bool: ...


class Store(ABC):
    """A set of tables (one workbook now; one database later)."""

    @abstractmethod
    def repo(self, model: type[T]) -> Repository[T]: ...

    @abstractmethod
    def flush(self) -> None:
        """Write pending changes now."""

    @abstractmethod
    def close(self) -> None: ...

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
