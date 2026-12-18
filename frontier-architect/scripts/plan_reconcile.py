#!/usr/bin/env python3
"""Plan ledger reconciliation: detect stale states, duplicate milestones, and uncheckboxed tasks."""

import argparse
import json
from pathlib import Path
from typing import Any

from plan_commit_resolve import reachable_commits
from plan_parser import M_REGEX, discover_plans, parse_plan_markdown, slugify
from plan_state import get_frontier_dir, ledger_lock, load_json, save_json


def pick_default_plan(root: Path) -> Path | None:
    """Resolve the default plan path, preferring active non-empty plans over 0/0 legacy plans."""
    fdir = get_frontier_dir(root)
    ws_active = load_json(fdir / "state.json", {}).get("active_plan") or {}
    if rel := ws_active.get("plan_path"):
        p = (root / rel).resolve()
        if p.is_file() and (ws_active.get("total_milestones") or 0) > 0 and ws_active.get("status") != "completed":
            return p

    candidates: list[tuple[str, str, Path]] = []
    for sp in sorted((fdir / "plans").glob("*/state.json")):
        ps = load_json(sp, {})
        if ps.get("status") == "in_progress" and (ps.get("total_milestones") or 0) > 0 and (rel := ps.get("plan_path")):
            p = (root / rel).resolve()
            if p.is_file():
                candidates.append((str(ps.get("updated_at") or ""), "0" if not ps.get("parent_plan") else "1", p))
    if candidates:
        candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return candidates[0][2]

    if rel := ws_active.get("plan_path"):
        p = (root / rel).resolve()
        if p.is_file() and (ws_active.get("total_milestones") or 0) > 0:
            return p

    discovered = discover_plans(root)
    for p in discovered:
        if parse_plan_markdown(p.read_text(encoding="utf-8", errors="replace")).get("milestones"):
            return p
    return discovered[0] if discovered else None


def _find_duplicate_milestones(text: str) -> list[int]:
    """Return milestone indices declared more than once in markdown."""
    seen: set[int] = set()
    dupes: list[int] = []
    for line in text.splitlines():
        if m := M_REGEX.match(line):
            idx = int(m.group(2))
            if idx in seen and idx not in dupes:
                dupes.append(idx)
            seen.add(idx)
    return dupes


def inspect_workspace_plans(root: Path) -> list[dict[str, Any]]:
    """Audit discovered markdown plans and .frontier/plans/*/state.json for drift."""
    fdir = get_frontier_dir(root)
    plans_by_slug: dict[str, Path] = {slugify(p.stem): p for p in discover_plans(root)}
    state_dirs = sorted((fdir / "plans").glob("*/state.json"))
    seen_slugs: set[str] = set()
    rows: list[dict[str, Any]] = []
    reachable = reachable_commits(root) if state_dirs else None
    for sp in state_dirs:
        ps = load_json(sp, {})
        slug = ps.get("slug") or sp.parent.name
        seen_slugs.add(slug)
        plan_p = plans_by_slug.get(slug)
        if not plan_p and (rel := ps.get("plan_path")):
            cand = (root / rel).resolve()
            plan_p = cand if cand.is_file() else None
        rows.append(_analyze_one(root, slug, ps, plan_p, sp, reachable))
    for slug, plan_p in sorted(plans_by_slug.items()):
        if slug not in seen_slugs:
            rows.append(_analyze_one(root, slug, {}, plan_p, None))
    return rows


