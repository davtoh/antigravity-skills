#!/usr/bin/env python3
"""Where the time of a Claude session went, and which GitHub runs it opened.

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
