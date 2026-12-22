#!/usr/bin/env python3
"""Repair drift found by ``plan-status``: dry run by default, ``--fix`` applies with undo records.

Fix categories: ``header-sync`` (plan header and in-progress ledger follow the derived state),
``classify`` (artifact-named plans get ``kind`` in the ledger and are closed), ``stale-ledger``
(ledger without plan file is closed) and ``checkbox`` (unchecked boxes of completed plans are
checked) and ``unreachable-sha`` (milestone SHAs rewritten away by a reset or rebase are re-resolved by
commit subject; the old SHA stays as ``previous_commit_sha``). Every applied run stores original file contents in ``.frontier/doctor_backup/<id>/``.
"""

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any, Callable

from plan_commit_resolve import resolve_sha, unreachable_milestones
from plan_drift import plan_advisories
from plan_status import HEADER_LINE, collect_rows, _load_ledgers

FIXES = ("header-sync", "classify", "stale-ledger", "checkbox", "unreachable-sha")
HEADER_TEXT = {"completed": "COMPLETED", "in_progress": "IN PROGRESS", "not_started": "NOT STARTED"}
UNCHECKED = re.compile(r"^(\s*[-*]\s*)\[ \]", re.MULTILINE)
Action = dict[str, Any]


def _ledger_path(root: Path, slug: str) -> Path:
    return root / ".frontier" / "plans" / slug / "state.json"


def _ledger_edit(root: Path, slug: str, **changes: Any) -> tuple[Path, str]:
    sp = _ledger_path(root, slug)
    ps = json.loads(sp.read_text(encoding="utf-8"))
    ps.update(changes)
    return sp, json.dumps(ps, indent=2)


def _fix_header(root: Path, row: Action) -> list[Action]:
    """Rewrite the head ``Status`` line to the derived state; close an in-progress ledger when derived is completed."""
    acts: list[Action] = []
    state, plan_p = row["state"], root / row["path"]
    if row["kind"] == "artifact" or state not in HEADER_TEXT:
        return acts
    if row["header"] and row["header"] != state and plan_p.is_file():
        lines = plan_p.read_text(encoding="utf-8").split("\n")
        for i, line in enumerate(lines[:12]):
            if HEADER_LINE.match(line):
                prefix = "> " if line.lstrip().startswith(">") else ""
                lines[i] = f"{prefix}**Status:** {HEADER_TEXT[state]}"
                acts.append({"fix": "header-sync", "slug": row["slug"], "target": plan_p, "new": "\n".join(lines), "desc": f"header '{row['header']}' -> '{state}'"})
                break
    if state == "completed" and row["ledger"] == "in_progress":
        sp, new = _ledger_edit(root, row["slug"], status="completed")
        acts.append({"fix": "header-sync", "slug": row["slug"], "target": sp, "new": new, "desc": "ledger in_progress -> completed"})
    return acts


def _fix_classify(root: Path, row: Action) -> list[Action]:
    """Artifact-named plans: stamp ``kind`` and close an in-progress ledger."""
    if row["kind"] != "artifact" or row["ledger"] == "untracked" or not _ledger_path(root, row["slug"]).is_file():
        return []
    ps = _load_ledgers(root).get(row["slug"], {})
    if ps.get("kind") == "artifact" and ps.get("status") != "in_progress":
        return []
    sp, new = _ledger_edit(root, row["slug"], kind="artifact", status="completed" if ps.get("status") == "in_progress" else ps.get("status", "completed"))
    return [{"fix": "classify", "slug": row["slug"], "target": sp, "new": new, "desc": "ledger kind=artifact, closed"}]


def _fix_stale(root: Path, row: Action) -> list[Action]:
    """Ledger without plan file that is still in progress becomes completed."""
    if row["state"] != "stale" or row["ledger"] != "in_progress":
        return []
    sp, new = _ledger_edit(root, row["slug"], status="completed")
    return [{"fix": "stale-ledger", "slug": row["slug"], "target": sp, "new": new, "desc": "stale ledger in_progress -> completed"}]


def _fix_checkbox(root: Path, row: Action) -> list[Action]:
    """Check unchecked boxes in plans that a deliberate signal already declares completed."""
    plan_p = root / row["path"]
    if row["state"] != "completed" or row["kind"] == "artifact" or not plan_p.is_file():
        return []
    text = plan_p.read_text(encoding="utf-8")
    new, n = UNCHECKED.subn(r"\1[x]", text)
    if not n:
        return []
    return [{"fix": "checkbox", "slug": row["slug"], "target": plan_p, "new": new, "desc": f"check {n} unchecked box(es)"}]


