#!/usr/bin/env python3
"""Deterministic transcript auditor: replaces ad-hoc scratch parsers for post-step retrospectives.

Streams ``<brain>/<conversation-id>/.system_generated/logs/transcript.jsonl`` and reports steps,
models, subagent usage (and parent re-reads after dispatch), same-file parallel edits, read
repeats, and real tool failures (non-zero command exits, edit/read errors).
"""

import argparse
import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any, Iterator

from transcript_checks import (
    append_row_notes, classify_result, compute_grade_cap,
    extract_user_correction, extract_user_said, failure_snippet, has_commit_hint_id, has_commit_hint_marker,
    is_cli_usage_error, is_debug_retro_cmd, is_debug_slash_prompt, is_user_cancel_text, is_user_rejected,
)
from transcript_proposals import append_proposal_notes, extract_proposals_from_text, tag_proposals

from transcript_io import (  # noqa: F401
    _LOG_REL, _MODEL_RE, _SENDER_RE, _SUB_CID_RE, _TASK_ID_RE, _USER_REQ_RE, _collect_subagent_reads,
    _extract_models, _iter_steps, _loads_or, _matches_any, _norm_path, _tool_args, _unquote, default_brain_dir,
)
from transcript_steps import (  # noqa: F401
    _apply_result_step, _record_calls, _record_special_call, _resolve_step_call, _track_subagent_events,
)


def _new_accumulators() -> dict[str, Any]:
    """Initialize per-conversation counters and tracking collections."""
    return {
        "tools": Counter(), "reads": Counter(), "subagents": [], "first_subagent_step": None,
        "pending_unnamed": [], "pending_cids": {}, "subagent_cids": [], "reads_while_pending": 0,
        "post_dispatch_reads": [], "edited_paths": set(), "parallel_same_file_edits": [],
        "pending_calls": [], "bg_tasks": {}, "seen_first_user": False, "failures": Counter(),
        "audit_catches": 0, "tooling_cli_fails": 0, "failure_samples": [], "user_corrections": [], "workflow_redirects": [], "plan_mode_calls": 0,
        "schedule_while_subagent": 0, "has_commit_hint": False, "has_commit_hint_id": False, "has_learning_block": False, "last_target": "", "last_cmd": "", "last_tool": "", "awaiting_user_answer": False, "models": [],
        "cdp_live_fallbacks": 0, "cdp_live_failures": 0, "changelog_adds": 0, "has_debug_retro": False, "is_debug_session": False, "observed_models": [], "user_rejected": 0, "user_cancelled": False, "proposals": [],
        "user_said": [], "hook_blocks": [],
    }


def audit_conversation(brain_dir: Path, cid: str, root: Path | None = None) -> dict[str, Any]:
    """Audit one conversation; returns ``{"cid", "missing": True}`` when no transcript exists."""
    path = brain_dir / cid / _LOG_REL
    if not path.is_file():
        return {"cid": cid, "missing": True}
    acc = _new_accumulators()
    steps = planner = 0
    for idx, step in enumerate(_iter_steps(path)):
        steps += 1
        content, kind = step.get("content") or "", step.get("type", "")
        if kind == "PLANNER_RESPONSE":
            planner += 1
            if (sm := str(step.get("model") or "").strip()) and sm not in acc["observed_models"]: acc["observed_models"].append(sm)
            if has_commit_hint_marker(content): acc["has_commit_hint"] = True
            if has_commit_hint_id(content): acc["has_commit_hint_id"] = True
            if "Continuous Learning & Introspective Options" in content: acc["has_learning_block"] = True
            if content: acc["proposals"].extend(extract_proposals_from_text(content, idx))
            _record_calls(step, idx, acc)
        elif kind == "USER_INPUT":
            acc["awaiting_user_answer"] = False
            if is_debug_slash_prompt(content): acc["is_debug_session"] = True
            acc["models"].extend(_extract_models(content))
            extract_user_said(content, idx, acc)
            if acc["seen_first_user"] and is_user_cancel_text(content): acc["user_cancelled"] = True
            extract_user_correction(content, idx, acc)
        else:
            _track_subagent_events(kind, content, cid, acc)
            _apply_result_step(content, step.get("status", ""), kind, idx, acc)
    sub_reads = _collect_subagent_reads(brain_dir, acc["subagent_cids"])
    overlap_paths = [p for p in acc["post_dispatch_reads"] if _matches_any(p, sub_reads) and not _matches_any(p, acc["edited_paths"])]
    raw_overlap = len(overlap_paths)
    doc_only = all(any(tok in f"/{ep}" for tok in ("/.todo/", "/.frontier/", "/docs/", "/brain/", "/agents.md", "/.agents/", "/claude.md")) for ep in acc["edited_paths"])
    acc["plan_only_edits"] = bool(acc["edited_paths"]) and all(any(tok in f"/{ep}" for tok in ("/.todo/", "/.frontier/", "/brain/")) for ep in acc["edited_paths"])
    acc["overlap_reads"] = 0 if (doc_only and raw_overlap <= 8) else raw_overlap
    acc["overlap_files"] = dict(Counter(Path(p.replace("\\", "/")).name for p in overlap_paths).most_common(5)) if acc["overlap_reads"] else {}
    acc["proposals"] = tag_proposals(acc["proposals"], root)
    return _summarize(cid, steps, planner, acc)


