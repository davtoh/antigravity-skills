#!/usr/bin/env python3
"""Claude Code session reader: normalizes ``<session>.jsonl`` (plus ``subagents/``) into steps.

Claude's log format is not a stable API: every access is defensive (unknown keys ignored,
missing fields defaulted, malformed lines skipped). Raw content never leaves this module
beyond ``text_snippet`` (<= 120 chars).

Step counting rule (used by the router): a *step* is a ``tool_call`` step or a user ``text`` step.
Normalized step: ``{idx, ts, role, kind, tool, args:{path,command,target}, ok, exit_code, error,
model, tokens, agent_id, call_id, text_snippet}`` plus derived, content-free fields so checks never
need raw text: ``fail`` (cmd_fail|audit_catch|edit_fail|read_fail|tool_fail|None), ``usage_error``,
``fail_note`` (<= 90 chars), ``markers`` (names such as ``commit_hint``) and, for user text only,
``cue_text`` (<= 600 chars, in memory for cue matching; checks never emit more than 300 chars of it).
A question's result carries ``typed_answers`` under the same limits. A message typed while the agent works is a user ``text`` step.
Agent/Task calls also carry ``subagent`` (``{type, model}``). ``masked_failure`` marks a verifier
(tests, ``audit``, ``ci``, ``verify``, ``regress-audit``) piped into head/tail whose output shows a failure.
"""

import json
import re
from pathlib import Path
from typing import Any, Iterator

from transcript_checks import (
    classify_result, failure_snippet, has_commit_hint_id, has_commit_hint_marker, is_cli_usage_error, is_debug_retro_cmd,
    is_exempt_exit, is_hook_block_text, is_user_rejected,
)
from transcript_proposals import extract_proposals_from_text
from transcript_user_text import free_answers, queued_prompt

SNIPPET_MAX = 120
CANONICAL_TOOLS = {
    "Bash": "run_command", "Read": "view_file", "Edit": "edit_file", "Write": "edit_file",
    "NotebookEdit": "edit_file", "Agent": "invoke_subagent", "Task": "invoke_subagent",
    "EnterPlanMode": "enter_plan_mode", "ExitPlanMode": "exit_plan_mode", "Grep": "search",
    "Glob": "search", "ScheduleWakeup": "schedule", "Skill": "skill",
}
_EXIT_RE = re.compile(r"^Exit code (-?\d+)", re.M)
_REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>|<task-notification>.*?</task-notification>|<(command-[\w-]+|local-command-[\w-]+)>.*?</\1>", re.S)
_CDP_NOISE_RE = re.compile(r"\b(?:unittest|pytest|Select-String|Get-Content|git\s+(?:diff|grep|show|log))\b", re.I)
_CDP_RUN_RE = re.compile(r"(?:diagnose|cdp_inspect)\.py")
_PIPE_TRIM_RE = re.compile(r"\|\s*(?:head|tail)\b")
_SEGMENT_SPLIT_RE = re.compile(r"\n|;|&&|\|\|")
_TYPED_DEBUGGER_RE = re.compile(r"<command-name>\s*/app-debugger\s*</command-name>|^\s*/app-debugger(?:\s|$)", re.I)
_VERIFIER_RE = re.compile(
    r"\b(?:unittest|pytest|py\.test|jest|vitest|mocha|tox|nox|mypy|ruff|tsc"
    r"|(?:npm|yarn|pnpm)\s+(?:run\s+)?test|(?:go|cargo|dotnet)\s+test)\b"
    r"|\s(?:audit|ci|verify|regress-audit)(?=\s|$)")


def _pipes_verifier_into_trim(cmd: str) -> bool:
    """True when a segment trims a *verifier* (tests, ``audit``, ``ci``, ``verify``, ``regress-audit``) with head/tail.

    A plain read or script (``grep FAIL log | head``, ``python3 x.py | tail``) is not a verifier: its exit code is not a verdict.
    """
    for seg in _SEGMENT_SPLIT_RE.split(cmd.split("<<", 1)[0]):  # heredoc bodies are data, not commands
        match = _PIPE_TRIM_RE.search(seg)
        if match and _VERIFIER_RE.search(seg[: match.start()].split("|")[0]):
            return True
    return False
_FAIL_TEXT_RE = re.compile(r"Traceback \(most recent call last\)|^FAILED\b|\bFAILED \(|^(?:ERROR|FAIL):", re.M)
_FAIL_BY_TOOL = {"edit_file": "edit_fail", "view_file": "read_fail"}
_NOT_RUN = (  # anchored: a command that merely prints these words did run
    ("turn_paused", re.compile(r"\s*\[Tool call skipped: the turn paused")),
    ("safety_denial", re.compile(r"\s*Permission for this \w+ was denied by (?:a built-in|the) Claude Code")),
)


def _snippet(text: Any) -> str:
    return " ".join(str(text).split())[:SNIPPET_MAX]


