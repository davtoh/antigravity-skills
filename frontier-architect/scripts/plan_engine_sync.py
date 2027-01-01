#!/usr/bin/env python3
"""Advance helpers (git probe, parent auto-sync) extracted from plan_engine (budget split)."""

from pathlib import Path
from typing import Any
import subprocess

from plan_parser import patch_milestone_checkboxes, slugify
from plan_state import bootstrap_plan, get_frontier_dir, load_json, record_milestone_advance, resolve_plan_path


def _get_working_tree_code_changes(root: Path) -> tuple[list[str], bool]:
    """Return modified/untracked files excluding internal plan/ledger state and whether git was probed."""
    try:
        res = subprocess.run(
            ["git", "status", "--porcelain"], cwd=str(root),
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3.0,
        )
        if res.returncode != 0:
            return [], False
        tracking_prefixes = (".frontier", ".TODO", ".plans", ".refactor", ".changelogs")
        code_files = []
        for line in res.stdout.splitlines():
            if len(line) > 3:
                filepath = line[3:].strip()
                if " -> " in filepath:
                    filepath = filepath.split(" -> ")[-1].strip()
                norm = filepath.replace("\\", "/")
                if not any(norm == p or norm.startswith(f"{p}/") or f"/{p}/" in norm for p in tracking_prefixes):
                    code_files.append(norm)
        return code_files, True
    except Exception:
        return [], False


def _parent_milestone_completed(parent_ps: dict[str, Any], idx: int) -> bool:
    """True when parent state already records milestone ``idx`` as completed."""
    return any(m.get("index") == idx and m.get("status") == "completed" for m in parent_ps.get("milestones", []))


def _auto_sync_parent(root: Path, ps: dict[str, Any], sha: str | None, now_iso: str, no_sync: bool) -> tuple[str, int, bool] | None:
    """Auto-advance the linked parent Master Milestone when a child plan completes."""
    if no_sync or ps.get("status") != "completed" or not isinstance(ps.get("parent_plan"), dict):
        return None
    p = ps["parent_plan"]
    parent_p = resolve_plan_path(root, p.get("slug"))
    p_idx = p.get("milestone")
    if not parent_p or p_idx is None:
        return None
    idx, fdir = int(p_idx), get_frontier_dir(root)
    # Check persisted state before bootstrap_plan so a newly completed 0-task child still triggers sync & rollup.
    prev_parent = load_json(fdir / "plans" / slugify(parent_p.stem) / "state.json", {})
    if _parent_milestone_completed(prev_parent, idx):
        return None
    _ws, parent_ps = bootstrap_plan(root, parent_p)
    if not prev_parent and _parent_milestone_completed(parent_ps, idx):
        return None
    patch_milestone_checkboxes(parent_p, idx)
    parent_ps = record_milestone_advance(fdir, parent_ps, idx, sha or "", now_iso)
    from plan_digest import write_learning_scaffold
    from plan_telemetry import rollup_child_retrospective
    rollup_child_retrospective(root, parent_ps, idx, refresh=True)
    parent_completed = parent_ps.get("status") == "completed"
    write_learning_scaffold(root, parent_ps["slug"], backfill=parent_completed)
    if parent_completed:
        from plan_digest import build_workspace_digest, write_workspace_scaffold
        write_workspace_scaffold(root, build_workspace_digest(root, backfill=False))
    return parent_ps["slug"], idx, parent_completed
