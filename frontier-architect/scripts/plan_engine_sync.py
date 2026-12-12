#!/usr/bin/env python3
"""Advance helpers (git probe, parent auto-sync) extracted from plan_engine (budget split)."""

from pathlib import Path
from typing import Any
import subprocess

from plan_parser import patch_milestone_checkboxes
from plan_state import bootstrap_plan, get_frontier_dir, record_milestone_advance, resolve_plan_path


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


def _auto_sync_parent(root: Path, ps: dict[str, Any], sha: str | None, now_iso: str, no_sync: bool) -> tuple[str, int, bool] | None:
    """Auto-advance the linked parent Master Milestone when a child plan completes."""
    if no_sync or ps.get("status") != "completed" or not isinstance(ps.get("parent_plan"), dict):
        return None
    p = ps["parent_plan"]
    parent_p = resolve_plan_path(root, p.get("slug"))
    p_idx = p.get("milestone")
    if not parent_p or p_idx is None:
        return None
    _ws, parent_ps = bootstrap_plan(root, parent_p)
    if any(m.get("index") == p_idx and m.get("status") == "completed" for m in parent_ps.get("milestones", [])):
        return None
    patch_milestone_checkboxes(parent_p, int(p_idx))
    parent_ps = record_milestone_advance(get_frontier_dir(root), parent_ps, int(p_idx), sha or "", now_iso)
    from plan_digest import write_learning_scaffold
    from plan_telemetry import rollup_child_retrospective
    rollup_child_retrospective(root, parent_ps, int(p_idx), refresh=True)
    parent_completed = parent_ps.get("status") == "completed"
    write_learning_scaffold(root, parent_ps["slug"], backfill=parent_completed)
    if parent_completed:
        from plan_digest import build_workspace_digest, write_workspace_scaffold
        write_workspace_scaffold(root, build_workspace_digest(root, backfill=False))
    return parent_ps["slug"], int(p_idx), parent_completed