def _analyze_one(root: Path, slug: str, ps: dict[str, Any], plan_p: Path | None, sp: Path | None, reachable: dict[str, list[str]] | None = None) -> dict[str, Any]:
    """Build one diagnostic row for a plan slug."""
    from plan_status import unreachable_drift
    issues: list[str] = unreachable_drift(root, ps, reachable)
    state_status = ps.get("status", "untracked")
    unchecked_cb = plain_bullets = 0
    if not plan_p or not plan_p.is_file():
        if state_status == "in_progress":
            issues.append("stale_missing_plan")
    else:
        raw = plan_p.read_text(encoding="utf-8", errors="replace")
        if dupes := _find_duplicate_milestones(raw):
            issues.append(f"duplicate_milestones:{','.join(str(d) for d in dupes)}")
        parsed = parse_plan_markdown(raw)
        tasks = [t for m in parsed["milestones"] for t in m["tasks"]]
        unchecked_cb = sum(1 for t in tasks if t.get("has_checkbox") and not t["checked"])
        plain_bullets = sum(1 for t in tasks if not t.get("has_checkbox"))
        if plain_bullets > 0 and unchecked_cb == 0:
            issues.append(f"uncheckboxed_bullets:{plain_bullets}")
        elif state_status == "in_progress" and unchecked_cb == 0:
            issues.append("stale_in_progress_zero_unchecked" if parsed["milestones"] else "legacy_no_milestones")
        if state_status == "in_progress" and unchecked_cb == 0 and parsed["milestones"] and all(
            m["is_complete"] or any(k in (m.get("title") or "").lower() for k in ("(complete)", "(completed)", "(deferred"))
            for m in parsed["milestones"]
        ):
            issues.append("stale_superseded_in_progress")
    rel = plan_p.relative_to(root).as_posix() if plan_p and plan_p.is_relative_to(root) else (ps.get("plan_path") or "-")
    return {"slug": slug, "status": state_status, "path": rel, "unchecked": unchecked_cb, "issues": issues, "state_path": str(sp) if sp else ""}


def apply_reconcile(rows: list[dict[str, Any]]) -> list[str]:
    """Mark stale_in_progress_zero_unchecked / stale_missing_plan / superseded ledgers completed."""
    updated: list[str] = []
    for r in rows:
        if not r["state_path"] or not any(i in r["issues"] for i in ("stale_in_progress_zero_unchecked", "stale_missing_plan", "legacy_no_milestones", "stale_superseded_in_progress")):
            continue
        sp = Path(r["state_path"])
        with ledger_lock(sp):
            ps = load_json(sp, {})
            if ps.get("status") != "in_progress":
                continue
            ps["status"] = "completed"
            save_json(sp, ps)
        updated.append(r["slug"])
    return updated


def cmd_reconcile(root: Path, args: argparse.Namespace) -> int:
    """CLI handler for ``plan_engine.py reconcile``."""
    rows = inspect_workspace_plans(root)
    applied = apply_reconcile(rows) if getattr(args, "apply", False) else []
    flagged = [r for r in rows if r["issues"]]
    if getattr(args, "json", False):
        print(json.dumps({"total": len(rows), "flagged": flagged, "applied": applied}, indent=2))
        return 0
    print(f"[plan_engine] Reconciled {len(rows)} plan(s): {len(flagged)} issue(s) found.")
    for r in flagged:
        print(f"  - {r['slug']} [{r['status']}] ({r['path']}): {', '.join(r['issues'])}")
    if applied:
        print(f"[plan_engine] Marked {len(applied)} stale ledger(s) completed: {', '.join(applied)}")
    elif any("stale_" in i or "legacy_" in i for r in flagged for i in r["issues"]):
        print("  Tip: pass `--apply` to mark stale in_progress ledgers completed.")
    if any(i.startswith("unreachable_sha") for r in flagged for i in r["issues"]):
        print("  Tip: `plan-doctor --fix unreachable-sha` re-resolves rewritten milestone SHAs by commit subject.")
    return 0


def register_reconcile_parser(sub: Any, root_parent: argparse.ArgumentParser) -> None:
    """Register the ``reconcile`` subcommand on plan_engine."""
    p = sub.add_parser("reconcile", parents=[root_parent], help="Detect stale in_progress plans, duplicate milestones, and uncheckboxed bullets")
    p.add_argument("--apply", action="store_true", help="Mark stale in_progress state ledgers completed")
    p.add_argument("--json", action="store_true", help="Output JSON")
