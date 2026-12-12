#!/usr/bin/env python3
"""Optional-tool discovery (split from auxiliary_tool_bridge)."""

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

try:
    from campaign_manager import get_repo_root  # noqa: F401
except ImportError:
    from .campaign_manager import get_repo_root  # noqa: F401

def _tool_search_paths(name: str, base_target: Path, root: Path) -> list[str]:
    """Assemble candidate filepaths for an optional diagnostic tool."""
    home = Path.home()
    sibling_dir = Path(__file__).resolve().parent.parent.parent
    sys_diag_dir = Path(os.environ["SYSTEM_DIAGNOSTICS_DIR"]) if os.environ.get("SYSTEM_DIAGNOSTICS_DIR") else None
    paths = [
        os.environ.get(f"{name.upper()}_PATH", ""),
        str(sys_diag_dir / "scripts" / f"{name}.py") if sys_diag_dir else "",
        str(base_target / "scripts" / f"{name}.py"),
        str(root / "scripts" / f"{name}.py"),
        str(sibling_dir / "system-diagnostics" / "scripts" / f"{name}.py"),
        str(root / ".claude" / "skills" / "system-diagnostics" / "scripts" / f"{name}.py"),
        str(home / ".claude" / "skills" / "system-diagnostics" / "scripts" / f"{name}.py"),
        str(home / ".gemini" / "config" / "skills" / "system-diagnostics" / "scripts" / f"{name}.py"),
    ]
    if name in ("cdp_inspect", "docker_audit"):
        paths.extend([
            str(sibling_dir / "frontier-architect" / "scripts" / f"{name}.py"),
            str(home / ".claude" / "skills" / "frontier-architect" / "scripts" / f"{name}.py"),
            str(home / ".gemini" / "config" / "skills" / "frontier-architect" / "scripts" / f"{name}.py"),
        ])
    elif name == "diagnose":
        paths.append(str(root / ".gemini" / "skills" / "system-diagnostics" / "scripts" / "diagnose.py"))
        paths.append(str(home / ".claude" / "skills" / "system-diagnostics" / "scripts" / "diagnose.py"))
    return paths

def _find_candidate_tools(base_target: Path, root: Path) -> dict[str, str]:
    """Scan candidate locations for optional diagnostic and inspection CLIs."""
    found: dict[str, str] = {}
    for name in ("diagnose", "cdp_inspect", "docker_audit"):
        for p in _tool_search_paths(name, base_target, root):
            if p and Path(p).is_file():
                found[name] = p
                break
    return found

def _find_virtualenv_python(base_target: Path, root: Path) -> str:
    candidates = [
        base_target / ".venv", base_target / "venv", base_target / "env",
        root / ".venv", root / "venv", root / "env",
    ]
    for v in candidates:
        if v.is_dir():
            py_bin = v / "Scripts" / "python.exe" if os.name == "nt" else v / "bin" / "python"
            if py_bin.is_file():
                return str(py_bin)
    return ""

def discover_optional_tools(target: Path | None = None) -> dict[str, str]:
    """Locate optional auxiliary tools from sibling skills or workspace without hard dependencies."""
    base_target = Path(target).resolve() if target else Path.cwd()
    root = get_repo_root(base_target)
    found = _find_candidate_tools(base_target, root)
    py_bin = _find_virtualenv_python(base_target, root)
    if py_bin:
        found["virtualenv_python"] = py_bin
    return found