def _summarize(cid: str, steps: int, planner: int, acc: dict[str, Any]) -> dict[str, Any]:
    """Collapse accumulators into a JSON-friendly report row."""
    repeats = {p: n for p, n in acc["reads"].items() if n > 1 and p}
    dupes = acc["reads_while_pending"] + acc["overlap_reads"]
    total_failures = sum(acc["failures"].values())
    return {
        "cid": cid, "steps": steps, "planner_turns": planner, "models": acc["models"] or acc["observed_models"], "observed_models": acc["observed_models"], "tool_calls": dict(acc["tools"]),
        "failures": dict(acc["failures"]), "total_failures": total_failures, "audit_catches": acc["audit_catches"], "tooling_cli_fails": acc["tooling_cli_fails"],
        "failure_samples": acc["failure_samples"], "user_corrections": acc["user_corrections"],
        "workflow_redirects": acc["workflow_redirects"], "subagents": acc["subagents"],
        "reads_after_subagent": dupes, "reads_while_pending": acc["reads_while_pending"], "subagent_overlap_reads": acc["overlap_reads"],
        **({"subagent_overlap_files": acc["overlap_files"]} if acc.get("overlap_files") else {}),
        "repeated_reads": dict(sorted(repeats.items(), key=lambda kv: -kv[1])[:5]),
        "parallel_same_file_edits": acc["parallel_same_file_edits"], "plan_mode_calls": max(0, acc["plan_mode_calls"] - 3),
        "schedule_while_subagent": acc["schedule_while_subagent"], "has_debug_retro": acc["has_debug_retro"],
        "has_commit_hint": acc["has_commit_hint"], "has_commit_hint_id": acc["has_commit_hint_id"], "has_learning_block": acc["has_learning_block"],
        "cdp_live_fallbacks": acc["cdp_live_fallbacks"], "cdp_live_failures": acc["cdp_live_failures"], "changelog_adds": acc["changelog_adds"],
        "suggested_grade_cap": compute_grade_cap(steps, total_failures),
        **({"user_rejected": acc["user_rejected"]} if acc["user_rejected"] else {}),
        **({"last_tool": acc["last_tool"]} if acc["last_tool"] else {}),
        **({"is_debug_session": True} if acc["is_debug_session"] else {}),
        **({"proposals": acc["proposals"]} if acc.get("proposals") else {}),
        **({"user_said": acc["user_said"]} if acc.get("user_said") else {}),
        **({"hook_blocks": acc["hook_blocks"]} if acc.get("hook_blocks") else {}),
        **({"awaiting_user_answer": True} if acc["awaiting_user_answer"] else {}), **({"plan_only_edits": True} if acc.get("plan_only_edits") else {}),
        **({"user_cancelled": True} if acc["user_cancelled"] else {}),
    }


def _has_min_steps(log_path: Path, min_steps: int) -> bool:
    """Return True when ``log_path`` contains at least ``min_steps`` non-empty lines."""
    with log_path.open("r", encoding="utf-8", errors="replace") as handle:
        return sum(1 for _ in zip(range(min_steps), (ln for ln in handle if ln.strip()))) >= min_steps


