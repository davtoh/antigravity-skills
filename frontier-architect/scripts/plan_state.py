#!/usr/bin/env python3
"""State ledger and workspace persistence for Frontier Architect plans.

Manages machine-readable JSON state ledgers in <workspace>/.frontier/ including
workspace manifests, per-plan milestone states, verification baselines, and retrospectives.
"""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import json
import os
import subprocess
import sys
import tempfile
import time

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from plan_commit_resolve import refresh_milestone_shas
from plan_parser import STATUS_TAG_REGEX, discover_plans, parse_plan_markdown, slugify


def get_repo_root(target: Path | None = None) -> Path:
    """Find the root workspace or repository containing target."""
    cur = (target or Path.cwd()).resolve()
    for parent in [cur, *cur.parents]:
        if any((parent / d).exists() for d in (".git", ".frontier", ".plans", ".TODO")):
            return parent
    return cur


def get_frontier_dir(root: Path) -> Path:
    """Get or provision the .frontier ledger directory with self-contained .gitignore."""
    fdir = root / ".frontier"
    fdir.mkdir(parents=True, exist_ok=True)
    (fdir / "plans").mkdir(parents=True, exist_ok=True)
    gitignore = fdir / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text(
            "# Local Frontier Architect state ledger, telemetry, and artifacts\n"
            "# Ignored by default so they never pollute git status; use `git add -f` if versioning is desired.\n"
            "*\n",
            encoding="utf-8",
        )
    return fdir


def get_git_sha(target_dir: Path) -> str:
    """Resolve current HEAD commit SHA."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=target_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except Exception:
        return ""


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
    head_sha = get_git_sha(root)
    if not head_sha:
        return False
    dirty = _tree_dirty(root)
    refreshed = refresh_milestone_shas(root, ps, dirty=dirty)
    if refreshed:
        save_json(get_frontier_dir(root) / "plans" / ps["slug"] / "state.json", ps)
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
        save_json(fdir / "plans" / ps["slug"] / "state.json", ps)
    return changed or refreshed


def load_json(path: Path, default: Any = None) -> Any:
    """Safe JSON file reader."""
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, data: Any) -> None:
    """Atomic JSON file writer safe against concurrent temp-file collisions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.stem}.", suffix=".tmp", dir=str(path.parent))
    tmp_p = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
        for attempt in range(6):
            try:
                os.replace(tmp_p, path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.02 * (attempt + 1))
    finally:
        if tmp_p.exists():
            tmp_p.unlink(missing_ok=True)


def resolve_plan_path(root: Path, target: str | None = None) -> Path | None:
    """Resolve plan path from explicit argument, active ledger, or discovery."""
    if target:
        direct = (root / target).resolve()
        if direct.is_file():
            return direct
        if Path(target).is_file():
            return Path(target).resolve()
        for p in discover_plans(root):
            if slugify(p.stem) == slugify(target) or target.lower() in p.name.lower():
                return p
        return None

    from plan_reconcile import pick_default_plan
    return pick_default_plan(root)


def _calc_active_milestone(milestones: list[dict[str, Any]]) -> int:
    """Find the index of the first incomplete milestone."""
    for m in milestones:
        if not m["is_complete"]:
            return m["index"]
    return milestones[-1]["index"] if milestones else 1


def _build_plan_state(
    slug: str, rel_path: str, parsed: dict[str, Any], existing: dict[str, Any], now_iso: str,
) -> dict[str, Any]:
    """Assemble normalized plan state dict preserving parent/child links and commit SHAs."""
    prev_shas = {m.get("index"): m.get("commit_sha", "") for m in existing.get("milestones", [])}
    active_idx = _calc_active_milestone(parsed["milestones"])
    all_done = bool(parsed["milestones"]) and all(m["is_complete"] for m in parsed["milestones"])
    ps: dict[str, Any] = {
        "slug": slug, "title": parsed["title"], "plan_path": rel_path,
        "active_milestone_index": active_idx, "total_milestones": len(parsed["milestones"]),
        "status": "completed" if all_done else "in_progress", "updated_at": now_iso,
        "milestones": [
            {
                "index": m["index"], "title": m["title"], "total_tasks": len(m["tasks"]),
                "completed_tasks": sum(1 for t in m["tasks"] if t["checked"]),
                "status": "completed" if m["is_complete"] else ("active" if m["index"] == active_idx else "pending"),
                "commit_sha": prev_shas.get(m["index"], ""),
                **({"child_plan": m["child_plan"]} if m.get("child_plan") else {}),
            }
            for m in parsed["milestones"]
        ],
    }
    for key in ("parent_plan", "child_plans", "last_advanced_milestone", "followup_cids"):
        if existing.get(key) is not None:
            ps[key] = existing[key]
    return ps


