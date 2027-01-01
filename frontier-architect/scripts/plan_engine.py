#!/usr/bin/env python3
"""Cross-platform plan execution and continuation engine for Frontier Architect.

Command-line orchestrator that coordinates plan discovery, milestone advancement,
cognitive harness context emission, verification baselines, and retrospectives.
"""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import argparse
import json
import re
import subprocess
import sys

# Ensure UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    try:
        getattr(sys.stdout, "reconfigure")(encoding="utf-8", errors="replace")
        getattr(sys.stderr, "reconfigure")(encoding="utf-8", errors="replace")
    except Exception:
        pass

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from plan_approval import approval_refusal
from plan_backlog import add_backlog_args, init_backlog, print_shortened
from plan_checks import print_red_branch, print_tier_notes, run_checks
from plan_cli_helpers import (
    PlanEngineParser, add_retrospective_parser, assess_plan_scope, cid_arg,
    export_after_command, print_advance_summary, print_child_init_gate, print_master_gate, print_milestone_body, resolve_commit_hint,
)
from plan_cli_output import baseline_line
from plan_commit_hint import advance_commit_context
from plan_commit_resolve import reused_sha
from plan_gap_close import print_matching_gaps
from plan_lint import lint_gate
from plan_digest import build_workspace_digest, cmd_digest, register_digest_parser, write_learning_scaffold, write_workspace_scaffold
from plan_milestone_verify import failed_verify_refusal, print_ready_commands, resolve_command
from plan_observations import find_unresolved_observations
from plan_parser import discover_plans, parse_plan_markdown, patch_milestone_checkboxes, slugify
from plan_reconcile import _find_duplicate_milestones, cmd_reconcile, register_reconcile_parser
from plan_doctor import cmd_plan_doctor, register_plan_doctor_parser
from plan_cli_retro import register_compile_pending_parser
from plan_pending_compiler import cmd_compile_pending
from plan_status import cmd_plan_status, register_plan_status_parser
from retro_history import cmd_retro_history, register_retro_history_parser
from spike_engine import cmd_spike, register_spike_parser
from plan_engine_sync import _auto_sync_parent, _get_working_tree_code_changes  # noqa: F401
from plan_drift import milestone_warnings, portfolio_hint
from plan_state import (
    bootstrap_plan, get_frontier_dir, get_git_sha, get_repo_root,
    link_child_plan, load_json, reconcile_pending_commits, record_milestone_advance, resolve_plan_path,
)
from plan_telemetry import (
    _extract_leading_env,  # noqa: F401
    _normalize_verify_cmd,  # noqa: F401
    _parse_test_counts,  # noqa: F401
    _parse_tri,  # noqa: F401
    _resolve_venv_python,  # noqa: F401
    cmd_lookup,
    cmd_retrospective,
    cmd_verify,
    get_prior_learn_candidates,
    get_prior_tool_gaps,
)


def cmd_discover(root: Path, _args: argparse.Namespace) -> int:
    """List all detected plans in the workspace."""
    plans = discover_plans(root)
    if not plans:
        print("[plan_engine] No architectural plans found in workspace.")
        return 0
    print(f"[plan_engine] Discovered {len(plans)} architectural plan(s):")
    for idx, p in enumerate(plans, 1):
        rel = p.relative_to(root).as_posix() if p.is_relative_to(root) else p.as_posix()
        print(f"  {idx}. {rel} (slug: {slugify(p.stem)})")
    return 0


def _check_plan_portability(text: str) -> str | None:
    """Warn if a plan embeds machine-local paths or file:/// URIs."""
    if re.search(r"(file:///[A-Za-z0-9_%/]|[A-Za-z]:[/\\]Users[/\\]|\.venv[/\\]Scripts)", text):
        return "[plan_engine] PORTABILITY WARNING: Machine-local paths/URIs detected; prefer POSIX repo-relative paths and portable commands."
    return None