def _resolve_cid_token(brain_dir: Path, token: str, dirs: list[Path]) -> str:
    """Resolve an exact or prefix conversation ID token within ``brain_dir``."""
    if (brain_dir / token / _LOG_REL).is_file():
        return token
    low = token.lower()
    return next((d.name for d in dirs if d.name.lower().startswith(low)), token)


def _resolve_cids(brain_dir: Path, cids: list[str] | None, latest: int | None, min_steps: int = 6, workspace: str | None = None) -> list[str]:
    """Pick explicit/prefix ids, or the latest substantive conversations (sandbox-safe)."""
    dirs: list[Path] = []
    try:
        if brain_dir.is_dir():
            dirs = [d for d in brain_dir.iterdir() if (d / _LOG_REL).is_file()]
    except (PermissionError, OSError):
        pass
    if cids:
        tokens = [tok for raw in cids for tok in raw.replace(",", " ").split()]
        return [t if (brain_dir / t / _LOG_REL).is_file() else _resolve_cid_token(brain_dir, t, dirs) for t in tokens]
    if workspace:
        needle = workspace.replace("\\", "/").rstrip("/").lower()
        dirs = [d for d in dirs if needle in (d / _LOG_REL).read_text(encoding="utf-8", errors="replace").replace("\\\\", "/").replace("\\", "/").lower()]
    dirs.sort(key=lambda d: (d / _LOG_REL).stat().st_mtime, reverse=True)
    limit = latest or 1
    substantive: list[str] = []
    short: list[str] = []
    for d in dirs:
        (substantive if _has_min_steps(d / _LOG_REL, min_steps) else short).append(d.name)
        if len(substantive) >= limit:
            break
    return (substantive + short)[:limit]


def format_markdown(rows: list[dict[str, Any]]) -> str:
    """Render a compact markdown table plus waste, failure, repeat, and correction diagnostics."""
    out = ["| cid | steps | fails | subagents | dup reads | grade cap |", "|---|---:|---:|---:|---:|:--:|"]
    notes: list[str] = []
    for r in rows:
        cid8 = r["cid"][:8]
        if r.get("missing"):
            out.append(f"| {cid8} | MISSING | - | - | - | - |")
            continue
        out.append(f"| {cid8} | {r['steps']} | {r['total_failures']} | {len(r['subagents'])} | {r['reads_after_subagent']} | {r['suggested_grade_cap']} |")
        append_row_notes(r, cid8, notes)
        append_proposal_notes(r, cid8, notes)
    return "\n".join(out + ([""] + notes if notes else [""]))


def cmd_transcript_audit(args: argparse.Namespace) -> int:
    """Run the audit (list/plan/export/vendor logic lives in ``transcript_list``); exit 1 if nothing readable."""
    from transcript_list import run_cli  # lazy: it imports this module
    return run_cli(args, Path(args.brain_dir) if args.brain_dir else default_brain_dir())


def register_parser(subparsers: argparse._SubParsersAction) -> None:
    """Register the ``transcript-audit`` subcommand in diagnose.py."""
    p = subparsers.add_parser("transcript-audit", help="Audit conversation transcripts for waste, errors and subagent duplication")
    p.add_argument("cids_pos", nargs="*", metavar="CID", help="Optional positional conversation ids (merged with --cids)")
    p.add_argument("--cids", nargs="+", default=None, help="Conversation ids (full, 8-char prefix, or comma-separated)")
    p.add_argument("--latest", type=int, default=None, help="Audit the N most recently modified substantive conversations")
    p.add_argument("--min-steps", type=int, default=6, help="Minimum steps preferred for --latest (default: 6)")
    p.add_argument("--workspace", default=None, help="Filter --latest conversations to those referencing this workspace path")
    p.add_argument("--brain-dir", default=None, help="Override brain dir (default: AGY_BRAIN_DIR or ~/.gemini/antigravity/brain)")
    p.add_argument("--json", action="store_true", help="Emit JSON instead of markdown")
    from transcript_router import add_vendor_args; add_vendor_args(p)  # noqa: E702 (also adds the discovery flags)
