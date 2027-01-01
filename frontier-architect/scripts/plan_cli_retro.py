#!/usr/bin/env python3
"""Retrospective parser/summary helpers extracted from plan_cli_helpers (budget split)."""

from typing import Any
import argparse
import re


def _parse_hypotheses_arg(val: str) -> int:
    """Accept either an integer count or a descriptive hypothesis summary string."""
    s = str(val).strip()
    if s.isdigit():
        return max(1, int(s))
    clauses = [c.strip() for c in re.split(r"[;\n]+|\bH\d+\s*:", s) if c.strip()]
    return max(1, len(clauses))


class _HypothesesAction(argparse.Action):
    """Store the count in ``hypotheses`` and keep descriptive text in ``hypotheses_text``."""

    def __call__(self, parser: Any, namespace: argparse.Namespace, values: Any, option_string: str | None = None) -> None:
        text = str(values).strip()
        namespace.hypotheses = _parse_hypotheses_arg(text)
        namespace.hypotheses_text = None if text.isdigit() else text


def add_retrospective_parser(sub: Any, plan_parent: argparse.ArgumentParser) -> None:
    """Register the ``retrospective`` subcommand on plan_engine's subparsers."""
    p_retro = sub.add_parser("retrospective", parents=[plan_parent], help="Log retrospective telemetry")
    p_retro.add_argument("--milestone", type=int, help="Milestone index")
    p_retro.add_argument("--grade", default="A", help="Token Efficiency Grade (A-F)")
    p_retro.add_argument("--tri", action="append", default=None, help="Tool Reliability Index score (1-5 or tool=score; repeatable)")
    p_retro.add_argument("--hypotheses", action=_HypothesesAction, default=1, help="Hypotheses tested (int or summary string; the text is kept)")
    p_retro.add_argument("--retries", type=int, default=None, help="Failed verification/test retries during milestone")
    p_retro.add_argument("--steps", type=int, default=None, help="Total conversation/turn steps taken for milestone")
    p_retro.add_argument("--cid", default=None, help="Conversation ID to auto-populate --steps and --retries from transcript")
    p_retro.add_argument("--brain-dir", default=None, help="Optional brain dir override for --cid")
    p_retro.add_argument("--escalate", help="Root cause escalated to /app-debugger")
    p_retro.add_argument("--learn", "--learn-project", "--lesson", "--lessons", dest="learn", help="Project-level candidate proposal for /learn (AGENTS.md)")
    p_retro.add_argument("--skill-learn", help="Skill/script candidate improvement for /learn (SKILL.md or scripts/)")
    p_retro.add_argument("--tool-gap", help="Tooling or script defect encountered during execution")
    p_retro.add_argument("--close-gap", default=None, metavar="TEXT", help="Close the recorded tool gap that contains TEXT, in every plan; needs --commit")
    p_retro.add_argument("--commit", default=None, metavar="SHA", help="With --close-gap: the commit that fixed it")
    p_retro.add_argument("--proposal", action="append", default=None, help="Unadopted agent proposal surfaced during milestone (repeatable)")
    p_retro.add_argument("--went-well", "--worked", "--did-well", dest="went_well", default=None, help="Positive execution or architectural pattern that worked well")
    p_retro.add_argument("--went-wrong", default=None, help="What went wrong, or an explicit 'none'")
    p_retro.add_argument("--better", default=None, help="The improved approach for --went-wrong, or 'none'")
    p_retro.add_argument("--notes", "--summary", "--decisions", "--evidence", dest="notes", default=None, help="Neutral notes; never counted as something that went well")
    p_retro.add_argument("--refuted-by", default=None, help="Amend the logged retrospective of --milestone: the later live check that disproved it")


def print_retrospective_summary(entry: dict[str, Any], slug: str, scaffold_rel: str | None) -> None:
    """Print retrospective confirmation and copy-pasteable turn-end learning block."""
    print(f"[plan_engine] Logged retrospective for Milestone {entry['milestone_index']}:")
    print(f"  Token Grade: {entry['token_efficiency_grade']} | TRI: {entry['tool_reliability_scores']}")
    pairs = (
        ("/learn candidate (project)", "learn_candidates"),
        ("/learn candidate (skill)", "skill_learn_candidates"),
        ("Tool gap", "tool_gaps"),
        ("Proposals", "proposals"),
        ("Went well", "went_well"),
        ("Went wrong", "went_wrong"),
    )
    for label, key in pairs:
        if entry.get(key):
            print(f"  {label}: {entry[key][0]}")
    if entry.get("notes"):
        print(f"  Notes: {entry['notes']}")
    if scaffold_rel:
        print(f"  Learning scaffold: {scaffold_rel}")
    print("\n--- Turn-End Echo (Copy-Paste Into Final Response) ---")
    print("### Continuous Learning & Introspective Options")
    if entry.get("went_well"):
        print(f"- **What went well**: {entry['went_well'][0]}")
    if entry.get("went_wrong"):
        print(f"- **What went wrong, and a better approach**: {entry['went_wrong'][0]}")
    for label, key in (("project", "learn_candidates"), ("skill", "skill_learn_candidates")):
        if entry.get(key):
            print(f"- **`/learn` candidate ({label})**: {entry[key][0]}")
    for prop in (entry.get("proposals") or [])[:3]:
        print(f"- **Unadopted proposal**: {prop}")
    target = scaffold_rel or f".frontier/plans/{slug}/LEARNING_SCAFFOLD.md"
    print(f"- **Introspective Options**: Review `{target}`, run `/learn`, or run `diagnose.py transcript-audit --latest 1`.")
    from plan_cli_output import commit_hint_cli
    cli = commit_hint_cli()
    print(f"- **Commit Reminder (MANDATORY if files changed)**: Show the `Suggested Commit` message unchanged with its `files:` line and refreshed `commit: {cli} --commit <id>` line verbatim, ask, and run `{cli} --commit <id>` only on yes; never run `git commit` yourself.")


def register_compile_pending_parser(sub: Any, root_parent: argparse.ArgumentParser) -> None:
    """Register the ``compile-pending`` subcommand delegating to ``plan_pending_compiler``."""
    p = sub.add_parser(
        "compile-pending",
        parents=[root_parent],
        help="Compile gitignored local pending state into a portable Git-tracked .TODO/ backlog plan",
    )
    p.add_argument("--write", action="store_true", help="Write the compiled backlog markdown file under .TODO/")
    p.add_argument("--init", action="store_true", help="Initialize and export the written backlog plan ledger (requires --write)")
    p.add_argument("--slug", default=None, help="Output plan slug under .TODO/<slug>.md (default: pending_handoff_<YYYYMMDD>)")
    p.add_argument("--exclude-defect", nargs="+", action="extend", default=[], help="DEFECT-* ID(s) to exclude from active checkboxes")
    p.add_argument("--include-historical", action="store_true", help="Include retro_integrity warnings from completed historical plans")
    p.add_argument("--repos", nargs="+", default=[], help="Summarize unpushed commits and pending items across multiple repos (summary-only)")
    p.add_argument("--json", action="store_true", help="Output structured JSON summary")