def cmd_init(root: Path, args: argparse.Namespace) -> int:
    """Explicitly bind or auto-initialize a plan ledger."""
    target = resolve_plan_path(root, args.plan)
    if not target:
        print(f"[plan_engine] Error: Plan '{args.plan or ''}' could not be resolved.")
        return 1
    original = target.read_bytes()
    if not init_backlog(args, target, root):
        return 1
    if not lint_gate(target):
        target.write_bytes(original)  # undo a --backlog wrap: a refused plan changes nothing
        return 1
    _ws, ps = bootstrap_plan(root, target)
    parent_arg = getattr(args, "parent", None)
    if parent_arg and not link_child_plan(root, ps, parent_arg, getattr(args, "milestone", None)):
        print(f"[plan_engine] Warning: Parent plan '{parent_arg}' could not be linked.")
    print(f"[plan_engine] Initialized plan: {ps['title']}")
    print(f"  Slug: {ps['slug']} | Active Milestone: {ps['active_milestone_index']}/{ps['total_milestones']}")
    print(f"  Status: {ps['status']} | Path: {ps['plan_path']}")
    print_child_init_gate(ps)
    print_shortened(args)
    raw_text = target.read_text(encoding="utf-8")
    parsed = parse_plan_markdown(raw_text)
    if scope_msg := assess_plan_scope(parsed, ps, parent_arg, getattr(args, "backlog", False)):
        print(scope_msg)
    if dupes := _find_duplicate_milestones(raw_text):
        print(f"[plan_engine] DUPLICATE MILESTONE WARNING: Milestone(s) {dupes} declared multiple times in {ps['plan_path']}.")
    if port_msg := _check_plan_portability(raw_text):
        print(port_msg)
    from plan_missing import init_commit_hint
    print(init_commit_hint(ps, root))
    return 0