def iter_records(path: Path) -> Iterator[dict[str, Any]]:
    """Yield decoded JSON objects, skipping blank, malformed or non-object lines."""
    try:
        handle = path.open("r", encoding="utf-8", errors="replace")
    except OSError:
        return
    with handle:
        for line in handle:
            try:
                rec = json.loads(line) if line.strip() else None
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict):
                yield rec


def session_files(main: Path) -> list[tuple[str | None, Path]]:
    """Main log first (agent ``None``), then ``<id>/subagents/agent-*.jsonl`` sorted by name."""
    files: list[tuple[str | None, Path]] = [(None, main)]
    sub = main.parent / main.stem / "subagents"
    try:
        files += [(f.stem[len("agent-"):] if f.stem.startswith("agent-") else f.stem, f) for f in sorted(sub.glob("agent-*.jsonl"))]
    except OSError:
        pass
    return files


def _blocks(message: Any) -> list[Any]:
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return content if isinstance(content, list) else []


def _tool_args(inp: Any) -> dict[str, str]:
    inp = inp if isinstance(inp, dict) else {}
    path = str(inp.get("file_path") or inp.get("path") or inp.get("notebook_path") or "")
    command = str(inp.get("command") or "")
    target = Path(path).name if path else (command.splitlines()[0][:80] if command else "")
    return {"path": path, "command": command, "target": target}


def _subagent_info(inp: Any) -> dict[str, str]:
    """``{type, model}`` of an Agent/Task call; Claude runs ``general-purpose`` when ``subagent_type`` is omitted."""
    inp = inp if isinstance(inp, dict) else {}
    return {"type": str(inp.get("subagent_type") or "general-purpose"), "model": str(inp.get("model") or "inherit")}


def _result_text(content: Any) -> str:
    if isinstance(content, list):
        return " ".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return str(content or "")


def _tokens(message: Any) -> dict[str, int] | None:
    usage = message.get("usage") if isinstance(message, dict) else None
    if not isinstance(usage, dict):
        return None
    pick = lambda key: int(usage.get(key) or 0) if isinstance(usage.get(key), (int, float)) else 0  # noqa: E731
    return {"input": pick("input_tokens"), "output": pick("output_tokens"),
            "cache_read": pick("cache_read_input_tokens"), "cache_creation": pick("cache_creation_input_tokens")}


def _is_bg_launch(inp: Any) -> bool:
    val = inp.get("run_in_background") if isinstance(inp, dict) else None
    return val is True or (isinstance(val, str) and val.strip().lower() == "true")


def _result_markers(tool: str, cmd: str, text: str, fail: str | None, is_bg: bool = False) -> list[str]:
    marks: list[str] = []
    # Only a real diagnose/cdp_inspect run counts: Read/Write results and heredoc edits merely quote the strings.
    not_a_run = tool != "run_command" or not _CDP_RUN_RE.search(cmd) or "<<" in cmd
    noise = not_a_run or "Showing lines " in text[:220] or bool(_CDP_NOISE_RE.search(cmd))
    live_no_fallback = ("diagnose.py" in cmd and "--live" in cmd and "--allow-headless-fallback" not in cmd) or "--no-fallback-headless" in cmd
    if not noise and ("[CDP] Falling back to isolated headless browser" in text or ("[CDP] Live connection failed" in text and not live_no_fallback)):
        marks.append("cdp_fallback")
    elif not noise and "[CDP] Live connection failed" in text:
        marks.append("cdp_live_fail")
    if "changelog add" in cmd and not re.search(r"(?:--help|\s-h\b|\bgit\s+grep\b)", cmd) and ("[changelog add] Added entry" in text or not fail):
        marks.append("changelog_add")
    if tool == "run_command" and not fail and _pipes_verifier_into_trim(cmd) and _FAIL_TEXT_RE.search(text):
        marks.append("masked_failure")
    if tool == "run_command" and "plan_engine.py" in cmd and "<<" not in cmd and "Suggested Commit" in text:
        marks.append("commit_hint_tool")  # advance/retrospective printed the hint (credited; echo tracked separately)
        if has_commit_hint_id(text):
            marks.append("commit_hint_id")
    if tool == "run_command" and not fail and "<<" not in cmd and is_debug_retro_cmd(cmd):
        marks.append("debug_retro")  # the command ran and succeeded; a rejected or failed call logged nothing
    if is_bg and not fail:
        marks.append("bg_launch")
    if fail and is_user_rejected(text):
        marks.append("user_rejected")
    if fail and is_hook_block_text(text):
        marks.append("hook_block")  # the harness hook denied the call: a deny to classify, not a command failure
    if fail:
        marks += [name for name, pattern in _NOT_RUN if pattern.match(text)]
    return marks


