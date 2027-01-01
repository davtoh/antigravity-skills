#!/usr/bin/env python3
"""Rebase-safe milestone commit resolution.

Stored commit shas go stale after a rebase or a history rewrite on another
machine. Commit subjects name the plan and milestone, either ``type(<plan>): [M<i>/<n>]``
(AGENTS.md section 5) or the older ``[<Plan Name> - Milestone N]``, so a sha can be
re-derived from ``git log`` at any time.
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
    """True when ``sha`` is a commit that is an ancestor of HEAD (not merely present in the object store)."""
    return bool(re.fullmatch(r"[0-9a-f]{7,40}", sha)) and _git(root, "merge-base", "--is-ancestor", sha, "HEAD")[0] == 0


_ADVANCE_SUBJECT = re.compile(r"^\w+\((?P<scope>[^)]+)\)!?: \[M(?P<i>\d+)/\d+\]")


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[_\W]+", text.lower()) if w]


def _is_advance_subject(subject: str, slug: str, index: int) -> bool:
    """True for ``type(<plan>): [M<index>/<n>] ...``. Strict, so a subject that only mentions M1 never matches."""
    m = _ADVANCE_SUBJECT.match(subject)
    return bool(m) and int(m["i"]) == index and _words(m["scope"]) in (_words(slug), _words(slug.removesuffix("_plan")))


def find_by_subject(root: Path, slug: str, index: int, limit: int = 300) -> str:
    """Short sha of the newest commit whose subject names this plan and milestone, else ''."""
    words = _words(re.sub(r"_plan$", "", slug.lower()))
    code, out = _git(root, "log", f"-n{limit}", "--format=%h%x09%s")
    if code != 0 or not words:
        return ""
    slug_re = re.compile(rf"(?<![a-z0-9]){re.escape(' '.join(words))}(?![a-z0-9])")
    for line in out.splitlines():
        sha, _, subject = line.partition("\t")
        if _is_advance_subject(subject, slug, index):
            return sha
        if _ADVANCE_SUBJECT.match(subject):  # `[M<i>/<n>]` names its milestone; a scope like `step-1-x` is not "Step 1"
            continue
        norm = re.sub(r"[_\W]+", " ", subject.lower())
        if re.search(rf"\b(?:milestone|step|phase) {index}\b", norm) and slug_re.search(norm):
            return sha
    return ""


def refresh_milestone_shas(root: Path, ps: dict[str, Any], dirty: bool = False) -> bool:
    """Resolve bare ``pending`` markers and replace shas missing after a rebase. Returns True if changed.

    On a dirty tree a ``pending:`` marker is kept: the milestone commit may not exist yet and a
    subject match could pick an older commit.
    """
    changed = False
    for m in ps.get("milestones", []):
        if m.get("status") != "completed":
            continue
        sha = str(m.get("commit_sha") or "")
        if sha and not sha.startswith("pending") and sha_exists(root, sha):
            continue
        if dirty and sha.startswith("pending"):
            continue
        found = resolve_sha(root, str(ps.get("slug", "")), int(m.get("index", 0)))
        if found != "unresolved" and found != sha:
            m["commit_sha"], changed = found, True
    return changed


_HEX_SHA = re.compile(r"[0-9a-f]{7,40}")


def reachable_commits(root: Path) -> dict[str, list[str]] | None:
    """Full shas reachable from HEAD keyed by their 7-char prefix; None outside git or on failure (flag nothing)."""
    code, out = _git(root, "rev-list", "HEAD")
    if code != 0:
        return None
    index: dict[str, list[str]] = {}
    for full in out.split():
        index.setdefault(full[:7], []).append(full)
    return index


def unreachable_milestones(root: Path, ps: dict[str, Any], reachable: dict[str, list[str]] | None = None) -> list[tuple[int, str]]:
    """(index, sha) of completed milestones whose recorded sha is not reachable from HEAD.

    ``pending`` markers, explicit ``sha_waived`` historical waivers (e.g. squash merges),
    and non-hex values are skipped; so is everything when git cannot answer.
    """
    reachable = reachable_commits(root) if reachable is None else reachable
    if not reachable:
        return []
    out: list[tuple[int, str]] = []
    for m in ps.get("milestones", []):
        sha = str(m.get("commit_sha") or "").lower()
        if m.get("status") != "completed" or m.get("sha_waived") or not _HEX_SHA.fullmatch(sha):
            continue
        if not any(full.startswith(sha) for full in reachable.get(sha[:7], [])):
            out.append((int(m.get("index", 0)), sha))
    return out


def reused_sha(ps: dict[str, Any], index: int, sha: str) -> int | None:
    """Index of the previous completed milestone when it already records ``sha``, else None.

    A clean-tree ``advance`` with nothing committed since the last milestone would otherwise record
    that milestone's commit a second time.
    """
    sha = (sha or "").lower()
    if not _HEX_SHA.fullmatch(sha):
        return None
    prev = [m for m in ps.get("milestones", []) if m.get("status") == "completed" and int(m.get("index", 0)) < index]
    if not prev:
        return None
    last = max(prev, key=lambda m: int(m.get("index", 0)))
    old = str(last.get("commit_sha") or "").lower()
    return int(last["index"]) if _HEX_SHA.fullmatch(old) and (old.startswith(sha) or sha.startswith(old)) else None


_TRAILER = re.compile(r"^Plan-Milestone: ([A-Za-z0-9_-]+)#(\d+)[ \t]*$", re.MULTILINE)


def trailer_milestones(root: Path) -> dict[str, set[int]]:
    """Milestone indices named by ``Plan-Milestone`` trailers reachable from HEAD, per slug; empty outside git."""
    code, out = _git(root, "log", "--grep=^Plan-Milestone: ", "--format=%B")
    found: dict[str, set[int]] = {}
    if code == 0:
        for slug, index in _TRAILER.findall(out):
            found.setdefault(slug, set()).add(int(index))
    return found


def resolve_sha(root: Path, slug: str, index: int) -> str:
    """Short sha of the milestone's commit: by subject, then by ``Plan-Milestone`` trailer, else ``unresolved``.

    The subject alone is enough, so a commit made from just the short message still resolves. It goes first because
    older ``commit-hint`` blocks put the trailer on commits that did not finish the milestone. A squash merge that
    drops both yields ``unresolved``, never a guess.
    """
    if not re.fullmatch(r"[A-Za-z0-9_-]+", slug):
        return "unresolved"
    if found := find_by_subject(root, slug, int(index)):
        return found
    code, out = _git(root, "log", "-n1", "--format=%h", f"--grep=^Plan-Milestone: {slug}#{int(index)}$")
    return out.strip() if code == 0 and out.strip() else "unresolved"
