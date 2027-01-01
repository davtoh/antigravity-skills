#!/usr/bin/env python3
"""Console rendering and parser helpers extracted from plan_engine (keeps plan_engine within budget)."""

from pathlib import Path
from typing import Any, NoReturn
import argparse
import re
import sys

_TASK_PATH_RE = re.compile(r"(?:\*\*|`)([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+)(?:\*\*|`)")
_WRAPPER_DIRS = frozenset({"src", "apps", "packages", "libs", "skills"})
_NON_SUBSYSTEM_DIRS = frozenset({"tests", "test", "docs", ".todo", ".frontier", ".diagnostics"})
_SUBCOMMAND_REDIRECTS = {"commit-hint": "diagnose.py commit-hint"}


class PlanEngineParser(argparse.ArgumentParser):
    """ArgumentParser that prints concise redirects for misplaced subcommands."""

    def error(self, message: str) -> NoReturn:
        if (m := re.search(r"argument subcommand: invalid choice: '([^']+)'", message)) and (dest := _SUBCOMMAND_REDIRECTS.get(m.group(1))):
            self.exit(2, f"{self.prog}: error: '{m.group(1)}' is not a plan_engine.py subcommand; use {dest}.\n")
        super().error(message)


from plan_commit_hint import build_commit_suggestion, is_message, leak_refusal, verify_refusal, with_trailers
from plan_cli_output import print_commit_block, print_obs_resolve_hints
from plan_observations import ObservationGate, print_observation_gate
from plan_cli_retro import _parse_hypotheses_arg, add_retrospective_parser, print_retrospective_summary  # noqa: F401


def _with_parents(root: Path, slug: str) -> list[str]:
    """The plan and the plans above it: a child's command also changes its parent's rollup."""
    from plan_state import load_json
    chain: list[str] = []
    while slug and slug not in chain:
        chain.append(slug)
        parent = (load_json(root / ".frontier" / "plans" / slug / "state.json", {}) or {}).get("parent_plan")
        slug = str(parent.get("slug") or "") if isinstance(parent, dict) else ""
    return chain


def export_after_command(root: Path, args: argparse.Namespace) -> None:
    """Re-export the portable ledger after commands that write ``.frontier/`` state. Never raises."""
    cmd = getattr(args, "subcommand", None)
    if cmd not in ("init", "advance", "retrospective", "spike", "digest", "retro-history", "plan-doctor", "reconcile"):
        return
    if cmd == "spike" and getattr(args, "spike_action", None) not in ("init", "verdict", "promote"):
        return
    if cmd == "retro-history" and getattr(args, "retro_action", None) not in ("record", "corrective", "close"):
        return
    if cmd == "plan-doctor" and not (getattr(args, "undo", None) or (getattr(args, "fix", None) and not getattr(args, "check", None))):
        return
    if cmd == "reconcile" and not getattr(args, "apply", False):
        return
    try:
        if cmd in ("plan-doctor", "reconcile"):
            from plan_ledger_export import refresh_all
            refresh_all(root)
            return
        from plan_ledger_export import export_plan
        from plan_parser import slugify
        from plan_shared_results import export_global
        from plan_state import resolve_plan_path
        slugs = []
        if cmd in ("init", "advance", "retrospective") or (cmd == "digest" and getattr(args, "plan", None)):
            plan_p = resolve_plan_path(root, getattr(args, "plan", None))
            slugs = _with_parents(root, slugify(plan_p.stem)) if plan_p else []
        for slug in slugs:
            export_plan(root, slug)
        if cmd in ("spike", "digest", "retro-history"):
            export_global(root)
    except Exception as exc:  # export is best effort and must not fail the command
        print(f"[plan_ledger_export] WARNING: export skipped: {exc}", file=sys.stderr)


def resolve_commit_hint(
    ps: dict[str, Any],
    target_idx: int,
    code_changes: list[str],
    is_git: bool,
    commit_arg: str | None,
    title: str | None = None,
) -> tuple[str, bool]:
    """Return (commit_hint, has_code_diff) without misreporting pre-committed milestones."""
    if is_git and not code_changes:
        if commit_arg:
            return f"(Already committed as {commit_arg})", True
        return "(None - Milestone was verification/audit only; no application code changes)", False
    return build_commit_suggestion(ps, target_idx, changed_files=code_changes, title=title), True