def _result_failure(tool: str, cmd: str, text: str, is_error: bool) -> str | None:
    """Classify one result like the Antigravity reader (``Exit code N`` is rewritten to its wording)."""
    if tool == "run_command":
        rewritten = _EXIT_RE.sub(r"Command exited with code \1", text, count=1)
        fail = classify_result(rewritten, "", cmd)
        if fail is None and is_error and is_exempt_exit(rewritten, cmd):
            return None
        return fail or ("cmd_fail" if is_error else None)
    return _FAIL_BY_TOOL.get(tool, "tool_fail") if is_error else None


def _base(rec: dict[str, Any], role: str, kind: str, agent: str | None) -> dict[str, Any]:
    msg = rec.get("message")
    return {"ts": str(rec.get("timestamp") or ""), "role": role, "kind": kind, "tool": "", "args": {},
            "ok": None, "exit_code": None, "error": False, "agent_id": agent, "call_id": "", "text_snippet": "",
            "model": str(msg.get("model") or "") if isinstance(msg, dict) and role == "assistant" else "", "tokens": None,
            "fail": None, "usage_error": False, "fail_note": "", "markers": [], "cue_text": ""}


def _text_markers(role: str, raw: str) -> list[str]:
    marks: list[str] = []
    if role == "assistant" and has_commit_hint_marker(raw):
        marks.append("commit_hint")
    if role == "assistant" and has_commit_hint_id(raw):
        marks.append("commit_hint_id")
    if role == "assistant" and "Continuous Learning & Introspective Options" in raw:
        marks.append("learning_block")
    if role == "user" and _TYPED_DEBUGGER_RE.search(raw):
        marks.append("debug_session")  # typed command; a mention inside pasted text does not count
    if role == "user" and "<task-notification" in raw:
        marks.append("task_notification")
    return marks


def _normalize_block(block: Any, rec: dict[str, Any], role: str, agent: str | None, calls: dict[str, tuple[str, str, bool]]) -> dict[str, Any] | None:
    if not isinstance(block, dict):
        return None
    btype = block.get("type")
    if btype == "text" and block.get("text"):
        raw_text = str(block["text"])
        step = _base(rec, role, "text", agent)
        step["text_snippet"], step["markers"] = _snippet(raw_text), _text_markers(role, raw_text)
        if role == "assistant" and agent is None:
            if props := extract_proposals_from_text(raw_text, 0):
                step["proposals"] = props
        if role == "user" and not any(rec.get(k) for k in ("isMeta", "isSidechain", "isCompactSummary")):
            step["cue_text"] = " ".join(_REMINDER_RE.sub(" ", raw_text).split())[:600]
        return step
    if btype == "tool_use":
        step = _base(rec, "assistant", "tool_call", agent)
        name = str(block.get("name") or "")
        step.update(tool=CANONICAL_TOOLS.get(name, name), args=_tool_args(block.get("input")), call_id=str(block.get("id") or ""))
        calls[step["call_id"]] = (step["tool"], step["args"]["command"], step["tool"] == "invoke_subagent" and _is_bg_launch(block.get("input")))
        if step["tool"] == "invoke_subagent":
            step["subagent"] = _subagent_info(block.get("input"))
        return step
    if btype == "tool_result":
        step = _base(rec, "tool_result", "tool_result", agent)
        text, err = _result_text(block.get("content")), block.get("is_error") is True
        match = _EXIT_RE.search(text)
        step.update(call_id=str(block.get("tool_use_id") or ""), error=err, ok=not err, text_snippet=_snippet(text),
                    exit_code=int(match.group(1)) if match else None)
        step["tool"], cmd, is_bg = calls.get(step["call_id"], ("", "", False))
        step["fail"] = _result_failure(step["tool"], cmd, text, err)
        step["usage_error"] = step["fail"] == "cmd_fail" and is_cli_usage_error(text)
        step["fail_note"] = failure_snippet(text) if step["fail"] else ""
        step["markers"] = _result_markers(step["tool"], cmd, text, step["fail"], is_bg)
        if step["tool"] == "AskUserQuestion" and agent is None:
            step["typed_answers"] = [" ".join(a.split())[:600] for a in free_answers(rec.get("toolUseResult"))]
        return step
    return None


def _file_steps(path: Path, agent: str | None, start: int) -> Iterator[dict[str, Any]]:
    calls: dict[str, tuple[str, str, bool]] = {}
    idx = start
    for rec in iter_records(path):
        rec = queued_prompt(rec) or rec
        role = rec.get("type")
        if role not in ("user", "assistant"):
            continue
        tokens = _tokens(rec.get("message")) if role == "assistant" else None
        for block in _blocks(rec.get("message")):
            step = _normalize_block(block, rec, role, agent, calls)
            if step is None:
                continue
            step["idx"], step["tokens"], tokens, idx = idx, tokens, None, idx + 1
            yield step


def read_session(main: Path, include_subagents: bool = True) -> Iterator[dict[str, Any]]:
    """Yield normalized steps for the main log, then each subagent log (``agent_id`` set)."""
    idx = 0
    for agent, path in session_files(main) if include_subagents else [(None, main)]:
        for step in _file_steps(path, agent, idx):
            idx = step["idx"] + 1
            yield step
