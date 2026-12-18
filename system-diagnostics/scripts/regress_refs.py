#!/usr/bin/env python3
"""Ref resolution for ``diagnose.py regress-audit``: ``<branch>`` / ``<base>`` -> ``{head_sha, base_sha, base_source}``.

Defaults: HEAD vs ``git merge-base HEAD main`` (falling back to ``origin/main``, ``master``, ``origin/master``).
``<base>`` may be a commit, tag, branch, PR number (``11`` / ``#11``) or PR URL (resolved with ``gh``).
Never guesses silently: failures return ``{"error": <code>, "message": ...}`` (CLI maps them to exit 2).
"""

import re
import subprocess
from pathlib import Path
from typing import Any

MAIN_CANDIDATES = ("main", "origin/main", "master", "origin/master")
_PR_RE = re.compile(r"^(?:#|pr-?)?(\d+)$|/pull/(\d+)", re.IGNORECASE)


def git(root: Path, *args: str, timeout: int = 60) -> tuple[int, str]:
    """Run git in ``root`` (no shell); return ``(exit_code, stdout)``; ``127`` when git is missing."""
    try:
        res = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""
    return res.returncode, res.stdout


def _err(code: str, message: str) -> dict[str, Any]:
    return {"error": code, "message": message}


def rev_parse(root: Path, ref: str) -> str | None:
    rc, out = git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    return out.strip() if rc == 0 and out.strip() else None


def parse_pr_number(base: str) -> str | None:
    """Return the PR number when ``base`` looks like ``11``, ``#11``, ``pr-11`` or a ``/pull/11`` URL."""
    match = _PR_RE.search(base.strip())
    return (match.group(1) or match.group(2)) if match else None


def _resolve_pr(root: Path, number: str, head_sha: str) -> dict[str, Any]:
    try:
        res = subprocess.run(
            ["gh", "pr", "view", number, "--json", "baseRefOid", "-q", ".baseRefOid"],
            cwd=root, capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return _err("gh-unavailable", f"cannot resolve PR #{number} (gh missing or offline); pass a commit instead")
    oid = res.stdout.strip()
    if res.returncode != 0 or not oid:
        return _err("gh-failed", f"gh could not resolve PR #{number}; pass a commit instead")
    if not rev_parse(root, oid):
        return _err("base-not-local", f"PR #{number} base {oid[:10]} is not in the local clone; fetch it or pass a commit")
    rc, out = git(root, "merge-base", head_sha, oid)
    return {"base_sha": out.strip() if rc == 0 and out.strip() else oid, "base_source": f"pr:#{number}"}


def _default_base(root: Path, head_sha: str) -> dict[str, Any]:
    for cand in MAIN_CANDIDATES:
        if rev_parse(root, cand):
            rc, out = git(root, "merge-base", head_sha, cand)
            if rc == 0 and out.strip():
                return {"base_sha": out.strip(), "base_source": f"merge-base:{cand}"}
    return _err("no-base", "no main/master branch found to merge-base against; pass <base> explicitly")


def resolve_refs(root: Path, branch: str | None = None, base: str | None = None) -> dict[str, Any]:
    """Resolve the head/base pair. Success keys: head_sha, head_name, base_sha, base_source."""
    rc, _ = git(root, "rev-parse", "--git-dir")
    if rc != 0:
        return _err("not-a-repo", f"{root} is not a git repository (or git is unavailable)")
    head_sha = rev_parse(root, branch or "HEAD")
    if not head_sha:
        return _err("bad-head", f"cannot resolve branch/ref '{branch or 'HEAD'}'")
    rc, name = git(root, "symbolic-ref", "--short", "-q", "HEAD")
    head_name = branch or (name.strip() if rc == 0 and name.strip() else f"detached@{head_sha[:10]}")
    pr = parse_pr_number(base) if base else None
    if pr:
        picked = _resolve_pr(root, pr, head_sha)
    elif base:
        sha = rev_parse(root, base)
        picked = {"base_sha": sha, "base_source": f"ref:{base}"} if sha else _err("bad-base", f"cannot resolve base '{base}'")
    else:
        picked = _default_base(root, head_sha)
    if "error" in picked:
        return picked
    return {"head_sha": head_sha, "head_name": head_name, **picked}