def _module_subsystem(path: str) -> str | None:
    """Return the logical top-level module/subsystem for a task file path, ignoring tests/docs/meta dirs."""
    parts = [p for p in path.replace("\\", "/").lstrip("./").split("/") if p]
    if not parts:
        return None
    top = parts[0].lower()
    if top in _NON_SUBSYSTEM_DIRS:
        return None
    if top in _WRAPPER_DIRS and len(parts) >= 3:
        sub = parts[1].lower()
        return None if sub in _NON_SUBSYSTEM_DIRS else sub
    return top


def _milestone_scope_warning(slug: str, milestones: list[dict[str, Any]]) -> str | None:
    oversized: list[str] = []
    for m in milestones:
        mods = {
            sub
            for t in m.get("tasks", [])
            for p in _TASK_PATH_RE.findall(t.get("text", ""))
            if (sub := _module_subsystem(p))
        }
        if len(mods) > 3:
            oversized.append(f"M{m['index']} ({len(mods)} modules: {', '.join(sorted(mods)[:5])})")
    if not oversized:
        return None
    return (
        f"[plan_engine] GRANULARITY WARNING (MILESTONE SIZE): '{slug}' has milestone(s) targeting >3 unrelated top-level modules/subsystems ({', '.join(oversized)}).\n"
        "  Split into cohesive milestones (<=3 modules/subsystems each) to prevent single-session bloat."
    )


def _milestone_overload_warning(slug: str, milestones: list[dict[str, Any]]) -> str | None:
    overloaded = [f"M{m['index']} ({len(m.get('tasks', []))} tasks)" for m in milestones if len(m.get("tasks", [])) > 8]
    task_warn = (
        f"[plan_engine] GRANULARITY WARNING (MILESTONE OVERLOAD): '{slug}' has milestone(s) with >8 tasks ({', '.join(overloaded)}).\n"
        "  Target <=6 tasks per milestone (~40-90 steps) to avoid repeated reads and thrash."
    ) if overloaded else None
    scope_warn = _milestone_scope_warning(slug, milestones)
    return "\n".join(w for w in (task_warn, scope_warn) if w) or None


def assess_plan_scope(parsed: dict[str, Any], ps: dict[str, Any], parent_arg: str | None, backlog: bool = False) -> str | None:
    """Recommend Master Plan hierarchy when a flat roadmap spans >=4 milestones or >=3 subsystems (never for a backlog)."""
    milestones = parsed.get("milestones", [])
    if not milestones:
        return (
            f"[plan_engine] BACKLOG WARNING: '{ps['slug']}' has 0 milestones, so verify/advance cannot mark it done and no "
            "Suggested Commit is emitted.\n  Run 'init <path> --backlog --verify \"<cmd>\"' to make one milestone per '- [ ]' item, "
            "or add '## Milestone 1' tasks and a verifier by hand. Never hand-write [x] status blocks."
        )
    empty_m = [f"M{m['index']}" for m in milestones if not m.get("tasks")]
    zero_warn = f"[plan_engine] ZERO-TASK WARNING: '{ps['slug']}' milestone(s) {', '.join(empty_m)} parsed 0 tasks — check heading levels or task bullets." if empty_m else None
    total_tasks = sum(len(m.get("tasks", [])) for m in milestones)
    unique_files = {p for ms in milestones for t in ms.get("tasks", []) for p in _TASK_PATH_RE.findall(t.get("text", ""))}
    is_master = bool(ps.get("child_plans")) or any(
        k in (ps.get("slug", "") + " " + ps.get("title", "")).lower() for k in ("master", "roadmap")
    )
    if parent_arg or ps.get("parent_plan") or is_master:
        if (parent_arg or ps.get("parent_plan")) and len(milestones) == 1 and (len(unique_files) > 6 or total_tasks >= 10):
            return (
                f"[plan_engine] GRANULARITY WARNING (SINGLE-MILESTONE CHILD): '{ps['slug']}' has 1 milestone "
                f"with {total_tasks} tasks and {len(unique_files)} files (>6 files / >=10 tasks).\n"
                "  Split into 2-3 cohesive milestones (~40-70 steps, <=6-8 files each) before execution."
            )
        return zero_warn or (None if is_master else _milestone_overload_warning(ps["slug"], milestones))
    dirs = {path.split("/", 1)[0] for path in unique_files}
    is_backlog = backlog or "backlog" in ps.get("slug", "")  # its milestones are separate items, not steps of one design
    if not is_backlog and (len(milestones) >= 4 or (len(dirs) >= 3 and total_tasks >= 10)):
        return (
            f"[plan_engine] SCOPE RECOMMENDATION (MASTER PLAN): '{ps['slug']}' has {len(milestones)} milestones, "
            f"{total_tasks} tasks, and {len(dirs)} subsystem prefixes ({', '.join(sorted(dirs)[:4]) or 'multi-area'}).\n"
            f"  Promote to Master Roadmap + Step 1 child plan: plan_engine.py init .TODO/step_1_<slug>.md --parent {ps['slug']} --milestone 1"
        )
    return zero_warn or _milestone_overload_warning(ps["slug"], milestones)


