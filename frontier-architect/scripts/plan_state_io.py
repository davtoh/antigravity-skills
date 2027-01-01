#!/usr/bin/env python3
"""Ledger-safe JSON IO: corrupt-file quarantine and cross-process read-modify-write lock.

Fixes two ledger-overwrite hazards: (1) a truncated/corrupt ledger read as the caller's
default and then saved over the real data; (2) concurrent read-modify-write losing updates.
Pure stdlib, cross-platform (lock = O_EXCL lockfile).
"""

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator
import json
import os
import sys
import time

LOCK_TIMEOUT_S = 10.0
STALE_LOCK_S = 30.0
PERM_RETRY_LIMIT = 5


def quarantine_corrupt(path: Path) -> Path | None:
    """Copy an unreadable ledger to ``<name>.corrupt-<ts>`` so a later save cannot destroy it."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    dest = path.with_name(f"{path.name}.corrupt-{stamp}")
    try:
        dest.write_bytes(path.read_bytes())
    except OSError:
        return None
    print(f"[plan_state] Warning: {path.name} is unreadable; preserved as {dest.name}", file=sys.stderr)
    return dest


def read_json_safe(path: Path, default: Any = None) -> Any:
    """Read JSON; on a parse error of a non-empty file, quarantine it and return ``default``."""
    if not path.exists():
        return default
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return default
    try:
        return json.loads(text)
    except ValueError:
        if text.strip():
            quarantine_corrupt(path)
        return default


def _break_if_stale_lock(lock: Path, max_age_s: float = STALE_LOCK_S) -> bool:
    """Remove ``lock`` when its wall-clock mtime is stale or it vanished (isolated epoch clock domain)."""
    try:
        if time.time() - lock.stat().st_mtime > max_age_s:
            lock.unlink(missing_ok=True)
            return True
    except OSError:
        return True
    return False


@contextmanager
def ledger_lock(path: Path, timeout: float = LOCK_TIMEOUT_S) -> Iterator[None]:
    """Exclusive advisory lock for ``path`` (sibling ``.<name>.lock``); breaks stale locks."""
    lock = path.with_name(f".{path.name}.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    perm_retries = 0
    while True:
        try:
            os.close(os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            if _break_if_stale_lock(lock):
                continue
            if time.monotonic() > deadline:
                raise TimeoutError(f"ledger lock busy: {lock.name}")
            time.sleep(0.01)
        except PermissionError:
            perm_retries += 1
            if perm_retries >= PERM_RETRY_LIMIT or time.monotonic() > deadline:
                raise
            time.sleep(0.02 * perm_retries)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def locked_update(path: Path, fn: Callable[[Any], Any], default: Any = None) -> Any:
    """Atomically read ``path``, apply ``fn(data) -> data`` (may mutate in place), and save."""
    from plan_state import save_json
    with ledger_lock(path):
        data = read_json_safe(path, default)
        result = fn(data)
        data = data if result is None else result
        save_json(path, data)
        return data


def patch_plan_state(path: Path, ps: dict[str, Any], keys: tuple[str, ...] = (), shas: bool = False) -> None:
    """Merge only ``keys`` (and, with ``shas``, per-milestone ``commit_sha``) of ``ps`` into the on-disk state.

    Avoids saving a stale whole-object ``ps`` over concurrent changes made by another session.
    """
    def fn(disk: Any) -> Any:
        disk = disk if isinstance(disk, dict) else dict(ps)
        for k in keys:
            if k in ps:
                disk[k] = ps[k]
        if shas:
            by_idx = {m.get("index"): m.get("commit_sha") for m in ps.get("milestones", []) if isinstance(m, dict)}
            for m in disk.get("milestones", []):
                if isinstance(m, dict) and m.get("index") in by_idx and by_idx[m["index"]] is not None:
                    m["commit_sha"] = by_idx[m["index"]]
        return disk
    locked_update(path, fn, {})
