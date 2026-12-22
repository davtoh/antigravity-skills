#!/usr/bin/env python3
"""Lint a plan when ``plan_engine.py init`` registers it.

ERROR (nothing is registered): an open checkbox outside every milestone, an open milestone without a runnable
verifier, or bare ``python``/``python3`` in a verifier. WARN: more than 6 checkboxes in an open milestone, or
"ask first" text without an ``**Approval**`` box. Finished work is history and is not linted.
"""

from pathlib import Path
from typing import Any
import re

from plan_approval import is_approval
from plan_milestone_verify import milestone_command
from plan_parser import TASK_REGEX, parse_plan_markdown

MAX_BOXES = 6
_BARE_PYTHON_RE = re.compile(r"(?:^|&&|\|\||;|\|)\s*(?:[A-Za-z_]\w*=\S*\s+)*(python(?:3(?:\.\d+)?)?)(?=\s|$)")
_ASK_FIRST_RE = re.compile(r"\bask[ -]first\b", re.IGNORECASE)
_QUOTED_RE = re.compile(r"`[^`]*`|\"[^\"]*\"")
_FENCE_RE = re.compile(r"^\s*(?:```|~~~)")


def uses_bare_python(command: str) -> bool:
    """True when any step of ``command`` starts with an unqualified ``python`` or ``python3``."""
    return bool(_BARE_PYTHON_RE.search(command))


def _open_boxes_outside(lines: list[str], milestones: list[dict[str, Any]]) -> list[int]:
    """Line indexes of unticked checkboxes that no milestone owns; code fences are examples."""
    owned = {t["line_index"] for m in milestones for t in m["tasks"]}
    found, in_fence = [], False
    for idx, line in enumerate(lines):
        if _FENCE_RE.match(line):
            in_fence = not in_fence
        elif not in_fence and idx not in owned and (m := TASK_REGEX.match(line)) and m.group(2) == " ":
            found.append(idx)
    return found


def _verifier_line(lines: list[str], milestone: dict[str, Any], command: str) -> int:
    """1-based line that holds ``command``, searched from the milestone heading first."""
    start = milestone["line_index"]
    first_step = command.split("; ")[0]
    for idx in [*range(start, len(lines)), *range(start)]:
        if first_step in lines[idx]:
            return idx + 1
    return start + 1


def _lint_milestone(content: str, lines: list[str], m: dict[str, Any]) -> tuple[list[str], list[str]]:
    """``(errors, warnings)`` for one open milestone."""
    errors, warnings = [], []
    where = f"line {m['line_index'] + 1}: Milestone {m['index']}"
    command = milestone_command(content, m["index"])
    if not command and not m["child_plan"]:  # a child plan carries its own verifiers
        errors.append(f"{where} has no runnable verifier; add 'Verifier: `<command>`' under it.")
    elif command and uses_bare_python(command):
        errors.append(f"line {_verifier_line(lines, m, command)}: Milestone {m['index']} verifier uses bare "
                      f"python/python3: `{command}`. Use `sh <skill_dir>/scripts/py.sh` or the .venv interpreter.")
    boxes = [t for t in m["tasks"] if t["has_checkbox"] and not is_approval(t["text"])]
    if len(boxes) > MAX_BOXES:
        warnings.append(f"{where} has {len(boxes)} checkboxes; split it (at most {MAX_BOXES}).")
    if not any(is_approval(t["text"]) for t in m["tasks"]):
        asks = [t for t in m["tasks"] if _ASK_FIRST_RE.search(_QUOTED_RE.sub("", t["text"]))]
        if asks:
            warnings.append(f"line {asks[0]['line_index'] + 1}: Milestone {m['index']} says 'ask first' but has no "
                            "'- [ ] **Approval**: <question>' box.")
    return errors, warnings


def lint_plan(content: str) -> tuple[list[str], list[str]]:
    """``(errors, warnings)`` for a plan's text; every message starts with the line it is about."""
    lines = content.splitlines()
    milestones = parse_plan_markdown(content)["milestones"]
    hint = "move it under a '## Milestone N' heading" if milestones else "add '## Milestone N' headings or use --backlog"
    errors = [f"line {i + 1}: checkbox outside any milestone ({lines[i].strip()[:60]}); {hint}."
              for i in _open_boxes_outside(lines, milestones)]
    warnings: list[str] = []
    for m in milestones:
        if not m["is_complete"]:
            found_errors, found_warnings = _lint_milestone(content, lines, m)
            errors += found_errors
            warnings += found_warnings
    return errors, warnings


def lint_gate(plan_path: Path) -> bool:
    """Print the findings for ``plan_path``; return False when the plan must not be registered."""
    errors, warnings = lint_plan(plan_path.read_text(encoding="utf-8"))
    for message in warnings:
        print(f"[plan_engine] PLAN WARN: {message}")
    for message in errors:
        print(f"[plan_engine] PLAN ERROR: {message}")
    if errors:
        print(f"[plan_engine] Not registered: fix {len(errors)} error(s) in {plan_path.name} and run init again.")
    return not errors