def cmd_status(root: Path, args: argparse.Namespace) -> int:
    """Emit formatted status report or machine-readable JSON."""
    plan_p = resolve_plan_path(root, args.plan)
    if not plan_p:
        from plan_missing import missing_plan_message
        print(missing_plan_message(root, args.plan) or "[plan_engine] No active or discovered plan. Run 'plan_engine.py init <path>' first.")
        return 1
    ws, ps = bootstrap_plan(root, plan_p)
    reconcile_pending_commits(root, ps)
    if args.json:
        print(json.dumps({"workspace": ws, "plan": ps}, indent=2))
        return 0

    done_m = sum(1 for m in ps["milestones"] if m["status"] == "completed")
    pct = int((done_m / ps["total_milestones"] * 100)) if ps["total_milestones"] else 0
    bar = "█" * (pct // 10) + "░" * (10 - (pct // 10))

    print("=== Frontier Architect Plan Status ===")
    print(f"Plan: {ps['title']} ({ps['plan_path']})")
    print(f"Slug: {ps['slug']} | Status: {ps['status'].upper()}")
    if ps.get("parent_plan"):
        p = ps["parent_plan"]
        print(f"Parent Master: {p['slug']} (Step/Milestone {p['milestone']})")
    print(f"Progress: [{bar}] {pct}% (Milestone {ps['active_milestone_index']} of {ps['total_milestones']})")
    vb = ws.get("verification_baseline", {})
    if vb.get("command"):
        print(baseline_line(vb))
    print("\nMilestones:")
    children = ps.get("child_plans", {})
    for m in ps["milestones"]:
        mark = "✓" if m["status"] == "completed" else ("▶" if m["status"] == "active" else " ")
        sha_str = f" [{m['commit_sha']}]" if m.get("commit_sha") else ""
        print(f"  [{mark}] Milestone {m['index']}: {m['title']} ({m['completed_tasks']}/{m['total_tasks']} tasks){sha_str}")
        c_info = children.get(str(m["index"]))
        if c_info:
            print(f"      ↳ Child Plan: {c_info['slug']} [{c_info['status']} | M{c_info['active_milestone_index']}/{c_info['total_milestones']}] ({c_info['plan_path']})")
        elif m.get("child_plan"):
            print(f"      ↳ Child Plan (declared): {m['child_plan']}")
    if args.plan is None and (hint := portfolio_hint(root)):
        print(hint)
    return 0


def cmd_next(root: Path, args: argparse.Namespace) -> int:
    """Emit zero-token instructions and verifiers for active vertical slice."""
    plan_p = resolve_plan_path(root, args.plan)
    if not plan_p:
        print("[plan_engine] No plan resolved. Run 'init' first.")
        return 1
    _ws, ps = bootstrap_plan(root, plan_p)
    content = plan_p.read_text(encoding="utf-8")
    parsed, active_idx = parse_plan_markdown(content), ps["active_milestone_index"]
    target_m = next((m for m in parsed["milestones"] if m["index"] == active_idx), None)
    prior_learns, prior_gaps = get_prior_learn_candidates(root, ps["slug"]), get_prior_tool_gaps(root, ps["slug"])
    all_done = ps["status"] == "completed" or (bool(parsed["milestones"]) and all(m["is_complete"] for m in parsed["milestones"]))
    if all_done or not target_m:
        if args.json:
            payload = {"status": "completed", "title": ps["title"], "milestone": None, "verifiers": parsed["verification_commands"], "prior_learn_candidates": prior_learns, "prior_tool_gaps": prior_gaps, **({"parent_plan": ps["parent_plan"]} if ps.get("parent_plan") else {})}
            print(json.dumps(payload, indent=2))
        else:
            print(f"[plan_engine] All milestones in '{ps['title']}' are completed! Run final sign-off.")
            if p := ps.get("parent_plan"):
                from plan_handoff import parent_handoff; print("\n".join(parent_handoff(root, p)))  # noqa: E702
        return 0
    parsed["verification_commands"] = [c for c in [resolve_command(root, ps["slug"], content, active_idx)] if c]
    if args.json:
        print(json.dumps({"milestone": target_m, "verifiers": parsed["verification_commands"], "prior_learn_candidates": prior_learns, "prior_tool_gaps": prior_gaps}, indent=2))
        return 0
    print(f"=== Active Milestone: {target_m['index']} - {target_m['title']} ===")
    if p := ps.get("parent_plan"):
        print(f"Parent Master: {p['slug']} (Step/Milestone {p['milestone']}) -> {p['plan_path']}")
    c_info = ps.get("child_plans", {}).get(str(active_idx))
    if c_info:
        msg = f"[completed] -> MASTER STEP SYNC GATE: Run 'plan_engine.py advance {ps['slug']} --milestone {active_idx}' to advance Master Milestone." if c_info.get("status") == "completed" else f"[{c_info['status']}] -> Run 'plan_engine.py next {c_info['slug']}'"
        print(f"Linked Child Plan: {c_info['slug']} {msg}")
    else:
        print_master_gate(ps, active_idx, target_m.get("child_plan"), tasks=target_m.get("tasks"))
    print_milestone_body(target_m, parsed, prior_learns, prior_gaps)
    print_ready_commands(root, ps["slug"], active_idx)
    if warns := milestone_warnings(root, parsed, active_idx):
        print("\n" + "\n".join(warns))
    print_red_branch(root)
    return 0


def _advance_sha(root: Path, args: argparse.Namespace, ps: dict, target_idx: int) -> tuple[str, list[str], bool] | None:
    """SHA to record (explicit, ``pending:<base>`` on a dirty tree, else HEAD).

    None when a clean tree would record HEAD again although HEAD is the previous milestone's commit.
    An explicit ``--commit`` is a deliberate choice (a verification-only milestone) and is never refused.
    """
    code_changes, is_git = _get_working_tree_code_changes(root)
    base_sha = get_git_sha(root)
    if args.commit:
        return args.commit, code_changes, is_git
    sha = (f"pending:{base_sha}" if base_sha else "pending") if is_git and code_changes else base_sha
    if (prev := reused_sha(ps, target_idx, sha)) is not None:
        print(f"[plan_engine] Refused: milestone {target_idx} has no commit of its own; HEAD {sha} is already recorded for milestone {prev}. "
              f"Commit this milestone's work first. For a verification-only milestone pass --commit {sha} to record it anyway.")
        return None
    return sha, code_changes, is_git


def cmd_advance(root: Path, args: argparse.Namespace) -> int:
    """In-place patch markdown checklist, record commit SHA, and advance milestone."""
    plan_p = resolve_plan_path(root, args.plan)
    if not plan_p:
        print("[plan_engine] Error: No plan resolved.")
        return 1
    _ws, ps = bootstrap_plan(root, plan_p)
    target_idx = args.milestone if args.milestone is not None else ps["active_milestone_index"]

    if refusal := approval_refusal(plan_p, target_idx) or failed_verify_refusal(root, ps["slug"], target_idx):
        print(refusal)
        return 1

    checks = run_checks(root)  # before any state changes: the record checks compare the plan with its exported ledger
    original = plan_p.read_bytes()
    patched = patch_milestone_checkboxes(plan_p, target_idx)
    if not (picked := _advance_sha(root, args, ps, target_idx)):
        plan_p.write_bytes(original)
        return 1
    sha, code_changes, is_git = picked
    now_iso = datetime.now(timezone.utc).isoformat()
    fdir = get_frontier_dir(root)
    ps = record_milestone_advance(fdir, ps, target_idx, sha, now_iso, note=getattr(args, "note", None))
    from plan_sessions import record_session; record_session(root, ps["slug"], target_idx, "advance")  # noqa: E702
    commit_hint, has_code_diff = resolve_commit_hint(ps, target_idx, code_changes, is_git, args.commit, title=getattr(args, "title", None))

    from plan_telemetry import rollup_child_retrospective
    rollup_child_retrospective(root, ps, target_idx)

    retros = load_json(fdir / "plans" / ps["slug"] / "retrospectives.json", [])
    logged = {r.get("milestone_index") for r in retros if isinstance(r, dict)}
    missing_prior_retro = [i for i in range(1, target_idx) if i not in logged] or None
    if ps.get("status") == "completed" and target_idx not in logged and not ps.get("child_plans"):
        print(f"[plan_engine] Reminder: run `plan_engine.py retrospective {ps['slug']} --milestone {target_idx}{cid_arg()} --tri ...` before final handoff.")

    scaffold_rel = write_learning_scaffold(root, ps["slug"], backfill=False) if (ps["status"] == "completed" or ps.get("child_plans")) else None
    parent_synced = _auto_sync_parent(root, ps, sha, now_iso, getattr(args, "no_sync_parent", False))
    if ps["status"] == "completed":
        write_workspace_scaffold(root, build_workspace_digest(root, backfill=False))
    print_tier_notes(root, checks, ps["status"] == "completed", code_changes, ps["slug"], target_idx)
    print_matching_gaps(root, code_changes, sha)
    commit_ctx = advance_commit_context(root, ps["slug"], target_idx, getattr(args, "note", None), warn=True)
    print_advance_summary(ps, target_idx, sha, commit_hint, has_code_diff, patched, missing_prior_retro, scaffold_rel=scaffold_rel, parent_synced=parent_synced, commit_ctx=commit_ctx, obs_gate=find_unresolved_observations(root, plan_p, target_idx, ps["status"] == "completed", note=getattr(args, "note", None)))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI argument parser with subcommands."""
    parser = PlanEngineParser(description="Frontier Architect Plan & Continuation Engine")
    parser.add_argument("--root", "--path", dest="root", type=Path, default=None, help="Optional workspace root override")
    sub = parser.add_subparsers(dest="subcommand", help="Engine subcommands")

    root_parent = argparse.ArgumentParser(add_help=False)
    root_parent.add_argument("--root", "--path", dest="root", type=Path, default=argparse.SUPPRESS, help="Optional workspace root override")
    sub.add_parser("discover", parents=[root_parent], help="Discover architectural plans in workspace")
    p_init = sub.add_parser("init", parents=[root_parent], help="Initialize or bind active plan")
    p_init.add_argument("plan", nargs="?", help="Path or slug of plan")
    p_init.add_argument("--parent", default=None, help="Optional parent master plan path or slug")
    p_init.add_argument("--milestone", type=int, default=None, help="Parent milestone/step index for child plan")
    add_backlog_args(p_init)
    plan_parent = argparse.ArgumentParser(add_help=False, parents=[root_parent])
    plan_parent.add_argument("plan", nargs="?", help="Optional plan target")
    plan_parent.add_argument("--slug", "--plan", dest="slug", default=None, help="Alias for positional plan target")
    p_status = sub.add_parser("status", parents=[plan_parent], help="Show active plan status")
    p_status.add_argument("--json", action="store_true", help="Output compact JSON")
    p_next = sub.add_parser("next", parents=[plan_parent], help="Output next active milestone tasks")
    p_next.add_argument("--json", action="store_true", help="Output JSON")
    p_cont = sub.add_parser("continue", parents=[plan_parent], help="Resume execution of active milestone")
    p_cont.add_argument("--json", action="store_true", help="Output JSON")
    p_adv = sub.add_parser("advance", parents=[plan_parent], help="Check off tasks and advance milestone")
    p_adv.add_argument("--milestone", type=int, help="Milestone number to complete")
    p_adv.add_argument("--commit", help="Commit SHA to record")
    p_adv.add_argument("--note", "--notes", "--summary", "--evidence", dest="note", default=None, help="Optional milestone completion summary note")
    p_adv.add_argument("--title", default=None, help="Override commit subject description (keeps [M<i>/<n>] and Plan-Milestone)")
    p_adv.add_argument("--no-sync-parent", action="store_true", help="Skip auto-advancing parent master milestone when child plan completes")
    add_retrospective_parser(sub, plan_parent)
    p_look = sub.add_parser("lookup", parents=[root_parent], help="Search past plans and decisions")
    p_look.add_argument("query", help="Search term, slug, or commit SHA")
    p_ver = sub.add_parser("verify", parents=[plan_parent], help="Run plan verification baseline")
    p_ver.add_argument("--command", "--cmd", "--test-cmd", "--verify-cmd", dest="command", help="Explicit verifier command")
    p_ver.add_argument("--milestone", type=int, default=None, help="Milestone to verify (default: the active one)")
    p_ver.add_argument("--timeout", type=float, default=None, help="Max seconds before aborting hung verifier (default: PLAN_VERIFY_TIMEOUT, else 3 times the last passing run, at least 600; 0 disables)")
    register_digest_parser(sub, plan_parent)
    for register in (register_reconcile_parser, register_plan_status_parser, register_plan_doctor_parser, register_retro_history_parser, register_spike_parser, register_compile_pending_parser):
        register(sub, root_parent)
    return parser


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    """Main CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "plan", None) is None and getattr(args, "slug", None):
        args.plan = args.slug
    arg_root = getattr(args, "root", None)
    repo_root = root or (arg_root.resolve() if arg_root is not None else get_repo_root())
    cmd = args.subcommand or "status"
    if cmd not in ("discover", "lookup", "verify"):
        try:
            from plan_shared_results import restore_shared
            restore_shared(repo_root)
        except Exception as exc:  # restore is best effort; the command must still work
            print(f"[plan_shared_results] WARNING: restore skipped: {exc}", file=sys.stderr)

    handlers = {
        "discover": cmd_discover, "init": cmd_init, "status": cmd_status, "next": cmd_next, "continue": cmd_next, "advance": cmd_advance,
        "retrospective": cmd_retrospective, "lookup": cmd_lookup, "verify": cmd_verify,
        "digest": cmd_digest, "reconcile": cmd_reconcile, "plan-status": cmd_plan_status, "plan-doctor": cmd_plan_doctor, "retro-history": cmd_retro_history, "spike": cmd_spike, "compile-pending": cmd_compile_pending,
    }
    handler = handlers.get(cmd)
    if not handler:
        parser.print_help()
        return 1
    rc = handler(repo_root, args)
    if rc == 0:
        export_after_command(repo_root, args)
    return rc


if __name__ == "__main__":
    sys.exit(main())
