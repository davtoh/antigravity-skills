#!/usr/bin/env python3
"""File contents at a commit for ``regress-audit``: many files per git process, each read once.

A full commit id never changes content, so its files are kept for the life of the process. Any other ref (``HEAD``, a
branch) can move and is read again every time.
"""

import re
import subprocess
from pathlib import Path
from typing import Iterable

from regress_refs import git

_FULL_ID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_cache: dict[tuple[str, str, str], str | None] = {}


def _text(raw: bytes) -> str:
    """Decode the way ``git()`` does: UTF-8 with replacement and ``\\n`` line ends."""
    return raw.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")


def _parse(out: bytes, keys: list[tuple[str, str, str]]) -> dict[tuple[str, str, str], str | None]:
    """Answers of ``git cat-file --batch``, in the order asked. A folder gets no entry: only files are cached."""
    found: dict[tuple[str, str, str], str | None] = {}
    pos = 0
    for key in keys:
        end = out.index(b"\n", pos)
        header, pos = out[pos:end], end + 1
        if header.endswith(b" missing"):
            found[key] = None
            continue
        kind, size = header.split(b" ")[1:3]
        if kind == b"blob":
            found[key] = _text(out[pos:pos + int(size)])
        pos += int(size) + 1
    return found


def prefetch(root: Path, wanted: Iterable[tuple[str, str]]) -> None:
    """Read every ``(commit id, path)`` not read yet with one git process. On any problem ``show`` reads them one by one."""
    keys = [key for sha, path in dict.fromkeys(wanted) if _FULL_ID.fullmatch(sha) and "\n" not in path
            and (key := (str(root), sha, path)) not in _cache]
    if not keys:
        return
    asked = "".join(f"{sha}:./{path}\n" for _, sha, path in keys)
    try:
        res = subprocess.run(["git", "cat-file", "--batch"], cwd=root, input=asked.encode("utf-8", "surrogateescape"), capture_output=True, timeout=60)
        if res.returncode == 0:
            _cache.update(_parse(res.stdout, keys))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return


def show(root: Path, sha: str, path: str) -> str | None:
    """File content at ``sha`` (path relative to ``root``) or ``None`` when absent."""
    key = (str(root), sha, path)
    prefetch(root, [(sha, path)])
    if key in _cache:
        return _cache[key]
    rc, out = git(root, "show", f"{sha}:./{path}")
    return out if rc == 0 else None
