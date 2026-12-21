#!/usr/bin/env python3
"""``regress-audit`` check ``commit-message``: an unpushed commit whose message holds the shell wrapper.

A chat copy button can copy ``git commit -F - <<'EOF' ... EOF`` along with the message, and the wrapper then becomes
the commit message. Only commits that no remote branch holds are read: a pushed commit cannot be reworded without
rewriting shared history, so flagging it would fail every later run. ``ci --checks``, ``commit-hint`` and
``plan_engine advance`` show the finding because all three read ``regress-audit``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import regress_checks as checks
from regress_refs import git

CHECK = "commit-message"
_WRAPPER = re.compile(r"git commit\s+-F\b|<<-?\s*['\"]?EOF\b")
_SEP = "\x1e"


def has_wrapper(message: str) -> bool:
    """True when ``message`` holds ``git commit -F`` or a heredoc ``<<'EOF'`` opener."""
    return bool(_WRAPPER.search(message))


def _unpushed(root: Path, base: str, head: str) -> list[tuple[str, str, str]]:
    """``(sha, subject, body)`` of ``base..head`` commits on no remote-tracking branch, newest first."""
    rc, out = git(root, "log", f"--format=%H%x00%s%x00%B{_SEP}", head, f"^{base}", "--not", "--remotes")
    if rc != 0:
        return []
    rows = []
    for chunk in out.split(_SEP):
        parts = chunk.strip("\n").split("\0", 2)
        if len(parts) == 3:
            rows.append((parts[0], parts[1], parts[2]))
    return rows


def wrapper_findings(root: Path, base: str, head: str) -> list[dict[str, Any]]:
    """One high finding per unpushed commit whose message holds the wrapper; the subject keeps the id stable across a rebase."""
    found = []
    for sha, subject, body in _unpushed(root, base, head):
        if not has_wrapper(body):
            continue
        detail = (f"commit message holds the `git commit -F` / `<<'EOF'` wrapper (subject: {subject[:60]!r}); "
                  "reword it before pushing (`git commit --amend` for the last commit)")
        item = checks.finding(CHECK, "(repo)", "heredoc-in-message", "high", "(commit message)", 0, sha, detail)
        rc, date = git(root, "show", "-s", "--format=%as", sha)
        item["introduced_by"] = {"sha": sha, "subject": subject, "author_date": date.strip() if rc == 0 else ""}
        found.append(item)
    return found
