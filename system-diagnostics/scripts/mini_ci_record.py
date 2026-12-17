#!/usr/bin/env python3
"""Remember which code the last full `diagnose.py ci --fast` tested, so `plan_engine advance` can ask for a run when none covers the current code.

Stored in `.diagnostics/ci_full.json` (local, git-ignored). Run as a script it prints one word:
`passed`, `failed`, `stale` (the last run tested other code), `missing`, or `unknown` (git cannot read the code).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import regress_refs

RECORD = Path(".diagnostics") / "ci_full.json"
TOOL = "system-diagnostics/scripts/diagnose.py"
# Plan and tool state, not code: `advance` itself edits these, and that must not make a run stale.
_NOT_CODE = (".TODO/", ".diagnostics/", ".frontier/", ".refactor/")


def code_state(root: Path) -> str | None:
    """Hash of every file git would commit now. The same content gives the same hash before and after the commit."""
    head = regress_refs.rev_parse(root, "HEAD")
    commit = regress_refs.snapshot_uncommitted(root, head) if head else None
    rc, listing = regress_refs.git(root, "ls-tree", "-r", "-z", commit) if commit else (1, "")
    if rc != 0:
        return None
    entries = [e for e in listing.split("\0") if e and not e.split("\t", 1)[-1].startswith(_NOT_CODE)]
    return hashlib.sha256("\0".join(entries).encode("utf-8", "replace")).hexdigest()


def start_full_run(root: Path, args: Any) -> str | None:
    """State to record when this run is a full one in a repo that ships the tool, else None. Call it before the steps start."""
    partial = args.checks or args.tests or args.skip_lint or args.dry_run
    return None if partial or not (root / TOOL).is_file() else code_state(root)


def record(root: Path, state: str | None, exit_code: int) -> None:
    """Keep the last full run; a later failure replaces an earlier pass."""
    if state is None:
        return
    path = root / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"state": state, "exit_code": exit_code, "timestamp": datetime.now(timezone.utc).isoformat()}
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def status(root: Path) -> str:
    """One word about the last full run; see the module docstring."""
    try:
        data = json.loads((root / RECORD).read_text(encoding="utf-8"))
        recorded, exit_code = data["state"], data["exit_code"]
    except (OSError, ValueError, KeyError, TypeError):
        return "missing"
    current = code_state(root)
    if current is None:
        return "unknown"
    if recorded != current:
        return "stale"
    return "passed" if exit_code == 0 else "failed"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Print whether the last full `ci --fast` covers the current code")
    parser.add_argument("--root", default=".", help="Repository root (default: .)")
    print(status(Path(parser.parse_args().root).resolve()))
