#!/usr/bin/env python3
"""Rebase-safe milestone commit resolution.

Stored commit shas go stale after a rebase or a history rewrite on another
machine. Commit subjects follow ``[<Plan Name> - Milestone N]`` (AGENTS.md
section 5), so a sha can be re-derived from ``git log`` at any time.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any


def _git(root: Path, *args: str) -> tuple[int, str]:
    try:
        p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5.0, check=False)
        return p.returncode, p.stdout
    except Exception:
        return 1, ""


def sha_exists(root: Path, sha: str) -> bool:
    """True when ``sha`` names a commit reachable in this clone."""
    return bool(re.fullmatch(r"[0-9a-f]{7,40}", sha)) and _git(root, "cat-file", "-e", f"{sha}^{{commit}}")[0] == 0


def find_by_subject(root: Path, slug: str, index: int, limit: int = 300) -> str:
    """Short sha of the newest commit whose subject names this plan and milestone, else ''."""
    words = [w for w in re.split(r"[_\W]+", re.sub(r"_plan$", "", slug.lower())) if w]
    code, out = _git(root, "log", f"-n{limit}", "--format=%h%x09%s")
    if code != 0 or not words:
        return ""
    for line in out.splitlines():
        sha, _, subject = line.partition("\t")
        norm = re.sub(r"[_\W]+", " ", subject.lower())
        if re.search(rf"milestone {index}\b", norm) and " ".join(words) in norm:
            return sha
    return ""


def refresh_milestone_shas(root: Path, ps: dict[str, Any]) -> bool:
    """Resolve bare ``pending`` markers and replace shas missing after a rebase. Returns True if changed."""
    changed = False
    for m in ps.get("milestones", []):
        if m.get("status") != "completed":
            continue
        sha = str(m.get("commit_sha") or "")
        if sha and not sha.startswith("pending") and sha_exists(root, sha):
            continue
        found = find_by_subject(root, str(ps.get("slug", "")), int(m.get("index", 0)))
        if found and found != sha:
            m["commit_sha"], changed = found, True
    return changed