def _fix_unreachable(root: Path, row: Action) -> list[Action]:
    """Re-resolve milestone SHAs that left HEAD's history by commit subject; keep the old one as ``previous_commit_sha``.

    A milestone with no subject or trailer match (a squash) keeps its SHA and stays flagged: no guessing.
    """
    sp = _ledger_path(root, row["slug"])
    if not any(d.startswith("unreachable_sha:") for d in row["drift"]) or not sp.is_file():
        return []
    ps = json.loads(sp.read_text(encoding="utf-8"))
    by_idx = {int(m.get("index", 0)): m for m in ps.get("milestones", [])}
    moved: list[str] = []
    for idx, old in unreachable_milestones(root, ps):
        new = resolve_sha(root, str(ps.get("slug") or row["slug"]), idx)
        if new in ("unresolved", old):
            continue
        by_idx[idx]["commit_sha"], by_idx[idx]["previous_commit_sha"] = new, old
        moved.append(f"M{idx} {old} -> {new}")
    if not moved:
        return []
    return [{"fix": "unreachable-sha", "slug": row["slug"], "target": sp, "new": json.dumps(ps, indent=2), "desc": "; ".join(moved)}]


FIXERS: dict[str, Callable[[Path, Action], list[Action]]] = {
    "header-sync": _fix_header, "classify": _fix_classify, "stale-ledger": _fix_stale, "checkbox": _fix_checkbox,
    "unreachable-sha": _fix_unreachable,
}


def plan_actions(root: Path, fixes: tuple[str, ...]) -> list[Action]:
    """Compute proposed actions for one set of fix categories against current disk state."""
    rows = collect_rows(root)
    return [a for fx in fixes for r in rows for a in FIXERS[fx](root, r)]


def _backup_dir(root: Path) -> Path:
    return root / ".frontier" / "doctor_backup"


def apply_actions(root: Path, fixes: tuple[str, ...]) -> tuple[str | None, list[Action]]:
    """Apply fixes category by category (re-deriving between), storing originals for undo."""
    run_id = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() % 1000000:06d}"
    bdir = _backup_dir(root) / run_id
    saved: dict[str, str] = {}
    applied: list[Action] = []
    for fx in fixes:
        for act in plan_actions(root, (fx,)):
            tgt: Path = act["target"]
            rel = tgt.relative_to(root).as_posix()
            if rel not in saved:
                bdir.mkdir(parents=True, exist_ok=True)
                saved[rel] = f"{len(saved)}.bak"
                (bdir / saved[rel]).write_bytes(tgt.read_bytes())
            tgt.write_text(act["new"], encoding="utf-8", newline="\n")
            applied.append(act)
    if not applied:
        return None, []
    (bdir / "manifest.json").write_text(json.dumps({"id": run_id, "files": saved, "applied": [f"{a['fix']}:{a['slug']}" for a in applied]}, indent=2), encoding="utf-8")
    return run_id, applied


