#!/usr/bin/env python3
"""Profile detection, changed-unit listing and test-command discovery for ``regress-audit`` (decision D5/D6)."""

import json
import os
import re
import shlex
import sys
from pathlib import Path
from typing import Any

from regress_refs import git

_NO_TEST = "no test specified"


def list_files(root: Path, sha: str) -> list[str]:
    """Repo files at ``sha`` relative to ``root`` (POSIX paths)."""
    rc, out = git(root, "ls-tree", "-r", "--name-only", sha, "--", ".")
    return out.splitlines() if rc == 0 else []


def skill_dirs(files: list[str]) -> list[str]:
    """Directories holding a ``SKILL.md``, restricted to ``skills/`` when that subtree has any (D4)."""
    dirs = sorted({str(Path(f).parent).replace("\\", "/") for f in files if Path(f).name == "SKILL.md"})
    scoped = [d for d in dirs if d.startswith("skills/")]
    return scoped or dirs


def detect_profile(base_files: list[str], head_files: list[str]) -> dict[str, Any]:
    """``skills`` if either ref has a SKILL.md, else ``generic``; lists skills added/removed between refs."""
    base_s, head_s = set(skill_dirs(base_files)), set(skill_dirs(head_files))
    profile = "skills" if base_s or head_s else "generic"
    return {
        "profile": profile,
        "skills": sorted(head_s | base_s),
        "skills_added": sorted(head_s - base_s),
        "skills_removed": sorted(base_s - head_s),
    }


def _owner(path: str, skills: list[str]) -> str:
    best = ""
    for s in skills:
        if (path == s or path.startswith(s + "/")) and len(s) > len(best):
            best = s
    return best or "(repo)"


def changed_units(root: Path, base: str, head: str, skills: list[str]) -> dict[str, dict[str, list[str]]]:
    """Per-skill ``{added, removed, modified}`` file lists from ``git diff --name-status base head``."""
    rc, out = git(root, "diff", "--name-status", "--no-renames", "--relative", base, head, "--", ".")
    units: dict[str, dict[str, list[str]]] = {}
    if rc != 0:
        return units
    kinds = {"A": "added", "D": "removed", "M": "modified", "T": "modified"}
    for line in out.splitlines():
        status, _, path = line.partition("\t")
        kind = kinds.get(status[:1])
        if kind and path:
            bucket = units.setdefault(_owner(path, skills), {"added": [], "removed": [], "modified": []})
            bucket[kind].append(path)
    return units


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _probe_python(root: Path) -> list[str] | None:
    toml = _read(root / "pyproject.toml")
    if "pytest" in toml or (root / "pytest.ini").is_file():
        return [sys.executable, "-m", "pytest", "-q"]
    return None


def _probe_node(root: Path) -> list[str] | None:
    try:
        script = json.loads(_read(root / "package.json") or "{}").get("scripts", {}).get("test", "")
    except (ValueError, AttributeError):
        return None
    return ["npm", "test", "--silent"] if script and _NO_TEST not in script else None


def split_command(cmd: str, *, posix: bool | None = None) -> list[str]:
    """Split a CLI command string into argv tokens, preserving Windows backslashes."""
    use_posix = (os.name != "nt") if posix is None else posix
    parts = shlex.split(cmd, posix=use_posix)
    if not use_posix:
        parts = [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in ('"', "'") else p for p in parts]
    return parts


def _unwrap_python_command(parts: list[str]) -> list[str]:
    """Unwrap `sh .../py.sh <script|args>` or `sh <script.py> ...` to `[sys.executable, ...]`."""
    if len(parts) > 2 and parts[0] == "sh" and (parts[1] == "py.sh" or parts[1].replace("\\", "/").endswith("/py.sh")):
        return [sys.executable, *parts[2:]]
    if len(parts) > 1 and parts[0] == "sh" and parts[1].endswith(".py"):
        return [sys.executable, *parts[1:]]
    return parts


def _probe_agents(root: Path) -> list[str] | None:
    """First command line of the fenced block under an AGENTS.md ``Verification Commands`` heading."""
    text = _read(root / "AGENTS.md")
    heading = re.search(r"^#+ [^\n]*Verification Commands[^\n]*$", text, re.M | re.I)
    block = re.search(r"```[a-z]*\n(.*?)```", text[heading.end():], re.S) if heading else None
    for line in (block.group(1).splitlines() if block else []):
        cmd = line.split(" #")[0].strip()
        if cmd and not cmd.startswith("#"):
            return _unwrap_python_command(split_command(cmd))
    return None


def discover_test_command(root: Path) -> dict[str, Any]:
    """D6 ladder: pyproject/pytest, package.json, go.mod, Cargo.toml, Makefile ``test``, AGENTS.md; else UNVERIFIED."""
    probes: list[tuple[str, Any]] = [
        ("pyproject.toml/pytest", lambda: _probe_python(root)),
        ("package.json scripts.test", lambda: _probe_node(root)),
        ("go.mod", lambda: ["go", "test", "./..."] if (root / "go.mod").is_file() else None),
        ("Cargo.toml", lambda: ["cargo", "test", "--quiet"] if (root / "Cargo.toml").is_file() else None),
        ("Makefile test", lambda: ["make", "test"] if re.search(r"^test\s*:", _read(root / "Makefile"), re.M) else None),
        ("AGENTS.md Verification Commands", lambda: _probe_agents(root)),
    ]
    for source, probe in probes:
        cmd = probe()
        if cmd:
            return {"command": cmd, "source": source, "status": "detected"}
    return {"command": None, "source": None, "status": "UNVERIFIED"}
