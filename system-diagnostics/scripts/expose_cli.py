#!/usr/bin/env python3
"""``diagnose.py expose``: inspect/install user-PATH shims for the diagnostics CLIs.

Never touches repo files; shell rc files are untouched unless ``--add-path`` is explicitly passed. Shims go to a user bin dir (default ``~/.local/bin``);
each carries a marker so only shims we wrote are ever overwritten or removed.

4-Gate Exposure Allowlist Policy (curated ``SHIMS`` only — never auto-expose all subcommands):
1. Standalone human workflow (PR prep, CI, repo orientation, plan inspection).
2. Read-only or dry-run safe by default (no silent repo mutation without explicit flags).
3. Collision-free hyphenated command name (avoid generic verbs like ``audit``, ``scan``, ``run``).
4. Stable CLI contract backed by unit tests and documented in ``cli-cheatsheet.md``.
"""

import argparse
import json
import os
import shlex
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

MARKER = "antigravity-skills expose shim"
SCRIPTS_DIR = Path(__file__).resolve().parent
# name -> (sibling-skill-relative script, fixed leading args)
SHIMS: dict[str, tuple[str, list[str]]] = {
    "diagnose": ("system-diagnostics/scripts/diagnose.py", []),
    "pr-desc": ("system-diagnostics/scripts/diagnose.py", ["changelog", "pr-description"]),
    "mini-ci": ("system-diagnostics/scripts/diagnose.py", ["ci"]),
    "arch-map": ("system-diagnostics/scripts/diagnose.py", ["arch-map"]),
    "transcript-audit": ("system-diagnostics/scripts/diagnose.py", ["transcript-audit"]),
    "plan-status": ("frontier-architect/scripts/plan_engine.py", ["plan-status"]),
    "repo-brief": ("system-diagnostics/scripts/diagnose.py", ["brief"]),
    "commit-hint": ("system-diagnostics/scripts/diagnose.py", ["commit-hint"]),
    "plan-doctor": ("frontier-architect/scripts/plan_engine.py", ["plan-doctor"]),
}
GIT_ALIAS = "pr-desc"
GIT_ALIASES: tuple[str, ...] = ("pr-desc", "plan-status", "repo-brief", "commit-hint")


def default_bin_dir() -> Path:
    return Path(os.getenv("EXPOSE_BIN_DIR") or (Path.home() / ".local" / "bin"))


def _skills_root() -> Path:
    return SCRIPTS_DIR.parent.parent


def _shim_path(bin_dir: Path, name: str, windows: bool) -> Path:
    return bin_dir / (f"{name}.cmd" if windows else name)


def render_shim(name: str, windows: bool | None = None) -> str | None:
    """Return shim text for ``name`` or None when its target script is missing."""
    windows = (sys.platform == "win32") if windows is None else windows
    rel, lead = SHIMS[name]
    target = _skills_root() / rel
    if not target.is_file():
        return None
    launcher = SCRIPTS_DIR / ("py.cmd" if windows else "py.sh")
    if windows:
        return f'@echo off\r\nREM {MARKER}\r\n"{launcher}" "{target}" {" ".join(lead)} %*\r\n'
    lead_s = " ".join(shlex.quote(a) for a in lead)
    return f'#!/bin/sh\n# {MARKER}\nexec sh {shlex.quote(str(launcher))} {shlex.quote(str(target))} {lead_s} "$@"\n'


def _on_path(bin_dir: Path) -> bool:
    parts = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    return str(bin_dir.resolve()) in {str(Path(p).expanduser().resolve()) for p in parts}


def _state(path: Path, want: str | None) -> str:
    if want is None:
        return "target-missing"
    if not path.exists():
        return "absent"
    text = path.read_text(encoding="utf-8", errors="replace")
    if MARKER not in text:
        return "foreign-file"
    return "installed" if text.replace("\r\n", "\n") == want.replace("\r\n", "\n") else "stale"


def inspect(bin_dir: Path, windows: bool | None = None) -> dict[str, Any]:
    windows = (sys.platform == "win32") if windows is None else windows
    shims = {n: _state(_shim_path(bin_dir, n, windows), render_shim(n, windows)) for n in SHIMS}
    return {"bin_dir": str(bin_dir), "on_path": _on_path(bin_dir), "shims": shims}


def install(bin_dir: Path, windows: bool | None = None) -> dict[str, str]:
    """Write/refresh our shims; never overwrite a foreign file. Returns name -> outcome."""
    windows = (sys.platform == "win32") if windows is None else windows
    bin_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, str] = {}
    for name, state in inspect(bin_dir, windows)["shims"].items():
        if state in ("absent", "stale"):
            path = _shim_path(bin_dir, name, windows)
            path.write_text(render_shim(name, windows) or "", encoding="utf-8", newline="")
            if not windows:
                path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            out[name] = "written" if state == "absent" else "updated"
        else:
            out[name] = f"skipped ({state})"
    return out