def _read_manifest(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def undo_run(root: Path, run_id: str) -> list[str]:
    """Restore files saved by a previous apply run; ``latest`` picks the newest not-yet-undone run."""
    base = _backup_dir(root)
    if run_id == "latest":
        runs = [p for p in sorted(base.glob("*/manifest.json")) if (d := _read_manifest(p)) and not d.get("undone")] if base.is_dir() else []
        mf = runs[-1] if runs else None
    else:
        cand = base / run_id / "manifest.json"
        mf = cand if cand.is_file() else None
    data = _read_manifest(mf) if mf else None
    if not mf or not data or data.get("undone") or not isinstance(data.get("files"), dict):
        return []
    restored = []
    for rel, name in data["files"].items():
        bak = mf.parent / name
        if bak.is_file():
            (root / rel).write_bytes(bak.read_bytes())
            restored.append(rel)
    data["undone"] = True
    mf.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return restored


def _advisories(root: Path) -> list[str]:
    """Warn-only findings (wrong-repo targets, mixed bullets, stale Deferred labels) for unfinished plans."""
    out: list[str] = []
    for r in collect_rows(root):
        plan_p = root / r["path"]
        if r["state"] in ("in_progress", "not_started") and plan_p.is_file():
            out += [f"{r['slug']}: {w.replace('[plan_engine] ', '')}" for w in plan_advisories(root, plan_p)]
    return out


def check_drift(root: Path, fix: str) -> int:
    """The ``ci --checks`` step: exit 1 when ``fix`` would change something, naming each plan and the repair."""
    acts = plan_actions(root, FIXES if fix == "all" else (fix,))
    if not acts:
        print(f"[plan-doctor] no {fix} drift.")
        return 0
    for a in acts:
        print(f"  [{a['fix']}] {a['slug']}: {a['desc']}")
    print(f"[plan-doctor] {len(acts)} {fix} drift(s). Fix: plan_engine.py plan-doctor --fix {fix} (undo: --undo latest)")
    return 1


def check_ledger(root: Path) -> int:
    """The ``ci --checks`` step: exit 1 only when a ledger and its checkboxes contradict each other."""
    found: list[str] = []
    for r in collect_rows(root):
        if r["kind"] == "artifact":
            continue
        if any(d.startswith("ledger_completed_unchecked:") for d in r["drift"]):
            found.append(f"{r['slug']}: ledger completed, {r['total'] - r['done']} box(es) open. Fix: plan-doctor --fix checkbox")
        elif r["ledger"] == "in_progress" and r["total"] and r["done"] == r["total"]:
            found.append(f"{r['slug']}: every box ticked, ledger in_progress. Fix: plan-doctor --fix header-sync")
    for line in found:
        print(f"  [ledger] {line}")
    print(f"[plan-doctor] {len(found)} ledger contradiction(s)." if found else "[plan-doctor] no ledger drift.")
    return 1 if found else 0


def cmd_plan_doctor(root: Path, args: argparse.Namespace) -> int:
    """CLI handler for ``plan_engine.py plan-doctor``."""
    if args.undo:
        restored = undo_run(root, args.undo)
        print(f"[plan-doctor] Restored {len(restored)} file(s): {', '.join(restored)}" if restored else f"[plan-doctor] No undoable run found for '{args.undo}'.")
        return 0 if restored else 1
    if getattr(args, "check", None):
        return check_ledger(root) if args.check == "ledger" else check_drift(root, args.check)
    fixes = FIXES if args.fix in (None, "all") else (args.fix,)
    if args.fix is None:
        acts = plan_actions(root, fixes)
        run_id, applied = None, []
    else:
        run_id, applied = apply_actions(root, fixes)
        acts = applied
    if args.json:
        print(json.dumps({"mode": "apply" if args.fix else "dry-run", "run_id": run_id, "actions": [{k: str(v) for k, v in a.items() if k != "new"} for a in acts], "advisories": _advisories(root)}, indent=2))
        return 0
    print(f"=== plan-doctor ({'apply' if args.fix else 'dry run'}) ===")
    for a in acts:
        print(f"  [{a['fix']}] {a['slug']}: {a['desc']}")
    advisories = _advisories(root)
    if advisories:
        print("\nAdvisories (warn-only, no auto-fix):\n  " + "\n  ".join(advisories))
    print(f"\n{len(acts)} proposed change(s)." if not args.fix else f"\nApplied {len(acts)} change(s)." + (f" Undo: plan-doctor --undo {run_id}" if run_id else ""))
    if acts and not args.fix:
        print("Re-run with `--fix <header-sync|classify|stale-ledger|checkbox|unreachable-sha|all>` to apply.")
    return 0


def register_plan_doctor_parser(sub: Any, root_parent: argparse.ArgumentParser) -> None:
    """Register the ``plan-doctor`` subcommand on plan_engine."""
    p = sub.add_parser("plan-doctor", parents=[root_parent], help="Dry-run report of plan drift; --fix applies with undo records")
    p.add_argument("--fix", nargs="?", const="all", choices=(*FIXES, "all"), default=None, help="Apply this fix category (default 'all' when flag given bare; omit for dry run)")
    p.add_argument("--undo", metavar="RUN_ID", default=None, help="Restore a previous run ('latest' for newest)")
    p.add_argument("--check", nargs="?", const="header-sync", choices=(*FIXES, "all", "ledger"), default=None,
                   help="Dry run that exits 1 when this category drifts (default 'header-sync'; `ci --checks` uses 'ledger')")
    p.add_argument("--json", action="store_true", help="Output JSON")
