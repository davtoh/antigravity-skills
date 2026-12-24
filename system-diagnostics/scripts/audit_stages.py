#!/usr/bin/env python3
"""Staged ruff/mypy execution for `diagnose.py audit` (system-diagnostics).

Each stage (`ruff`, `mypy`, `smells`) emits a `[stage]` marker, heartbeats the active
run's `state.json`, honours a per-stage timeout and reports an explicit
`SKIPPED (tool missing)` / `TIMEOUT` status instead of a silent PASS.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

try:
    import run_state
    from git_files import is_ignored
except ImportError:
    from . import run_state  # type: ignore[no-redef]
    from .git_files import is_ignored  # type: ignore[no-redef]

STAGES = ("ruff", "mypy", "smells")
DEFAULT_STAGE_TIMEOUT = 120.0
_NO_PYTHON = "There are no .py[i] files in directory"

_LINTERS: tuple[tuple[str, list[str], Callable[[str], bool], str], ...] = (
    ("ruff", ["check", "--no-cache", "--select", "E,F,W", "--ignore", "E501,E701,E402", "--output-format", "concise"],
     lambda ln: bool(ln.strip()) and not ln.startswith("Found "), "lint issue"),
    ("mypy", ["--no-incremental", "--cache-dir", os.devnull, "--no-error-summary", "--ignore-missing-imports",
              "--follow-imports=silent", "--explicit-package-bases"],
     lambda ln: "error:" in ln, "type error"),
)


def mark_stage(name: str) -> None:
    """Print a `[stage]` marker to stderr (stdout may be `--json`) and heartbeat the active run's state.json (if any)."""
    print(f"[stage] {name}", file=sys.stderr, flush=True)
    run = getattr(run_state, "ACTIVE", None)
    if run is not None:
        run.update(stage=name)


def stage_selected(only: str | None, name: str) -> bool:
    return only in (None, "", name)


def resolve_python(target: Path, fallback: str) -> str:
    """Venv-first interpreter: `.venv/Scripts/python.exe` / `.venv/bin/python` near target, else fallback."""
    for base in (target, *target.resolve().parents[:3]):
        base = base if base.is_dir() else base.parent
        for venv in (".venv", "venv"):
            exe = base / venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            if exe.is_file():
                return str(exe)
    return fallback or sys.executable


def _run(cmd: list[str], cwd: Path, env: dict[str, str], timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False, timeout=timeout)


def _gitignore_flag(version: Any, target: Path) -> list[str]:
    """mypy 1.16+ can leave out what git ignores (ruff always does); not for a folder that is ignored itself."""
    found = re.match(r"mypy (\d+)\.(\d+)", version) if isinstance(version, str) else None
    if not found or (int(found[1]), int(found[2])) < (1, 16) or not target.is_dir() or is_ignored(target):
        return []
    return ["--exclude-gitignore"]


def run_linter(py_bin: str, mod: str, args: list[str], cwd: Path, match_fn: Any, label: str,
               timeout: float = DEFAULT_STAGE_TIMEOUT) -> tuple[str, int, list[str]]:
    """Return (status, exit_code, logs); status in PASS|FLAGGED|ERROR|SKIPPED|TIMEOUT. The last of *args* is the target."""
    env = {**os.environ, "PYTHONSAFEPATH": "1"}
    try:
        version = _run([py_bin, "-m", mod, "--version"], cwd, env, timeout)
        if version.returncode != 0:
            return "SKIPPED", 0, [f"[{mod}] SKIPPED (tool missing in {py_bin})."]
        proc = _run([py_bin, "-m", mod, *_gitignore_flag(version.stdout, cwd.joinpath(*args[-1:])), *args], cwd, env, timeout)
    except subprocess.TimeoutExpired:
        return "TIMEOUT", 1, [f"[{mod}] TIMEOUT: exceeded {timeout:g}s (use --only/--path to scope)."]
    except Exception as exc:  # noqa: BLE001 - reported as skipped, never silent
        return "SKIPPED", 0, [f"[{mod}] SKIPPED ({type(exc).__name__}: {exc})."]
    if proc.returncode == 0:
        return "PASS", 0, [f"[{mod}] PASS: 0 {label}s found."]
    if mod == "mypy" and _NO_PYTHON in (proc.stderr or "") + (proc.stdout or ""):  # exit 2, but nothing went unchecked
        return "PASS", 0, ["[mypy] PASS: no Python files to check."]
    lines = [ln for ln in (proc.stdout or "").splitlines() if match_fn(ln)]
    if not lines:
        return "ERROR", 1, _unparsed_failure(mod, label, proc)
    if mod == "mypy" and proc.returncode == 2:  # it stopped before checking: the line is the blocker, not a finding
        return "ERROR", 1, [f"[{mod}] ERROR: exit 2, nothing was checked; stopped by:", *_top5(lines),
                            "  Run `audit --path <folder>` once per folder (relative import: the folder above the file's), or fix that line."]
    return "FLAGGED", 1, [f"[{mod}] Flagged {len(lines)} {label}(s) (top 5 shown):", *_top5(lines)]


def _top5(lines: list[str]) -> list[str]:
    out = [f"  {ln}" for ln in lines[:5]]
    if len(lines) > 5:
        out.append(f"  ... and {len(lines) - 5} more issues omitted to conserve tokens.")
    return out


def _unparsed_failure(mod: str, label: str, proc: subprocess.CompletedProcess[str]) -> list[str]:
    """Non-zero exit with no parsable findings: surface stderr (config/CLI errors), else raw stdout."""
    raw = [ln for ln in (proc.stderr or "").splitlines() if ln.strip()]
    source = "stderr"
    if not raw:
        raw, source = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()], "stdout"
    head = f"[{mod}] ERROR: exit {proc.returncode} with no {label}s parsed ({source} below):"
    return [head, *_top5(raw)] if raw else [f"[{mod}] ERROR: exit {proc.returncode} with no output."]


def run_typecheck_stages(target: Path, py_bin: str, only: str | None = None,
                         timeout: float = DEFAULT_STAGE_TIMEOUT) -> tuple[int, list[str]]:
    """Run selected ruff/mypy stages scoped to `target`; return (exit_code, logs)."""
    if target.is_file() and target.suffix.lower() != ".py":
        return 0, [f"[typecheck] SKIPPED: Non-Python target {target.name}."]
    cwd = target if target.is_dir() else target.parent
    while (cwd / "__init__.py").is_file() and cwd.parent != cwd:
        cwd = cwd.parent
    py_bin = resolve_python(target, py_bin)
    logs: list[str] = []
    code, skipped = 0, []
    for mod, args, fn, lbl in _LINTERS:
        if not stage_selected(only, mod):
            continue
        mark_stage(mod)
        status, rc, m_logs = run_linter(py_bin, mod, [*args, str(target)], cwd, fn, lbl, timeout)
        code = max(code, rc)
        logs.extend(m_logs)
        if status == "SKIPPED":
            skipped.append(mod)
    if skipped:
        logs.append(f"[typecheck] SKIPPED (tool missing): {', '.join(skipped)} not runnable with {py_bin}.")
    return code, logs
