#!/usr/bin/env python3
"""``[fixed]`` marks on tool gaps: how they merge between machines, and which side of a stale export is behind.

A mark is written once, by ``--close-gap``, and nothing reopens a gap. So a mark wins over an open copy of the same gap
whichever side has it. Everything else in the merge follows ``plan_ledger_export.build_plan_doc``.
"""

from typing import Any
import re
import shlex

CLOSED_PREFIX = "[fixed] "
_CLOSED_RE = re.compile(r"\[fixed\] (?P<gap>.*) \((?P<sha>[0-9a-f]{7,40})\)", re.S)


def is_closed_gap(text: Any) -> bool:
    return str(text).strip().startswith(CLOSED_PREFIX)


def _gaps(retro: Any) -> list[Any]:
    found = retro.get("tool_gaps") if isinstance(retro, dict) else None
    return found if isinstance(found, list) else []


def _marks(*retros: Any) -> dict[str, str]:
    """Map the text of each closed gap to its mark; the first retro given wins."""
    marks: dict[str, str] = {}
    for gap in (g for r in retros for g in _gaps(r) if isinstance(g, str)):
        if m := _CLOSED_RE.fullmatch(gap.strip()):
            marks.setdefault(m["gap"], gap)
    return marks


def keep_closed(mine: dict[str, Any], theirs: Any) -> dict[str, Any]:
    """``mine`` with each open gap that either side closed replaced by its mark; the same object when there is none."""
    marks = _marks(mine, theirs)
    if not any(isinstance(g, str) and g in marks for g in _gaps(mine)):
        return mine
    kept: list[Any] = []
    for gap in _gaps(mine):
        gap = marks.get(gap, gap) if isinstance(gap, str) else gap
        if gap not in kept:
            kept.append(gap)
    return {**mine, "tool_gaps": kept}


def _holds(merged: dict[str, Any], shared: dict[str, Any]) -> bool:
    """True when the merge keeps everything the export says (an open gap counts as kept when it is now closed)."""
    marks = _marks(merged)
    for key, value in shared.items():
        have = merged.get(key)
        if isinstance(value, list) and isinstance(have, list):
            if any(x not in have and not (key == "tool_gaps" and isinstance(x, str) and x in marks) for x in value):
                return False
        elif value != have:
            return False
    return True


def stale_reasons(path: str, export: dict[str, Any], merged: dict[str, Any], local_retros: Any) -> list[str]:
    """Say which side of ``path`` is behind and the command for that case. Empty when both sides agree."""
    shared = export.get("retrospectives") or {}
    marks = _marks(*shared.values())
    open_here = dict.fromkeys(g for r in local_retros or [] for g in _gaps(r) if isinstance(g, str) and g in marks)
    out = []
    for gap in open_here:
        m = _CLOSED_RE.fullmatch(marks[gap].strip())
        out.append("the local ledger is behind: the export marks a tool gap as fixed. Run `plan_engine.py retrospective "
                   f"--close-gap {shlex.quote(gap)} --commit {m['sha'] if m else '<sha>'}`")
    if merged == export:
        return out
    kept = all(_holds(merged["retrospectives"].get(k) or {}, r) for k, r in shared.items() if isinstance(r, dict))
    if kept:
        return [*out, "the export is behind the local ledger. Run `plan_ledger_export.py --write --root .`"]
    return [*out, f"the two sides differ and neither holds the other. Read `git log -p -- {path}` first; "
                  "`plan_ledger_export.py --write --root .` keeps this machine's copy"]
