"""Per-step accumulation helpers for transcript_auditor (call recording, result classification)."""

import re
from collections import Counter
from pathlib import Path
from typing import Any

from transcript_checks import (
    classify_result, failure_snippet, is_cli_usage_error, is_debug_retro_cmd, is_hook_block_text, is_user_rejected,
)
from transcript_io import _SENDER_RE, _SUB_CID_RE, _TASK_ID_RE, _norm_path, _tool_args


def _record_special_call(name: str, args: dict[str, Any], idx: int, acc: dict[str, Any]) -> None:
    """Track subagent dispatches, plan-mode transitions, and pending-subagent timers."""
    if name == "invoke_subagent":
        sub_type = args.get("TypeName")
        acc["subagents"].append({"type": sub_type, "model": args.get("Model", "inherit"), "step": idx})
        is_research = sub_type in ("research", "Explore", None)
        acc["pending_unnamed"].append(is_research)
        if is_research:
            acc["first_subagent_step"] = acc["first_subagent_step"] or idx
    elif name == "enter_plan_mode":
        acc["plan_mode_calls"] += 1
    elif name == "exit_plan_mode":
        acc["exit_plan_mode_calls"] = acc.get("exit_plan_mode_calls", 0) + 1
    elif name == "schedule" and (acc["pending_unnamed"] or acc["pending_cids"]):
        acc["schedule_while_subagent"] += 1
    elif name == "ask_question":
        acc["awaiting_user_answer"] = True


def _record_calls(step: dict[str, Any], idx: int, acc: dict[str, Any]) -> None:
    """Accumulate per-call statistics and FIFO pending_calls for one planner step."""
    acc["pending_calls"].clear()
    acc["awaiting_user_answer"] = False
    same_step_edits: Counter[str] = Counter()
    same_step_raw: dict[str, str] = {}
    for call in step.get("tool_calls") or []:
        name, args = call.get("name", ""), _tool_args(call)
        if name: acc["last_tool"] = name
        acc["tools"][name] += 1
        p_str = str(args.get("Path", ""))
        target, cmd_line = (Path(p_str).name if p_str else (name or "tool")), ""
        if name == "read_file":
            acc["reads"][p_str] += 1
            if any(acc["pending_unnamed"]) or any(acc["pending_cids"].values()):
                acc["reads_while_pending"] += 1
            elif acc["first_subagent_step"] is not None and p_str:
                acc["post_dispatch_reads"].append(p_str)
        elif name in ("edit_file", "write_file"):
            if norm := _norm_path(p_str):
                acc["edited_paths"].add(norm)
                same_step_edits[norm] += 1
                same_step_raw.setdefault(norm, p_str)
        elif name == "run_command":
            cmd_line = str(args.get("CommandLine", "")).strip()
            acc["last_cmd"] = cmd_line
            if is_debug_retro_cmd(cmd_line): acc["has_debug_retro"] = True
            target = cmd_line.splitlines()[0][:80] if cmd_line else "run_command"
        else:
            _record_special_call(name, args, idx, acc)
        acc["last_target"] = target
        acc["pending_calls"].append((name, target, cmd_line))
    acc["parallel_same_file_edits"].extend({"step": idx, "path": same_step_raw[n], "calls": c} for n, c in same_step_edits.items() if c > 1)


def _track_subagent_events(kind: str, content: str, cid: str, acc: dict[str, Any]) -> None:
    """Track dispatched subagent IDs and completion SYSTEM_MESSAGE arrivals."""
    if kind == "GENERIC" and "conversationId" in content and acc["pending_unnamed"]:
        next_call = acc["pending_calls"][0][0] if acc["pending_calls"] else ""
        if next_call in ("invoke_subagent", ""):
            for scid in _SUB_CID_RE.findall(content):
                if scid not in acc["subagent_cids"]:
                    acc["subagent_cids"].append(scid)
                    acc["pending_cids"][scid] = acc["pending_unnamed"].pop(0) if acc["pending_unnamed"] else False
    elif kind == "SYSTEM_MESSAGE":
        for sender in _SENDER_RE.findall(content):
            if sender == cid or "/task-" in sender:
                continue
            if sender in acc["pending_cids"]:
                acc["pending_cids"].pop(sender)
            elif acc["pending_unnamed"]:
                acc["pending_unnamed"].pop(0)


def _resolve_step_call(content: str, kind: str, acc: dict[str, Any], status: str = "") -> tuple[str, str]:
    """Match a tool-result or SYSTEM_MESSAGE step back to its originating target and command."""
    if kind == "SYSTEM_MESSAGE":
        for sender in _SENDER_RE.findall(content):
            if m := _TASK_ID_RE.search(sender):
                return acc["bg_tasks"].pop(m.group(1), (f"bg:{m.group(1)}", ""))
        return ("", "")
    name, target, cmd = acc["pending_calls"].pop(0) if acc["pending_calls"] else ("", acc["last_target"], acc["last_cmd"])
    if name == "ask_question" and status.upper() not in ("RUNNING", "WAITING", "PENDING"): acc["awaiting_user_answer"] = False
    if name == "run_command" and (m := _TASK_ID_RE.search(content[:400])):
        acc["bg_tasks"][m.group(1)] = (target, cmd)
    return (target, cmd)


def _apply_result_step(content: str, status: str, kind: str, idx: int, acc: dict[str, Any]) -> None:
    """Classify one tool-result step against FIFO pending_calls or bg_tasks and record failures."""
    call_target, call_cmd = _resolve_step_call(content, kind, acc, status)
    is_live_no_fallback = (
        ("diagnose.py" in call_cmd and "--live" in call_cmd and "--allow-headless-fallback" not in call_cmd)
        or ("--no-fallback-headless" in call_cmd)
    )
    is_cdp_noise = "Showing lines " in content[:220] or "Partial read " in content[:220] or ".system_generated" in call_cmd or bool(re.search(r"\b(?:unittest|pytest|Select-String|Get-Content|git\s+(?:diff|grep|show|log))\b", call_cmd, re.I))
    if not is_cdp_noise and ("[CDP] Falling back to isolated headless browser" in content or (
        "[CDP] Live connection failed" in content and not is_live_no_fallback
    )):
        acc["cdp_live_fallbacks"] += 1
    elif not is_cdp_noise and "[CDP] Live connection failed" in content:
        acc["cdp_live_failures"] += 1
    if status not in ("", "DONE", "RUNNING") and is_user_rejected(content, status):
        acc["user_rejected"] += 1
        return
    fail = classify_result(content, status, call_cmd)
    is_bg_running = kind == "GENERIC" and status == "RUNNING"
    if "changelog add" in call_cmd and not is_bg_running and ("[changelog add] Added entry" in content or (kind != "SYSTEM_MESSAGE" and not fail)) and not re.search(r"(?:--help|\s-h\b|\bgit\s+grep\b)", call_cmd):
        acc["changelog_adds"] += 1
    if fail == "audit_catch":
        acc["audit_catches"] += 1
    elif fail:
        is_pretool_block = is_hook_block_text(content)
        if fail == "hook_fail" or is_pretool_block:
            detail = " ".join((call_cmd or call_target or "tool").split())[:400]
            acc.setdefault("hook_blocks", []).append(f"step {idx}: {detail}")
            if is_pretool_block and fail != "hook_fail":
                return
        acc["failures"][fail] += 1
        if fail == "cmd_fail" and is_cli_usage_error(content):
            acc["tooling_cli_fails"] += 1
        if len(acc["failure_samples"]) < 5:
            acc["failure_samples"].append(f"step {idx} {fail} ({call_target or 'tool'}): {failure_snippet(content)}")