def _suggest_slice_tools(target_m: dict[str, Any]) -> list[str]:
    """Infer high-leverage diagnostic tools from the active milestone's tasks."""
    blob = " ".join(t.get("text", "").lower() for t in target_m.get("tasks", []))
    tools: list[str] = []
    if any(k in blob for k in (".html", ".css", ".js", ".ts", ".jsx", ".tsx", "layout", "modal", "dashboard")) or re.search(r"\b(?:dom|ui)\b", blob):
        tools.append("diagnose.py surface --show-ids --show-routes")
        tools.append("diagnose.py ui --headless --audit-layout")
    if any(k in blob for k in (".py", "router", "service", "refactor", "module", "pool", "pipeline")):
        tools.append("diagnose.py audit --path <modified_files> --max-lines 350 --max-fn-lines 40")
    if any(k in blob for k in ("camera", "directshow", "hardware", "probe", "database", "sqlite", "mqtt")):
        tools.append("diagnose.py probe list")
    if any(k in blob for k in ("defect", "bug", "fix", "scan", "regression")):
        tools.append("diagnose.py scan --path .")
    if any(k in blob for k in ("extract", "split", "helper", ".js", ".py")):
        tools.append('git grep -n "<modified_module_stem>" tests/ (run matching legacy tests before advance)')
    return tools


_SECTION_HEADER_RE = re.compile(r"^\s*\*{0,2}(?:files|verification)\*{0,2}\s*:?\s*$", re.IGNORECASE)


def _is_tactical_master_step(tasks: list[dict[str, Any]] | None) -> bool:
    """Return True when a master step is a concrete, bounded slice (<=4 files, <=6 actionable tasks) or <=3 abstract tasks."""
    if tasks is None:
        return False
    actionable = [t for t in tasks if not _SECTION_HEADER_RE.match(t.get("text", ""))]
    unique_files = {path for t in actionable for path in _TASK_PATH_RE.findall(t.get("text", ""))}
    if unique_files:
        return len(unique_files) <= 4 and len(actionable) <= 6
    return len(actionable) <= 3


def print_master_gate(
    ps: dict[str, Any],
    active_idx: int,
    declared_child: str | None = None,
    tasks: list[dict[str, Any]] | None = None,
) -> None:
    """Emit the MASTER STEP PRE-PLAN GATE (or tactical bypass) when a master step has no child plan."""
    if declared_child:
        print(f"Declared Child Plan: {declared_child}")
    is_master_roadmap = (
        bool(ps.get("child_plans"))
        or any(k in ps.get("slug", "").lower() for k in ("master", "roadmap"))
        or any(k in ps.get("title", "").lower() for k in ("master", "roadmap"))
    )
    if is_master_roadmap:
        print("\n" + "=" * 72)
        print(f"[plan_engine] MASTER STEP PRE-PLAN GATE (Step {active_idx}):")
        print("No child implementation plan is linked to this master step yet.")
        if not declared_child and _is_tactical_master_step(tasks):
            print("Tactical Master Step (<=4 files / <=3 abstract tasks, no child plan declared): You MAY execute this step directly in one turn without creating a child plan unless exploration reveals >=3 subsystems or >=10 sub-tasks.")
        else:
            print("MANDATORY: DO NOT implement this entire master step in one turn.")
            print("Instead, execute Pre-Plan -> Child Plan Synthesis:")
            print("  1. Read AGENTS.md and any referenced architecture blueprint (e.g. docs/architecture/).")
            print("  2. Run 'diagnose.py arch-map --path .' and delegate file/import sweeps to a research subagent.")
            print(f"  3. Draft a vertical-sliced child plan (.TODO/step_{active_idx}_<slug>.md) + RequestFeedback artifact.")
            print(f"  4. Register via: plan_engine.py init .TODO/step_{active_idx}_<slug>.md --parent {ps['slug']} --milestone {active_idx}")
        print("=" * 72)


