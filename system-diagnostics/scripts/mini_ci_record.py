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
import shutil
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


def node_version() -> str | None:
    """Version of the ``node`` on PATH, which runs the HUD tests, or None when there is none (those tests skip)."""
    exe = shutil.which("node")
    try:
        res = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=15, check=False) if exe else None
    except (OSError, subprocess.SubprocessError):
        return None
    return (res.stdout.strip() or None) if res and res.returncode == 0 else None


def run_setup(python_bin: str, suites: list[list[str]]) -> dict[str, Any]:
    """What a test result depends on besides the code: the Python, the Chrome, the Node and the suite commands."""
    try:
        res = subprocess.run([python_bin, "-VV"], capture_output=True, text=True, timeout=15, check=False)
        python = res.stdout.strip() if res.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        python = ""
    return {"python": f"{python_bin} {python}" if python else None, "chrome": chrome_version(), "node": node_version(),
            "suites": hashlib.sha256(json.dumps(suites).encode()).hexdigest()}


def matching_pass(root: Path, state: str | None, setup: dict[str, Any]) -> dict[str, Any] | None:
    """The record of the last full run when it answers for this one too: same code and setup, passed, nothing flaky."""
    try:
        data = json.loads((root / RECORD).read_text(encoding="utf-8"))
        same = data["state"] == state and all(data[key] == value for key, value in setup.items())
        return data if state and setup["python"] and same and data["exit_code"] == 0 and data["reusable"] is True else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def print_reused(data: dict[str, Any]) -> None:
    print(f"[mini-ci] REUSED: the suites passed on this same code, Python, Chrome and Node at {data['timestamp']}, so they were not run again "
          "(`--force` runs them). Result of that run:")
    if data.get("total"):
        print(data["total"], flush=True)


def record(root: Path, state: str | None, exit_code: int, setup: dict[str, Any] | None = None, *, clean: bool = False, total: str = "") -> None:
    """Keep the last full run, with the Chrome it used; a later failure replaces an earlier pass.

    ``clean``: a normal run without a flaky test. It can be reused, unless a file changed while the tests ran.
    """
    if state is None:
        return
    chrome = setup["chrome"] if setup else chrome_version()
    print(f"[mini-ci] Chrome: {chrome or 'not found (browser tests skip)'}")
    path = root / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    reusable = bool(clean and setup and exit_code == 0 and code_state(root) == state)
    data = {"state": state, "exit_code": exit_code, "timestamp": datetime.now(timezone.utc).isoformat(), **(setup or {}),
            "chrome": chrome, "reusable": reusable, "total": total}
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
