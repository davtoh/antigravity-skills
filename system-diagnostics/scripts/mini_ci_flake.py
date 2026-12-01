#!/usr/bin/env python3
"""Mini-CI flake detection helpers: CI-matrix gap warning, stress env, repeat loop."""

from __future__ import annotations

import platform
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, Mapping

_OS_LIST_RE = re.compile(r"^\s*os\s*:\s*\[([^\]]*)\]", re.MULTILINE)
_OS_BLOCK_RE = re.compile(r"^(\s*)os\s*:\s*(?:#.*)?$")
_YAML_ITEM_RE = re.compile(r"^(\s*)-\s+(.+?)\s*$")
_HOST_TO_RUNNER = {"darwin": "macos", "windows": "windows", "linux": "ubuntu"}


def _parse_block_os_lists(text: str) -> set[str]:
    """Extract multi-line YAML `os:\\n  - ubuntu-latest` runner entries."""
    found: set[str] = set()
    lines = text.splitlines()
    idx = 0
    while idx < len(lines):
        header = _OS_BLOCK_RE.match(lines[idx])
        if not header:
            idx += 1
            continue
        base_indent = len(header.group(1))
        idx += 1
        while idx < len(lines):
            stripped = lines[idx].strip()
            if not stripped or stripped.startswith("#"):
                idx += 1
                continue
            item = _YAML_ITEM_RE.match(lines[idx])
            if not item or len(item.group(1)) < base_indent:
                break
            val = item.group(2).split("#", 1)[0].strip().strip("'\"")
            if val:
                found.add(val)
            idx += 1
    return found


def parse_workflow_matrix(root: Path) -> list[str]:
    """Return sorted unique `os:` matrix entries (inline or multi-line) from `.github/workflows/*.yml`."""
    found: set[str] = set()
    wf_dir = root / ".github" / "workflows"
    if not wf_dir.is_dir():
        return []
    for wf in sorted(list(wf_dir.glob("*.yml")) + list(wf_dir.glob("*.yaml"))):
        text = wf.read_text(encoding="utf-8", errors="replace")
        for match in _OS_LIST_RE.finditer(text):
            found.update(t.strip().strip("'\"") for t in match.group(1).split(",") if t.strip())
        found.update(_parse_block_os_lists(text))
    return sorted(found)


def host_family(system: str | None = None) -> str:
    """Map platform.system() to a runner family (`macos`/`windows`/`ubuntu`)."""
    return _HOST_TO_RUNNER.get((system or platform.system()).lower(), (system or "unknown").lower())


def matrix_gap_warning(host_os: str, backend: str | None, matrix: list[str]) -> str | None:
    """Warn when the local host/backend does not cover any CI matrix runner."""
    if not matrix:
        return None
    family = "ubuntu" if backend in ("wsl", "docker") else host_family(host_os)
    if any(entry.lower().startswith(family) for entry in matrix):
        return None
    return (f"[mini-ci] WARNING: CI matrix is [{', '.join(matrix)}] but local run covers only "
            f"'{family}' ({backend or 'host'}); results may not reproduce CI.")


def print_gap_warning(root: Path, backend: str | None) -> None:
    """Print the matrix-gap warning (if any) for `root`."""
    warn = matrix_gap_warning(platform.system(), backend, parse_workflow_matrix(root))
    if warn:
        print(warn)


def stress_env(base: Mapping[str, str]) -> dict[str, str]:
    """Return env enabling stress mode (read by `cdp_inspect` via CI_SIMULATE_CHROME)."""
    env = dict(base)
    env.update({"CI_SIMULATE_CHROME": "1", "CI_STRESS": "1", "CI_SIMULATE_CHROME_DELAY": "1.0"})
    return env


def start_cpu_burner(count: int = 2) -> list[subprocess.Popen]:
    """Spawn busy-loop subprocesses to emulate a loaded CI runner."""
    code = "while True: pass"
    return [subprocess.Popen([sys.executable, "-c", code]) for _ in range(count)]


def stop_cpu_burner(procs: list[subprocess.Popen]) -> None:
    for proc in procs:
        proc.kill()
        proc.wait()


def run_repeat(run_once: Callable[[], int], repeat: int) -> int:
    """Run `run_once` up to `repeat` times; stop at the first non-zero exit code."""
    for idx in range(1, max(1, repeat) + 1):
        if repeat > 1:
            print(f"--- Mini-CI repeat {idx}/{repeat} ---")
        rc = run_once()
        if rc != 0:
            if repeat > 1:
                print(f"[mini-ci] Failed on iteration {idx}/{repeat}.")
            return rc
    return 0