def print_milestone_body(
    target_m: dict[str, Any],
    parsed: dict[str, Any],
    prior_learns: list[str],
    prior_tool_gaps: list[str] | None = None,
) -> None:
    """Print the active slice's tasks, verifiers, prior /learn & tool-gap guards, and pre-flight gate."""
    print("Tasks to implement in this vertical slice:")
    for t in target_m["tasks"]:
        chk = "[x]" if t["checked"] else "[ ]"
        print(f"  {chk} {t['text']}")

    if parsed["verification_commands"]:
        print("\nVerification Commands (OS-Agnostic):")
        for v in parsed["verification_commands"]:
            print(f"  {v}")

    if prior_learns:
        print("\nPrior Milestone /learn Guards (Do Not Repeat):")
        for lc in prior_learns:
            print(f"  [!] {lc}")

    if prior_tool_gaps:
        print("\nPrior Milestone Tool Gaps / Workarounds (Apply Until Fixed):")
        for tg in prior_tool_gaps:
            print(f"  [~] {tg}")

    if slice_tools := _suggest_slice_tools(target_m):
        print("\nAuto-Selected Slice Tools (Use First):")
        for cmd in slice_tools:
            print(f"  - {cmd}")

    print("\nPre-Flight Critic Gate:")
    print("  1. Public Surface Invariants: Document schemas & API contracts before code edits.")
    print("  2. Defensive Edge Cases: Handle timeouts, missing inputs, and boundary conditions.")
    print("  3. Modularity Line Budgets: Target < 350 lines; hard split ceiling at 500 lines.")


def _print_parent_sync(ps: dict[str, Any], parent_synced: tuple[str, int] | tuple[str, int, bool] | None) -> None:
    """Print master-roadmap sync status when a child plan finishes."""
    if not ps.get("parent_plan"):
        return
    p = ps["parent_plan"]
    if parent_synced:
        parent_done = len(parent_synced) >= 3 and bool(parent_synced[2])
        if parent_done:
            print(f"[plan_engine] Master Sync (Auto): Parent '{parent_synced[0]}' Milestone {parent_synced[1]} completed -> Master Roadmap is 100% COMPLETE! (Learning scaffold refreshed; run `/learn` or start a New Conversation (+)).")
        else:
            print(f"[plan_engine] Master Sync (Auto): Marked parent '{parent_synced[0]}' Master Step {parent_synced[1]} complete -> run '/frontier-architect continue {parent_synced[0]}' to pre-plan the next Step into sub-milestones.")
    else:
        print(f"[plan_engine] Master Sync: Run 'plan_engine.py advance {p['slug']} --milestone {p['milestone']}' then prompt '/frontier-architect continue {p['slug']}'.")


def _print_missing_prior_retros(ps: dict[str, Any], missing_prior_retro: int | list[int] | None) -> None:
    """Print retrospective reminders for any unlogged prior milestones."""
    missing = [missing_prior_retro] if isinstance(missing_prior_retro, int) else list(missing_prior_retro or [])
    if len(missing) == 1:
        idx = missing[0]
        print(f"[plan_engine] RETROSPECTIVE REMINDER: Milestone {idx} has no retrospective logged yet (run `plan_engine.py retrospective {ps['slug']} --milestone {idx} ...`).")
    elif len(missing) > 1:
        joined = ", ".join(str(i) for i in missing)
        print(f"[plan_engine] RETROSPECTIVE REMINDER: Milestone(s) {joined} have no retrospective logged yet (run `plan_engine.py retrospective {ps['slug']} --milestone <N> ...`).")


def cid_arg() -> str:
    """`` --cid <cid>`` for a printed ``retrospective`` command; '' when the tool finds the running session itself."""
    from plan_sessions import current_session
    return "" if current_session()[1] else " --cid <cid>"


