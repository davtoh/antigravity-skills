#!/usr/bin/env python3
"""Where the time of a Claude session went, which GitHub runs it opened, and which slow commands sessions share.

The gap before each main-thread step belongs to one of three: *waiting* (it ends with the answer to a question),
*between turns* (the agent had finished its text and the user wrote next), or *agent* (everything else: thinking, tools,
background tasks). The log does not record permission prompts, so waiting for one counts as agent time.
"""

from datetime import datetime
import re
from typing import Any

_ID = r"(?P<id>\d{6,})\b"
_RUN_RES = (
    re.compile(rf"\bgh\s+run\s+(?:view|watch|download)\b[^\n;|&]*?(?<!--job[ =])(?<![\w./-]){_ID}"),
    re.compile(rf"\bactions/runs/{_ID}"),
)

SLOW_S = 120
_TASK_STARTED_RE = re.compile(r"running in background with ID: (\w+)")
_TASK_ENDED_RE = re.compile(r"<task-id>\s*(\w+)")
_REDIRECT_RE = re.compile(r"\s*(?:\d|&)?>{1,2}\s*(?:&\d|\S+)")
_QUICK = frozenset("cd echo exit cat head tail grep sed ls git wc printf true test [ rc=$? export mkdir cp rm for do done if then fi else".split())


def _seconds(ts: str) -> float | None:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def session_time(main: list[dict[str, Any]]) -> dict[str, int] | None:
    """``{agent_s, waiting_s, between_turns_s, answers}``, or None when the log has no usable times."""
    spent = {"agent": 0.0, "waiting": 0.0, "between_turns": 0.0}
    answers = 0
    last: float | None = None
    agent_done = False
    for s in main:
        is_answer = s["kind"] == "tool_result" and s["tool"] == "AskUserQuestion"
        answers += is_answer
        now = _seconds(s["ts"])
        if now is not None:
            if last is not None:
                is_prompt = s["role"] == "user" and s["kind"] == "text" and "task_notification" not in s["markers"]
                spent["waiting" if is_answer else "between_turns" if is_prompt and agent_done else "agent"] += max(0.0, now - last)
            last = now if last is None else max(last, now)
        agent_done = s["role"] == "assistant" and s["kind"] == "text"
    if sum(spent.values()) < 1:
        return None
    return {**{f"{k}_s": round(v) for k, v in spent.items()}, "answers": answers}


def github_runs(steps: list[dict[str, Any]]) -> list[str]:
    """Ids of the GitHub runs whose page or log a command opened, in order. Heredoc bodies are data, not commands."""
    cmds = [s["args"]["command"].split("<<", 1)[0] for s in steps if s["kind"] == "tool_call" and s["tool"] == "run_command"]
    return list(dict.fromkeys(m["id"] for c in cmds for rx in _RUN_RES for m in rx.finditer(c)))


def _parts(command: str) -> list[str]:
    """The commands of one shell line that can take long, without redirects and pipes. Heredoc bodies are data."""
    segments = re.split(r"\n|;|&&|\|\|", command.split("<<", 1)[0])
    parts = (" ".join(_REDIRECT_RE.sub("", seg.split("|", 1)[0]).strip(" &()").split()) for seg in segments)
    return [p for p in parts if p and p.split()[0] not in _QUICK and not re.fullmatch(r"\w+=\S*", p)]


def slow_commands(main: list[dict[str, Any]]) -> dict[str, int]:
    """Seconds of each command that ran over ``SLOW_S``, longest run; a background one ends with its notification."""
    calls: dict[str, tuple[str, float]] = {}
    slow: dict[str, int] = {}
    for s in main:
        now = _seconds(s["ts"])
        if now is None:
            continue
        if s["kind"] == "tool_call" and s["tool"] == "run_command":
            calls[s["call_id"]] = (s["args"]["command"], now)
            continue
        if s["kind"] == "tool_result":
            key = s["call_id"]
            if key in calls and (task := _TASK_STARTED_RE.search(s["text_snippet"])):
                calls[task[1]] = calls.pop(key)
                continue
        else:
            ended = _TASK_ENDED_RE.search(s["text_snippet"]) if "task_notification" in s["markers"] else None
            key = ended[1] if ended else ""
        command, start = calls.pop(key, ("", now))
        if now - start > SLOW_S:
            for part in _parts(command):
                slow[part] = max(slow.get(part, 0), round(now - start))
    return slow


def _minutes(seconds: int) -> str:
    return f"{seconds} s" if seconds < 60 else f"{round(seconds / 60)} min"


def time_note(row: dict[str, Any], cid8: str) -> list[str]:
    t = row.get("session_time")
    if not t:
        return []
    return [f"- TIME {cid8}: agent {_minutes(t['agent_s'])}; waiting {_minutes(t['waiting_s'])} for {t['answers']} answer(s); "
            f"{_minutes(t['between_turns_s'])} between turns"]


def shared_run_notes(rows: list[dict[str, Any]]) -> list[str]:
    """One line for each GitHub run that more than one audited session opened."""
    openers: dict[str, dict[str, None]] = {}
    for row in rows:
        for run in row.get("github_runs") or []:
            openers.setdefault(run, {})[row["cid"][:8]] = None
    return [f"- SHARED RUN {run}: opened by {len(cids)} sessions ({', '.join(cids)})" for run, cids in openers.items() if len(cids) > 1]


def shared_slow_notes(rows: list[dict[str, Any]]) -> list[str]:
    """One line for each command that took over ``SLOW_S`` in more than one audited session."""
    seen: dict[str, dict[str, int]] = {}
    for row in rows:
        for command, seconds in (row.get("slow_commands") or {}).items():
            seen.setdefault(command, {})[row["cid"][:8]] = seconds
    return [f"- SHARED SLOW COMMAND: {len(by)} sessions ({', '.join(by)}) ran `{c if len(c) <= 120 else c[:120] + '…'}`, up to {_minutes(max(by.values()))} each"
            for c, by in seen.items() if len(by) > 1]
