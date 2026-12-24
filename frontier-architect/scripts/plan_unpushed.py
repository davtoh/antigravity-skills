#!/usr/bin/env python3
"""How many commits of a repository are on no remote, for ``plan_engine.py compile-pending``. Read-only."""

from __future__ import annotations

from pathlib import Path
from typing import Any
import subprocess


def _git(root: Path, *args: str) -> str | None:
    """Output of a git command, or None when it failed."""
    try:
        res = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout.strip() if res.returncode == 0 else None


def count_unpushed_commits(root: Path) -> tuple[int | None, str]:
    """``(count, state)``; the count is None when it cannot be known.

    ``ok``: ahead of the upstream. ``no_upstream``: commits on no remote branch. ``no_remote`` and ``unknown``: None. ``not_git``: 0.
    """
    if _git(root, "rev-parse", "--is-inside-work-tree") != "true":
        return 0, "not_git"
    if (ahead := _git(root, "rev-list", "--count", "@{u}..HEAD")) is not None:
        return int(ahead), "ok"
    remotes = _git(root, "remote")
    if not remotes:
        return None, "unknown" if remotes is None else "no_remote"
    count = _git(root, "rev-list", "--count", "HEAD", "--not", "--remotes")
    return (None, "unknown") if count is None else (int(count), "no_upstream")


def unpushed_label(count: int | None) -> str:
    """The number, or ``unknown``: a count nobody could make is never shown as 0."""
    return "unknown" if count is None else str(count)


def git_note(entry: dict[str, Any]) -> str:
    """``unpushed_commits`` and ``git_state`` of one repository as text."""
    count, state = entry.get("unpushed_commits"), str(entry.get("git_state", "unknown"))
    if state in ("ok", "no_upstream"):
        return f"{count} unpushed commit(s)" + (" (no upstream; on no remote branch)" if state == "no_upstream" else "")
    if count is None:
        return "unpushed commits unknown" + (" (no remote)" if state == "no_remote" else "")
    return state


def unpushed_total(rows: list[dict[str, Any]]) -> str:
    """``N unpushed commit(s)`` over several repositories, naming how many could not be counted."""
    unknown = sum(r["unpushed_commits"] is None for r in rows)
    return f"{sum(r['unpushed_commits'] or 0 for r in rows)} unpushed commit(s)" + (f", {unknown} repo(s) unknown" if unknown else "")
