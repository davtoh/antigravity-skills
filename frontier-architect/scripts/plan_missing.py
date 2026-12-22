#!/usr/bin/env python3
"""Messages for a plan whose file is gone (ledger only) and the commit hint printed when a plan file is registered."""

import re
import subprocess
from pathlib import Path
from typing import Any

from plan_cli_output import HEADER, commit_lines
from plan_commit_hint import clean_subject, render_message
from plan_state import load_json


def ledger_plan_path(root: Path, target: str | None) -> str:
    """``plan_path`` recorded in ``.frontier/plans/<slug>/state.json`` for ``target`` ('' when there is no such ledger)."""
    slug = re.sub(r"[^a-z0-9]+", "_", Path(target or "").stem.lower()).strip("_")
    if not slug:
        return ""
    state = load_json(root / ".frontier" / "plans" / slug / "state.json", {})
    return str(state.get("plan_path") or "")


def stashes_holding(root: Path, rel: str) -> list[str]:
    """Names of git stashes (``stash@{n}``) that contain ``rel``, tracked or untracked; [] when git is unavailable."""
    def git(*args: str) -> str:
        try:
            res = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", check=False)
        except OSError:
            return ""
        return res.stdout if res.returncode == 0 else ""

    found = []
    for line in git("stash", "list", "--format=%gd").splitlines():
        names = git("stash", "show", "--name-only", "--include-untracked", line).splitlines()
        names += git("ls-tree", "-r", "--name-only", f"{line}^3").splitlines()
        if rel in names:
            found.append(line)
    return found


def missing_plan_message(root: Path, target: str | None) -> str:
    """Explain a ledger without its plan file: the path, whether a stash holds it, and how to get it back."""
    rel = ledger_plan_path(root, target)
    if not rel or (root / rel).is_file():
        return ""
    lines = [f"[plan_engine] Plan file missing: {rel} (only its ledger under .frontier/plans/ exists)."]
    if stashes := stashes_holding(root, rel):
        lines.append(f"  A git stash holds it: {', '.join(stashes)}. Restore with: git checkout {stashes[0]} -- {rel}")
    else:
        lines.append(f"  No git stash holds it. Look in history: git log --diff-filter=D --oneline -- {rel}")
    return "\n".join(lines)


def init_commit_hint(ps: dict[str, Any], root: Path | None = None) -> str:
    """Commit block for a newly registered plan file (a plan alone claims no milestone), in the ``advance`` layout."""
    slug = str(ps.get("slug") or "plan")
    subject = f"docs({slug}): register {clean_subject(str(ps.get('title') or ''), slug)}"
    return f"{HEADER}\n{commit_lines(root, render_message(subject, '', []), slug)}"
