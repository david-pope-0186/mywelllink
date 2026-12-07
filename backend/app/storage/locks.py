"""One-writer-at-a-time lock across processes (the web app and the daily run).

A small `.<workbook>.lock` file holds the owner's PID, host and start time. It is
created atomically, so two processes can never both get it. A lock older than
`stale_after_hours` (e.g. left by a crash) is broken automatically.
"""

from __future__ import annotations

import json
import os
import socket
import time
from pathlib import Path

from app.repositories.base import StorageError


class StoreLocked(StorageError):
    pass


class FileLock:
    def __init__(self, target: Path, stale_after_hours: float = 12.0):
        self.path = target.with_name(f".{target.name}.lock")
        self.stale_after = stale_after_hours * 3600
        self.held = False

    def owner(self) -> dict | None:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def acquire(self) -> None:
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                info = self.owner() or {}
                age = time.time() - float(info.get("since", 0))
                if age > self.stale_after:
                    self.path.unlink(missing_ok=True)
                    continue
                raise StoreLocked(
                    f"{self.path.name} is held by process {info.get('pid')} on "
                    f"{info.get('host')} (another app or daily run is writing). "
                    f"If that process is gone, delete {self.path}."
                ) from None
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"pid": os.getpid(), "host": socket.gethostname(), "since": time.time()}, f)
            self.held = True
            return
        raise StoreLocked(f"Could not take {self.path}")

    def release(self) -> None:
        if self.held:
            self.path.unlink(missing_ok=True)
            self.held = False
