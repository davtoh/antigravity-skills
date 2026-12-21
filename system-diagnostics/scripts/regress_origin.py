#!/usr/bin/env python3
"""Name the commit that introduced each ``regress-audit`` finding.

The answer is worked out from the current history on every run and never stored: a rebase or ``format-patch``/``am``
gives the same change a new SHA. Subject and author date survive both, so they are reported next to the SHA, and a
finding id never contains a commit (see ``regress_checks.finding``).
"""

from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

import regress_checks as checks
import regress_profile as profile_mod
from regress_refs import git

UNCOMMITTED = "uncommitted changes"
NOT_TRACED = "not traced"
Present = Callable[[str], bool]


def _first_parents(root: Path, base: str, head: str) -> list[str]:
    """Commits of ``base..head`` along the first parent, oldest first."""
    rc, out = git(root, "rev-list", "--reverse", "--first-parent", head, f"^{base}")
    return out.split() if rc == 0 else []


def _introducing_commit(root: Path, base: str, head: str, present: Present) -> str | None:
    """Binary search for a commit that has the finding while the one before it does not; follows merges into the merged branch."""
    commits = _first_parents(root, base, head)
    if not commits or not present(head):
        return None
    low, high = -1, len(commits) - 1
    while high - low > 1:
        mid = (low + high) // 2
        low, high = (low, mid) if present(commits[mid]) else (mid, high)
    found = commits[high]
    rc, parents = git(root, "rev-parse", f"{found}^@")
    for parent in parents.split()[1:] if rc == 0 else []:
        if present(parent):
            return _introducing_commit(root, base, parent, present) or found
    return found


def _ids_at(root: Path, base: str, sha: str, check: str, skill: str, file: str) -> frozenset[str]:
    """Finding ids of one check for one skill/file, as if ``sha`` were the audited head."""
    if check == "budget-delta":
        found = checks.budget_delta(root, base, sha, [file])[1]
    elif check == "eval-parity":
        found = checks.eval_parity(root, base, sha, [skill], "skills", checks.new_cli_modes(root, base, sha, [skill]))
    else:
        found = checks.contract_diff(root, base, sha, [skill], "skills", profile_mod.list_files(root, sha))
    return frozenset(f["id"] for f in found)


def describe(root: Path, sha: str) -> dict[str, str] | None:
    """``{sha, subject, author_date}`` of a commit."""
    rc, out = git(root, "show", "-s", "--format=%H%x00%s%x00%as", sha)
    parts = out.strip().split("\0")
    return {"sha": parts[0], "subject": parts[1], "author_date": parts[2]} if rc == 0 and len(parts) == 3 else None


def add_origins(root: Path, resolved: dict[str, Any], findings: list[dict[str, Any]]) -> None:
    """Set ``introduced_by`` on every finding; ``None`` when it cannot be traced (test results, unreadable history).
    A finding that names its commit already (``commit-message``) keeps it."""
    base, head = resolved["base_sha"], resolved["head_sha"]
    ids_at = lru_cache(maxsize=None)(lambda *key: _ids_at(root, base, *key))
    for f in findings:
        if f.get("introduced_by"):
            continue
        f["introduced_by"] = None
        if f["check"] == "tests":
            continue
        where = (f["check"], f["skill"], f["evidence"]["file"])
        sha = _introducing_commit(root, base, head, lambda c, f=f, where=where: f["id"] in ids_at(c, *where))
        if sha and sha == head and resolved.get("uncommitted"):
            f["introduced_by"] = {"sha": "", "subject": UNCOMMITTED, "author_date": ""}
        elif sha:
            f["introduced_by"] = describe(root, sha)


def label(finding: dict[str, Any]) -> str:
    """Readable origin: subject first, because it outlives the SHA."""
    origin = finding.get("introduced_by")
    if not origin:
        return NOT_TRACED
    return f"{origin['subject']} ({origin['sha'][:10]}, {origin['author_date']})" if origin["sha"] else origin["subject"]