def print_advance_summary(
    ps: dict[str, Any], target_idx: int, sha: str | None, commit_hint: str, has_code_diff: bool, patched: int,
    missing_prior_retro: int | list[int] | None = None, scaffold_rel: str | None = None,
    parent_synced: tuple[str, int] | tuple[str, int, bool] | None = None, obs_gate: ObservationGate | None = None,
    commit_ctx: dict[str, Any] | None = None,
) -> None:
    """Print the milestone-advance result, turn gate, and user-selectable introspective commands."""
    plan_ref = ps.get("plan_path") or ps.get("slug", "plan")
    print(f"[plan_engine] Advanced Milestone {target_idx} (checked {patched} tasks in {plan_ref}).")
    if patched == 0 and next((m.get("total_tasks", 0) for m in ps.get("milestones", []) if m.get("index") == target_idx), 0) == 0:
        print(f"[plan_engine] WARNING: Milestone {target_idx} patched 0 checkboxes (0 parsed tasks) — verify markdown headings/tasks.")
    block = with_trailers(commit_hint, ps, target_idx, commit_ctx)
    block = verify_refusal(block, ps, target_idx, commit_ctx) or leak_refusal(block, commit_ctx) or block
    shown = "(printed last: the message, its files and the commit line)" if is_message(block) else block
    print(f"  Commit: {sha or 'N/A'} | Status: {ps['status']}\n  Suggested Commit: {shown}")
    print_observation_gate(obs_gate, ps["slug"], target_idx)
    if obs_gate:
        print_obs_resolve_hints(obs_gate.hint_ids, ps["slug"], target_idx, obs_gate.command)
    _print_missing_prior_retros(ps, missing_prior_retro)
    if ps["status"] == "completed":
        print(f"[plan_engine] MANDATORY BEFORE SIGN-OFF: Log Milestone {target_idx} telemetry via `plan_engine.py retrospective {ps['slug']} --milestone {target_idx}{cid_arg()} --tri \"5,5,5,5\" ...`.")
        print(f"[plan_engine] All milestones COMPLETED! Enforce Final Sign-Off Gate (`diagnose.py scan --path .` + `plan_engine.py digest {ps['slug']} --cids <all_cids> --backfill --write-scaffold`).")
        if scaffold_rel:
            print(f"[plan_engine] Learning Scaffold: {scaffold_rel}")
        _print_parent_sync(ps, parent_synced)
        print(f"[plan_engine] Introspectives (User Choice): Review `{scaffold_rel or 'LEARNING_SCAFFOLD.md'}` -> run `/learn` to persist lessons | optional: `plan_engine.py digest {ps['slug']} --backfill --write-scaffold`")
    else:
        print(f"  Status: in_progress | Next Milestone: {ps['active_milestone_index']}/{ps['total_milestones']}")
        print("=" * 72)
        print(f"[plan_engine] TURN GATE: Milestone {target_idx} COMPLETE!")
        print(f"MANDATORY NEXT STEP: Run `diagnose.py scan --path <modified_paths>` then `plan_engine.py retrospective {ps['slug']} --milestone {target_idx}{cid_arg()} --tri \"5,5,5,5\" ...`, then STOP. DO NOT execute Milestone {ps['active_milestone_index']} in this turn.")
        if has_code_diff:
            print(f"Present milestone verification and Suggested Commit to user, then prompt '/frontier-architect continue {ps['slug']}'.")
        else:
            print("Milestone was verification/audit only (no application code files modified; skip git commit).")
            print(f"Present verification results to user, then prompt '/frontier-architect continue {ps['slug']}'.")
        print("Introspectives (User Choice): `/learn` | `diagnose.py transcript-audit --latest 1`")
        print("=" * 72)
    if has_code_diff:  # last lines of output so the hint is not buried (retro 5sess_pr11 finding 1)
        print_commit_block(block, (commit_ctx or {}).get("root"), ps["slug"])


def print_child_init_gate(ps: dict[str, Any]) -> None:
    """Print parent link and strict 1-milestone turn gate when initializing a child plan."""
    if p := ps.get("parent_plan"):
        print(f"  Parent Master Plan: {p['slug']} (Step/Milestone {p['milestone']})")
        if ps.get("total_milestones", 0) > 1:
            print(f"[plan_engine] 1-MILESTONE TURN GATE: Execute Milestone 1/{ps['total_milestones']} ONLY, then run verify -> advance -> retrospective -> STOP. Never execute M2..{ps['total_milestones']} in this conversation.")
