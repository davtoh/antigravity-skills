#!/usr/bin/env python3
"""The ``**Approval**`` box: a milestone that needs the user's yes cannot be advanced until it is ticked."""

from pathlib import Path
import re

from plan_parser import parse_plan_markdown

_APPROVAL_RE = re.compile(r"^\*\*Approval\*\*", re.IGNORECASE)


def is_approval(task_text: str) -> bool:
    return bool(_APPROVAL_RE.match(task_text))


def approval_refusal(plan_path: Path, milestone_index: int) -> str:
    """Why milestone ``milestone_index`` may not advance yet, or '' when nothing is waiting for an answer."""
    content = plan_path.read_text(encoding="utf-8")
    for m in parse_plan_markdown(content)["milestones"]:
        if m["index"] != milestone_index:
            continue
        for task in m["tasks"]:
            if task["has_checkbox"] and not task["checked"] and is_approval(task["text"]):
                return (f"[plan_engine] Refused: Milestone {milestone_index} is waiting for approval "
                        f"({plan_path.name} line {task['line_index'] + 1}: {task['text']}).\n"
                        "  Ask the user. On yes, change that line to '- [x] **Approval**: <question> - <answer, date>' "
                        "and run advance again. On no, leave it unticked.")
    return ""