def uninstall(bin_dir: Path, windows: bool | None = None) -> dict[str, str]:
    windows = (sys.platform == "win32") if windows is None else windows
    out: dict[str, str] = {}
    for name in SHIMS:
        path = _shim_path(bin_dir, name, windows)
        if path.is_file() and MARKER in path.read_text(encoding="utf-8", errors="replace"):
            path.unlink()
            out[name] = "removed"
    return out


def _add_path_windows(target_dir: str) -> str:
    import ctypes
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
        try:
            existing, reg_type = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            existing, reg_type = "", winreg.REG_EXPAND_SZ
        parts = [p.strip() for p in str(existing).split(";") if p.strip()]
        if any(p.lower() == target_dir.lower() for p in parts):
            return "already in user PATH (restart shell)"
        new_val = ";".join([*parts, target_dir])
        winreg.SetValueEx(key, "Path", 0, reg_type, new_val)
    try:
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 1000, None)
    except OSError:
        pass
    return f"added {target_dir} to user PATH (restart shell to pick up)"


def _add_path_posix(target_dir: str) -> str:
    home = Path.home()
    rc = next((home / name for name in (".profile", ".bashrc", ".zshrc") if (home / name).exists()), home / ".profile")
    text = rc.read_text(encoding="utf-8", errors="replace") if rc.exists() else ""
    if target_dir in text or MARKER in text:
        return f"already referenced in {rc}"
    line = f'\nexport PATH="{target_dir}:$PATH"  # {MARKER}\n'
    rc.write_text(text + line, encoding="utf-8")
    return f"added to {rc} (source or restart shell)"


def add_to_path(bin_dir: Path, windows: bool | None = None) -> str:
    """Persist ``bin_dir`` onto the user's PATH (Windows registry or POSIX shell profile)."""
    windows = (sys.platform == "win32") if windows is None else windows
    if _on_path(bin_dir):
        return "already on PATH"
    target = str(bin_dir.expanduser().resolve())
    return _add_path_windows(target) if windows else _add_path_posix(target)


def set_git_alias(bin_dir: Path, windows: bool | None = None) -> dict[str, str]:
    """Set global ``git <alias>`` entries for basic workflow shims (user git config only)."""
    windows = (sys.platform == "win32") if windows is None else windows
    outcomes: dict[str, str] = {}
    for alias in GIT_ALIASES:
        shim = _shim_path(bin_dir, alias, windows)
        cmd_val = f"!{shlex.quote(shim.as_posix() if windows else str(shim))}"
        res = subprocess.run(["git", "config", "--global", f"alias.{alias}", cmd_val],
                             capture_output=True, text=True, timeout=10.0)
        outcomes[alias] = "alias set" if res.returncode == 0 else f"alias failed: {res.stderr.strip()}"
    return outcomes


def register_parser(sub: Any) -> None:
    p = sub.add_parser("expose", help="Inspect/install user-PATH shims (diagnose, pr-desc, mini-ci, plan-status, ...)")
    p.add_argument("--bin-dir", default=None, help="Shim directory (default: $EXPOSE_BIN_DIR or ~/.local/bin)")
    p.add_argument("--install", action="store_true", help="Write/refresh shims (default is inspect-only)")
    p.add_argument("--uninstall", action="store_true", help="Remove shims this tool wrote")
    p.add_argument("--add-path", action="store_true", help="Add bin-dir to user PATH (Windows registry or POSIX profile)")
    p.add_argument("--git-alias", action="store_true",
                   help=f"Also set global git aliases ({', '.join(GIT_ALIASES)})")
    p.add_argument("--json", action="store_true", help="Output JSON")


def cmd_expose(args: argparse.Namespace) -> int:
    bin_dir = Path(args.bin_dir).expanduser() if args.bin_dir else default_bin_dir()
    actions: dict[str, Any] = {}
    if args.uninstall:
        actions["uninstall"] = uninstall(bin_dir)
    elif args.install:
        actions["install"] = install(bin_dir)
        if args.git_alias:
            actions["git_aliases"] = set_git_alias(bin_dir)
    if getattr(args, "add_path", False):
        actions["add_path"] = add_to_path(bin_dir)
    elif getattr(args, "git_alias", False) and not args.install and not args.uninstall:
        actions["git_aliases"] = set_git_alias(bin_dir)
    report = {**inspect(bin_dir), **({"actions": actions} if actions else {})}
    if args.json:
        print(json.dumps(report, indent=2))
        return 0
    print(f"[expose] bin dir: {report['bin_dir']} (on PATH: {'yes' if report['on_path'] else 'NO'})")
    for name, state in report["shims"].items():
        print(f"  {name:<18} {state}")
    for k, v in actions.items():
        print(f"[expose] {k}: {v}")
    if not report["on_path"] and "add_path" not in actions:
        print(f'[expose] add to PATH yourself or pass --add-path: export PATH="{bin_dir}:$PATH"')
    if not (args.install or args.uninstall or getattr(args, "add_path", False) or getattr(args, "git_alias", False)):
        print("[expose] inspect only; re-run with --install to write shims")
    return 0
