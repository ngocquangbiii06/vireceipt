"""A small cross-process lock so read-modify-write updates of one file cannot lose edits."""

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def exclusive(path: str | Path, *, timeout: float = 15.0, stale: float = 120.0) -> Iterator[None]:
    """Hold `<path>.lock` (created exclusively) while the caller updates `path`.

    A lock older than `stale` seconds is treated as left behind by a crashed process.
    """
    target = Path(path)
    lock = target.with_name(target.name + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    while True:
        try:
            handle = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > stale:
                    lock.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() > deadline:
                raise TimeoutError(f"{target.name} is being updated by another process") from None
            time.sleep(0.02)
    try:
        yield
    finally:
        os.close(handle)
        lock.unlink(missing_ok=True)
