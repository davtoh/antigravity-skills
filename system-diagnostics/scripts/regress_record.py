#!/usr/bin/env python3
"""Remember the skill code the last full ``regress-audit`` of each branch read, so ``regress-audit --due`` can say if another is needed.

Stored in ``.diagnostics/regress_audit.json`` (local, git-ignored). Skill code is ``SKILL.md`` and everything under ``scripts/``
and ``assets/`` of a skill folder. File contents are compared, not commit ids, so a rebase or a reworded commit changes nothing.
"""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import regress_refs as refs
from regress_profile import skill_dirs

RECORD = Path(".diagnostics") / "regress_audit.json"
CODE_DIRS = ("scripts", "assets")
MAX_BRANCHES = 5  # newest kept
MAX_NAMED = 5
NOT_STARTED = 127  # exit code of a test command that could not be run


def _branch(root: Path) -> str:
    rc, name = refs.git(root, "symbolic-ref", "--short", "-q", "HEAD")
    return name.strip() if rc == 0 and name.strip() else "(detached)"


def skill_code(root: Path, sha: str) -> dict[str, str]:
    """``{path: blob id}`` of the skill code at *sha*."""
    rc, out = refs.git(root, "ls-tree", "-r", "-z", sha, "--", ".")
    blobs = {path: meta.split()[2] for meta, _, path in (e.partition("\t") for e in out.split("\0")) if path} if rc == 0 else {}
    found = {}
    for folder in skill_dirs(list(blobs)):
        prefix = "" if folder == "." else f"{folder}/"
        wanted = tuple(f"{prefix}{name}/" for name in CODE_DIRS)
        found.update({p: blob for p, blob in blobs.items() if p == f"{prefix}SKILL.md" or p.startswith(wanted)})
    return found


def _load(root: Path) -> dict[str, dict[str, Any]]:
    try:
        data = json.loads((root / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict) and isinstance(v.get("code"), dict)} if isinstance(data, dict) else {}


def is_full(root: Path, args: argparse.Namespace, tests: dict[str, Any]) -> bool:
    """The checked-out branch against its default base, with the tests finished on both refs."""
    finished = tests.get("status") == "ran" and all(
        tests[ref]["status"] != "timeout" and tests[ref]["exit"] != NOT_STARTED for ref in ("base", "head"))
    return finished and args.branch in (None, "HEAD", _branch(root)) and not args.base


def record(root: Path, head_sha: str) -> None:
    """Keep what this audit read. *head_sha* may be the snapshot of uncommitted files."""
    data = _load(root)
    data.pop(_branch(root), None)
    data[_branch(root)] = {"head_sha": head_sha, "timestamp": datetime.now(timezone.utc).isoformat(), "code": skill_code(root, head_sha)}
    path = root / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(list(data.items())[-MAX_BRANCHES:]), indent=1) + "\n", encoding="utf-8", newline="\n")


def due(root: Path) -> dict[str, Any]:
    """``{due, since, changed}`` for the checked-out branch, uncommitted files included; ``{error, message}`` when git cannot tell."""
    resolved = refs.resolve_refs(root, None, None, True)
    if "error" in resolved:
        return resolved
    last = _load(root).get(_branch(root))
    before = last["code"] if last else skill_code(root, resolved["base_sha"])
    now = skill_code(root, resolved["head_sha"])
    changed = sorted(p for p in before.keys() | now.keys() if before.get(p) != now.get(p))
    since = f"the full audit of {str(last.get('head_sha'))[:10]}" if last else f"{resolved['base_source']} (this branch has no full audit yet)"
    return {"due": bool(changed), "since": since, "changed": changed}


def render(verdict: dict[str, Any]) -> str:
    changed = verdict["changed"]
    if not changed:
        return f"not due: no skill code changed since {verdict['since']}"
    more = f" and {len(changed) - MAX_NAMED} more" if len(changed) > MAX_NAMED else ""
    return f"due: {len(changed)} skill code file(s) changed since {verdict['since']}: {', '.join(changed[:MAX_NAMED])}{more}"
