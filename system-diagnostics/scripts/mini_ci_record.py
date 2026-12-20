#!/usr/bin/env python3
"""Remember which code the last full `diagnose.py ci --fast` tested, so `plan_engine advance` can ask for a run when none covers the current code.

Stored in `.diagnostics/ci_full.json` (local, git-ignored). Run as a script it prints one word:
`passed`, `failed`, `stale` (the last run tested other code), `missing`, or `unknown` (git cannot read the code).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import regress_refs
from cdp_chrome import find_chrome_executable

RECORD = Path(".diagnostics") / "ci_full.json"
TOOL = "system-diagnostics/scripts/diagnose.py"
# Plan and tool state, not code: `advance` itself edits these, and that must not make a run stale.
_NOT_CODE = (".TODO/", ".diagnostics/", ".frontier/", ".refactor/")
_VERSION = re.compile(r"\d+(\.\d+){2,3}")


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
    partial = (
        getattr(args, "checks", False)
        or getattr(args, "tests", None)
        or getattr(args, "skip_lint", False)
        or getattr(args, "dry_run", False)
    )
    return None if partial or not (root / TOOL).is_file() else code_state(root)


def chrome_version() -> str | None:
    """Version of the Chrome the browser tests would start, or None when there is none.

    On Windows ``chrome.exe --version`` opens a window instead of printing, so the version folder next to it is read.
    """
    exe = Path(find_chrome_executable())
    if platform.system() == "Windows":
        dirs = sorted((d.name for d in exe.parent.glob("*") if _VERSION.fullmatch(d.name)), key=_version_key) if exe.is_file() else []
        return f"{exe.stem} {dirs[-1]}" if dirs else None
    try:
        res = subprocess.run([str(exe), "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return (res.stdout.strip() or None) if res.returncode == 0 else None


def _version_key(name: str) -> tuple[int, ...]:
    return tuple(int(p) for p in name.split("."))


def record(root: Path, state: str | None, exit_code: int) -> None:
    """Keep the last full run, with the Chrome it used; a later failure replaces an earlier pass."""
    if state is None:
        return
    chrome = chrome_version()
    print(f"[mini-ci] Chrome: {chrome or 'not found (browser tests skip)'}")
    path = root / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"state": state, "exit_code": exit_code, "timestamp": datetime.now(timezone.utc).isoformat(), "chrome": chrome}
    payload = json.dumps(data, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".ci_full_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
        os.replace(tmp_name, path)
    except OSError:
        Path(tmp_name).unlink(missing_ok=True)
        raise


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
    parser.add_argument("--chrome", action="store_true", help="Print the Chrome version the browser tests would use instead")
    cli = parser.parse_args()
    print(f"Chrome: {chrome_version() or 'not found'}" if cli.chrome else status(Path(cli.root).resolve()))
