#!/usr/bin/env python3
"""Pending-commit SHA reconciliation (split from plan_state; re-exported there; not plan_reconcile.py)."""

from pathlib import Path
from typing import Any
import subprocess

from plan_commit_resolve import refresh_milestone_shas


def _tree_dirty(root: Path) -> bool:
    """True when non-plan-metadata files are modified, or when git status fails (conservative)."""
    try:
        st = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3.0)
    except Exception:
        return True
    prefixes = (".frontier", ".TODO", ".plans", ".refactor", ".changelogs")
    return st.returncode != 0 or any(len(ln) > 3 and not ln[3:].strip().replace("\\", "/").startswith(prefixes) for ln in st.stdout.splitlines())


def reconcile_pending_commits(root: Path, ps: dict[str, Any]) -> bool:
    """Resolve ``pending:<base_sha>`` markers once git HEAD advances on a clean tree.

    Returns True whenever ``state.json`` was mutated (including sha refreshes on a dirty tree).
    """
    from plan_state import get_frontier_dir, get_git_sha, load_json  # lazy: plan_state re-exports this module
    head_sha = get_git_sha(root)
    if not head_sha:
        return False
    dirty = _tree_dirty(root)
    from plan_state_io import patch_plan_state
    refreshed = refresh_milestone_shas(root, ps, dirty=dirty)
    if refreshed:
        patch_plan_state(get_frontier_dir(root) / "plans" / ps["slug"] / "state.json", ps, shas=True)
    if dirty:
        return refreshed
    done = [m for m in ps.get("milestones", []) if m.get("status") == "completed"]
    if not done:
        return refreshed
    fdir, changed = get_frontier_dir(root), False
    for m in done:
        sha = str(m.get("commit_sha") or "")
        if not sha.startswith("pending:") or sha.split(":", 1)[1] == head_sha:
            continue
        c_info = (ps.get("child_plans") or {}).get(str(m.get("index")))
        if isinstance(c_info, dict) and c_info.get("slug") and (child_ps := load_json(fdir / "plans" / c_info["slug"] / "state.json", {})):
            reconcile_pending_commits(root, child_ps)
            c_done = [cm.get("commit_sha") for cm in child_ps.get("milestones", []) if cm.get("status") == "completed"]
            if c_done and c_done[-1] and not str(c_done[-1]).startswith("pending:"):
                m["commit_sha"], changed = c_done[-1], True
            if c_done:
                continue
        if m is done[-1]:
            m["commit_sha"] = head_sha
            changed = True
    if changed:
        patch_plan_state(fdir / "plans" / ps["slug"] / "state.json", ps, shas=True)
    return changed or refreshed
