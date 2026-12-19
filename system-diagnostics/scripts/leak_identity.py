#!/usr/bin/env python3
"""Leak guard for git identities: author and committer name and email, never echoing the value.

* ``scan_range_identities``: each commit of a range, reported as ``commit:<sha> author`` or ``commit:<sha> committer``.
* ``scan_pending_identity``: the identity the next commit would carry (``GIT_AUTHOR_*`` env, else ``git config
  user.*``, plus explicit ``GIT_COMMITTER_*`` env), reported as ``next commit author`` / ``next commit committer``;
  ``FIX`` is the command that repairs it in this repository.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import leak_guard
from leak_guard import Hit, RuleSet

FIX = "git config user.email <personal address>  (run in this repo; also user.name if the name is the term)"
PENDING_WHERE = "next commit author"
PENDING_COMMITTER_WHERE = "next commit committer"
PENDING_WHERES = (PENDING_WHERE, PENDING_COMMITTER_WHERE)


def _git_out(root: Path, *args: str) -> str:
    try:
        res = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", check=False, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return res.stdout.strip() if res.returncode == 0 else ""


def scan_range_identities(root: Path, rev_range: str, ruleset: RuleSet) -> list[Hit]:
    """Hits in the author and committer name and email of every commit in ``rev_range`` (empty on git error/timeout)."""
    fmt = "%H%x1f%an%x1f%ae%x1f%cn%x1f%ce"
    try:
        out = subprocess.run(["git", "log", f"--format={fmt}", rev_range], cwd=root, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", check=False, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if out.returncode != 0:
        return []
    pairs: list[tuple[str, str]] = []
    for line in out.stdout.splitlines():
        sha, _, rest = line.partition("\x1f")
        name_a, email_a, name_c, email_c = (rest.split("\x1f") + ["", "", "", ""])[:4]
        tag = f"commit:{sha[:12]}"
        pairs += [(f"{tag} author", name_a), (f"{tag} author", email_a),
                  (f"{tag} committer", name_c), (f"{tag} committer", email_c)]
    return _dedupe(leak_guard.scan_lines(pairs, ruleset))


def _dedupe(hits: list[Hit]) -> list[Hit]:
    seen: set[tuple[str, str]] = set()
    unique = []
    for hit in hits:
        if (hit.where, hit.rule) not in seen:
            seen.add((hit.where, hit.rule))
            unique.append(hit)
    return unique


def pending_identity(root: Path, env: dict[str, str] | None = None) -> tuple[str, str]:
    """``(name, email)`` the next commit would be authored with: ``GIT_AUTHOR_*`` env first, then ``git config``."""
    environ = os.environ if env is None else env
    name = environ.get("GIT_AUTHOR_NAME") or _git_out(root, "config", "user.name")
    email = environ.get("GIT_AUTHOR_EMAIL") or _git_out(root, "config", "user.email")
    return name, email


def pending_committer_identity(env: dict[str, str] | None = None) -> tuple[str, str]:
    """Explicit ``(GIT_COMMITTER_NAME, GIT_COMMITTER_EMAIL)`` overrides from env (empty when unset)."""
    environ = os.environ if env is None else env
    return environ.get("GIT_COMMITTER_NAME", ""), environ.get("GIT_COMMITTER_EMAIL", "")


def scan_pending_identity(root: Path, ruleset: RuleSet, env: dict[str, str] | None = None) -> list[Hit]:
    """Hits when the identity of the next commit matches a private term (generic path rules are not applied to it)."""
    private = RuleSet(tuple(r for r in ruleset.rules if r.private), ruleset.allows, ruleset.private_count)
    pairs = [(PENDING_WHERE, v) for v in pending_identity(root, env) if v]
    pairs += [(PENDING_COMMITTER_WHERE, v) for v in pending_committer_identity(env) if v]
    return _dedupe(leak_guard.scan_lines(pairs, private))
