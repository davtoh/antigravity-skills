#!/usr/bin/env python3
"""Ref resolution for ``diagnose.py regress-audit``: ``<branch>`` / ``<base>`` -> ``{head_sha, base_sha, base_source}``.

Defaults: HEAD vs ``git merge-base HEAD main`` (falling back to ``origin/main``, ``master``, ``origin/master``).
``<base>`` may be a commit, tag, branch, PR number (``11`` / ``#11``) or PR URL (resolved with ``gh``).
Never guesses silently: failures return ``{"error": <code>, "message": ...}`` (CLI maps them to exit 2).
"""

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

MAIN_CANDIDATES = ("main", "origin/main", "master", "origin/master")
_PR_RE = re.compile(r"^(?:#|pr-?)?(\d+)$|/pull/(\d+)", re.IGNORECASE)


def git(root: Path, *args: str, timeout: int = 60, env: dict[str, str] | None = None) -> tuple[int, str]:
    """Run git in ``root`` (no shell); return ``(exit_code, stdout)``; ``127`` when git is missing."""
    try:
        res = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)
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


def snapshot_uncommitted(root: Path, head_sha: str) -> str | None:
    """Commit id holding HEAD plus staged, unstaged and untracked (not ignored) files; ``None`` when git fails.

    Built through a temporary index, so the user's index, branch and files stay as they are. The commit is on no
    branch, and git garbage-collects it. Fixed author and dates: the same content always gives the same id.
    """
    rc, index = git(root, "rev-parse", "--git-path", "index")
    if rc != 0:
        return None
    with tempfile.TemporaryDirectory(prefix="regress_index_") as tmp:
        real, copy = root / index.strip(), Path(tmp) / "index"
        if real.is_file():
            shutil.copy2(real, copy)  # keeps the index time: git compares it with file times to spot edits made in the same second
        env = {**os.environ, "GIT_INDEX_FILE": str(copy)}
        for role in ("AUTHOR", "COMMITTER"):
            env.update({f"GIT_{role}_NAME": "regress-audit", f"GIT_{role}_EMAIL": "regress-audit@localhost", f"GIT_{role}_DATE": "2000-01-01T00:00:00Z"})
        if git(root, "add", "-A", env=env)[0] != 0:
            return None
        rc, tree = git(root, "write-tree", env=env)
        if rc != 0:
            return None
        if tree == git(root, "rev-parse", f"{head_sha}^{{tree}}")[1]:
            return head_sha
        rc, sha = git(root, "commit-tree", tree.strip(), "-p", head_sha, "-m", "regress-audit snapshot", env=env)
    return sha.strip() if rc == 0 and sha.strip() else None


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


def _is_strict_ancestor(root: Path, older: str, newer: str) -> bool:
    older_sha, newer_sha = rev_parse(root, older), rev_parse(root, newer)
    if not older_sha or not newer_sha or older_sha == newer_sha:
        return False
    return git(root, "merge-base", "--is-ancestor", older_sha, newer_sha)[0] == 0


def _default_base(root: Path, head_sha: str) -> dict[str, Any]:
    candidates = list(MAIN_CANDIDATES)
    if _is_strict_ancestor(root, "main", "origin/main"):
        candidates.remove("origin/main")
        candidates.insert(candidates.index("main"), "origin/main")
    for cand in candidates:
        if rev_parse(root, cand):
            rc, out = git(root, "merge-base", head_sha, cand)
            if rc == 0 and out.strip():
                return {"base_sha": out.strip(), "base_source": f"merge-base:{cand}"}
    return _err("no-base", "no main/master branch found to merge-base against; pass <base> explicitly")


def resolve_refs(root: Path, branch: str | None = None, base: str | None = None, uncommitted: bool = False) -> dict[str, Any]:
    """Resolve the head/base pair. Success keys: head_sha, head_name, uncommitted (head is a snapshot), base_sha, base_source."""
    rc, _ = git(root, "rev-parse", "--git-dir")
    if rc != 0:
        return _err("not-a-repo", f"{root} is not a git repository (or git is unavailable)")
    if uncommitted and branch not in (None, "HEAD"):
        return _err("bad-head", f"--uncommitted reads the checked-out files, so it cannot audit '{branch}'; use HEAD")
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
    from_files = False
    if uncommitted:
        snapshot = snapshot_uncommitted(root, head_sha)
        if not snapshot:
            return _err("snapshot-failed", "git could not snapshot the uncommitted files")
        if snapshot != head_sha:
            head_sha, head_name, from_files = snapshot, f"{head_name} + uncommitted files", True
    return {"head_sha": head_sha, "head_name": head_name, "uncommitted": from_files, **picked}
