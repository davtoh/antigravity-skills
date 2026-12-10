#!/usr/bin/env python3
"""Repo-root, .refactor dir and git SHA helpers (split from campaign_manager)."""

import subprocess
from pathlib import Path

def get_repo_root(target: Path | None = None) -> Path:
    """Find the root git repository or .refactor directory containing target."""
    cur = (target or Path.cwd()).resolve()
    for parent in [cur, *cur.parents]:
        if (parent / ".git").exists() or (parent / ".refactor").exists():
            return parent
    return cur

def get_refactor_dir(target: Path | None = None) -> Path:
    """Get or create the .refactor state directory with subfolders and self-contained .gitignore."""
    rdir = get_repo_root(target) / ".refactor"
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / "scripts").mkdir(parents=True, exist_ok=True)
    (rdir / "artifacts").mkdir(parents=True, exist_ok=True)
    gitignore = rdir / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text(
            "# Local refactoring campaign state, snapshots, and helper scripts\n"
            "# Ignored by default so they never pollute git status; use `git add -f` if versioning is desired.\n"
            "*\n",
            encoding="utf-8",
        )
    return rdir

def get_git_sha(target_dir: Path) -> str:
    """Resolve the active HEAD commit SHA."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=target_dir,
            capture_output=True,
            text=True,
            check=False,
            encoding="utf-8",
            errors="replace",
        )
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except Exception:
        return ""