def bootstrap_plan(root: Path, plan_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Initialize or synchronize workspace and plan state ledgers."""
    parsed = parse_plan_markdown(plan_path.read_text(encoding="utf-8"))
    slug = slugify(plan_path.stem)
    fdir = get_frontier_dir(root)
    pdir = fdir / "plans" / slug
    (pdir / "artifacts").mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(timezone.utc).isoformat()
    rel_path = plan_path.relative_to(root).as_posix() if plan_path.is_relative_to(root) else plan_path.as_posix()
    plan_state = _build_plan_state(slug, rel_path, parsed, load_json(pdir / "state.json", {}), now_iso)
    save_json(pdir / "state.json", plan_state)
    if not (pdir / "retrospectives.json").exists():
        save_json(pdir / "retrospectives.json", [])
    ws_state = _sync_workspace_state(fdir, slug, plan_state, get_git_sha(root), now_iso)
    return ws_state, plan_state


def _sync_workspace_state(
    fdir: Path, slug: str, plan_state: dict[str, Any], sha: str, now_iso: str
) -> dict[str, Any]:
    """Sync active plan info into workspace manifest."""
    ws = load_json(fdir / "state.json", {
        "version": "1.0.0",
        "active_plan_slug": slug,
        "active_plan": {},
        "verification_baseline": {"command": "", "last_exit_code": 0, "passed_tests": 0, "failed_tests": 0, "timestamp": ""},
        "retrospectives": [],
        "plan_history": [],
    })
    ws["active_plan_slug"] = slug
    ws["active_plan"] = {
        "title": plan_state["title"],
        "slug": slug,
        "plan_path": plan_state["plan_path"],
        "branch": sha,
        "active_milestone_index": plan_state["active_milestone_index"],
        "total_milestones": plan_state["total_milestones"],
        "status": plan_state["status"],
        "last_checkpoint_at": now_iso,
    }
    history = [p for p in ws.get("plan_history", []) if p.get("slug") != slug]
    history.append({
        "slug": slug,
        "title": plan_state["title"],
        "plan_path": plan_state["plan_path"],
        "status": plan_state["status"],
        "last_updated": now_iso,
    })
    ws["plan_history"] = history
    save_json(fdir / "state.json", ws)
    return ws


def record_milestone_advance(
    fdir: Path, ps: dict[str, Any], target_idx: int, sha: str, now_iso: str, note: str | None = None
) -> dict[str, Any]:
    """Update plan and workspace ledgers after advancing a milestone."""
    for m in ps["milestones"]:
        if m["index"] == target_idx:
            m["title"] = STATUS_TAG_REGEX.sub("", m.get("title", "")).strip()
            m["status"] = "completed"
            m["completed_tasks"] = m["total_tasks"]
            m["commit_sha"] = sha
            m["completed_at"] = now_iso
            if note and str(note).strip():
                m["note"] = str(note).strip()

    incomplete = [m for m in ps["milestones"] if m["status"] != "completed"]
    all_done = len(incomplete) == 0
    if not all_done:
        incomplete[0]["status"] = "active"
        ps["active_milestone_index"] = incomplete[0]["index"]
    else:
        ps["active_milestone_index"] = ps["milestones"][-1]["index"] if ps["milestones"] else ps["total_milestones"]
    ps["last_advanced_milestone"] = target_idx
    ps["status"] = "completed" if all_done else "in_progress"
    ps["updated_at"] = now_iso

    save_json(fdir / "plans" / ps["slug"] / "state.json", ps)
    ws = load_json(fdir / "state.json", {})
    if "active_plan" in ws:
        ws["active_plan"]["active_milestone_index"] = ps["active_milestone_index"]
        ws["active_plan"]["status"] = ps["status"]
        ws["active_plan"]["last_checkpoint_at"] = now_iso
        for p in ws.get("plan_history", []):
            if p.get("slug") == ps["slug"]:
                p["status"] = ps["status"]
                p["last_updated"] = now_iso
        save_json(fdir / "state.json", ws)
    sync_parent_child_status(fdir, ps)
    return ps


def link_child_plan(
    root: Path, child_ps: dict[str, Any], parent_target: str, milestone_idx: int | None = None
) -> dict[str, Any] | None:
    """Bind a child implementation plan to a parent master plan milestone/step."""
    parent_p = resolve_plan_path(root, parent_target)
    if not parent_p or parent_p.resolve() == (root / child_ps["plan_path"]).resolve():
        return None
    fdir = get_frontier_dir(root)
    parent_slug = slugify(parent_p.stem)
    parent_ps = load_json(fdir / "plans" / parent_slug / "state.json")
    if not parent_ps:
        _, parent_ps = bootstrap_plan(root, parent_p)
    target_m = milestone_idx if milestone_idx is not None else parent_ps.get("active_milestone_index", 1)

    child_ps["parent_plan"] = {
        "slug": parent_slug,
        "title": parent_ps.get("title", parent_slug),
        "plan_path": parent_ps["plan_path"],
        "milestone": target_m,
    }
    save_json(fdir / "plans" / child_ps["slug"] / "state.json", child_ps)

    parent_ps.setdefault("child_plans", {})[str(target_m)] = {
        "slug": child_ps["slug"],
        "title": child_ps["title"],
        "plan_path": child_ps["plan_path"],
        "status": child_ps["status"],
        "active_milestone_index": child_ps["active_milestone_index"],
        "total_milestones": child_ps["total_milestones"],
    }
    save_json(fdir / "plans" / parent_slug / "state.json", parent_ps)
    # Re-sync workspace active plan back to child plan
    _sync_workspace_state(fdir, child_ps["slug"], child_ps, get_git_sha(root), child_ps["updated_at"])
    return parent_ps


def sync_parent_child_status(fdir: Path, child_ps: dict[str, Any]) -> dict[str, Any] | None:
    """Propagate child plan progress/completion back into its parent master plan state."""
    parent_ref = child_ps.get("parent_plan")
    if not isinstance(parent_ref, dict) or not parent_ref.get("slug"):
        return None
    parent_path = fdir / "plans" / parent_ref["slug"] / "state.json"
    parent_ps = load_json(parent_path)
    if not parent_ps:
        return None
    m_key = str(parent_ref.get("milestone", 1))
    parent_ps.setdefault("child_plans", {})[m_key] = {
        "slug": child_ps["slug"],
        "title": child_ps["title"],
        "plan_path": child_ps["plan_path"],
        "status": child_ps["status"],
        "active_milestone_index": child_ps["active_milestone_index"],
        "total_milestones": child_ps["total_milestones"],
    }
    save_json(parent_path, parent_ps)
    return parent_ps

